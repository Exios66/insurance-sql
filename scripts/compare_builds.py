"""Compare two warehouse builds table by table.

Usage:
    uv run python scripts/compare_builds.py BASE.duckdb NEW.duckdb

Every table in BASE must exist in NEW with the same columns (NEW may add columns) and the
same rows. Integers, strings and booleans must match exactly and floats to a relative or
absolute difference of 1e-9, the look-ahead test's tolerance (parallel sums can add in
a different order). Tables only in NEW are listed but
not compared. Exit status 1 if any table differs.

Used to show that a refactor leaves every existing result unchanged (M3b's
implementation notes, "Look-ahead and verification").
"""
import math
import sys
from collections import defaultdict

import duckdb

REL_TOL = 1e-9
ABS_TOL = 1e-9  # values are in thousands of dollars; as in tests/test_lookahead.py
FLOAT_TYPES = ("DOUBLE", "FLOAT", "REAL")


def ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def tables(con) -> list[str]:
    return [r[0] for r in con.sql(
        "select table_name from information_schema.tables "
        "where table_schema = 'main' order by table_name").fetchall()]


def column_types(con, table: str) -> list[tuple[str, str]]:
    return con.execute(
        "select column_name, data_type from information_schema.columns "
        "where table_schema = 'main' and table_name = ? order by ordinal_position",
        [table]).fetchall()


def same(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        if math.isnan(a) or math.isnan(b):
            return math.isnan(a) and math.isnan(b)
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL) or a == b
    # bool is a subclass of int, and True == 1. A boolean must not match an integer.
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


def _rows_match(base_rows: list[tuple], new_rows: list[tuple], n_exact: int) -> bool:
    """Pair rows by their exact columns. Within a repeated key, match on the tolerance."""
    def groups(rows):
        grouped = defaultdict(list)
        for row in rows:
            grouped[row[:n_exact]].append(row)
        return grouped

    left, right = groups(base_rows), groups(new_rows)
    if left.keys() != right.keys():
        return False
    for key, candidates in left.items():
        unused = list(right[key])
        for row in candidates:
            match = next((i for i, other in enumerate(unused)
                          if all(same(x, y) for x, y in zip(row, other))), None)
            if match is None:
                return False
            unused.pop(match)
        if unused:
            return False
    return True


def compare(base_path: str, new_path: str) -> int:
    base = duckdb.connect(base_path, read_only=True)
    new = duckdb.connect(new_path, read_only=True)
    base_tables, new_tables = tables(base), set(tables(new))
    failures = 0
    for t in base_tables:
        if t not in new_tables:
            print(f"MISSING  {t}")
            failures += 1
            continue
        base_types = column_types(base, t)
        new_types = dict(column_types(new, t))
        cols = [c for c, _ in base_types]
        missing = [c for c in cols if c not in new_types]
        if missing:
            print(f"COLUMNS  {t}: missing {missing}")
            failures += 1
            continue
        changed = [c for c, kind in base_types if new_types[c] != kind]
        if changed:
            print(f"TYPES    {t}: {changed}")
            failures += 1
            continue
        select = ", ".join(ident(c) for c in cols)
        # Exact columns identify the row. Floats are compared, not used to decide
        # which rows are paired: a last-bit difference can reorder a float sort.
        exact = [c for c, kind in base_types if kind not in FLOAT_TYPES]
        order = ", ".join(ident(c) for c in exact) or "1"
        source = f"select {select} from main.{ident(t)} order by {order}"
        a = base.sql(source).fetchall()
        b = new.sql(source).fetchall()
        if len(a) != len(b):
            print(f"ROWS     {t}: {len(a)} -> {len(b)}")
            failures += 1
            continue
        if not _rows_match(a, b, len(exact)):
            print(f"VALUES   {t}: rows differ")
            failures += 1
        else:
            print(f"same     {t} ({len(a)} rows)")
    for t in sorted(new_tables - set(base_tables)):
        print(f"new      {t}")
    print(f"{len(base_tables)} tables compared, {failures} differ")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(compare(sys.argv[1], sys.argv[2]))
