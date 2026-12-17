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

import duckdb

REL_TOL = 1e-9
ABS_TOL = 1e-9  # values are in thousands of dollars; as in tests/test_lookahead.py


def tables(con) -> list[str]:
    return [r[0] for r in con.sql(
        "select table_name from information_schema.tables "
        "where table_schema = 'main' order by table_name").fetchall()]


def columns(con, table: str) -> list[str]:
    return [r[0] for r in column_types(con, table)]


def column_types(con, table: str) -> list[tuple[str, str]]:
    return con.sql(
        "select column_name, data_type from information_schema.columns "
        f"where table_schema = 'main' and table_name = '{table}' order by ordinal_position").fetchall()


def same(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        if math.isnan(a) or math.isnan(b):
            return math.isnan(a) and math.isnan(b)
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL) or a == b
    return a == b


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
        cols = columns(base, t)
        missing = [c for c in cols if c not in columns(new, t)]
        if missing:
            print(f"COLUMNS  {t}: missing {missing}")
            failures += 1
            continue
        select = ", ".join(f'"{c}"' for c in cols)
        # Sort on exact columns first: floats can differ in their last bits between
        # builds (parallel sums), which would otherwise pair rows up wrongly.
        types = dict(column_types(base, t))
        exact = [c for c in cols if types[c] not in ("DOUBLE", "FLOAT", "REAL")]
        floats = [c for c in cols if c not in exact]
        order = ", ".join(f'"{c}"' for c in exact + floats)
        a = base.sql(f"select {select} from main.{t} order by {order}").fetchall()
        b = new.sql(f"select {select} from main.{t} order by {order}").fetchall()
        if len(a) != len(b):
            print(f"ROWS     {t}: {len(a)} -> {len(b)}")
            failures += 1
            continue
        bad = sum(1 for ra, rb in zip(a, b) if not all(same(x, y) for x, y in zip(ra, rb)))
        if bad:
            print(f"VALUES   {t}: {bad} of {len(a)} rows differ")
            failures += 1
        else:
            print(f"same     {t} ({len(a)} rows)")
    for t in sorted(new_tables - set(base_tables)):
        print(f"new      {t}")
    print(f"{len(base_tables)} tables compared, {failures} differ")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(compare(sys.argv[1], sys.argv[2]))
