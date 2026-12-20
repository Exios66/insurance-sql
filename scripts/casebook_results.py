"""Run the casebook queries as the SQL console does, outside the browser.

console() opens a fresh in-memory DuckDB with each table in docs/data/ as a view under
its console name; run() runs one casebook file in it. tests/test_casebook.py uses both.
Run as a script, it writes every query's result as JSON, for scripts/check_console.cjs
to compare with what DuckDB-WASM returns in a browser:

    uv run python scripts/casebook_results.py build/casebook_expected.json
"""
import datetime
import decimal
import json
import pathlib
import re
import sys

import duckdb

from export_console_data import TABLES

ROOT = pathlib.Path(__file__).resolve().parents[1]
CASEBOOK = ROOT / "casebook"
DATA = ROOT / "docs" / "data"


def console(data: pathlib.Path = DATA) -> duckdb.DuckDBPyConnection:
    """A fresh database with each published file as a view under its console name."""
    con = duckdb.connect()
    for name in TABLES:
        con.execute(f"create view {name} as select * from read_parquet('{data / name}.parquet')")
    return con


def statements(sql: str) -> list[str]:
    """A file's statements, split on a semicolon at the end of a line, without the ones
    that hold only comments."""
    return [s for s in re.split(r";\s*\n", sql) if re.sub(r"--[^\n]*", "", s).strip()]


def run(con: duckdb.DuckDBPyConnection, path: pathlib.Path) -> duckdb.DuckDBPyRelation:
    """Run every statement of a casebook file; the result is the last one's."""
    parts = statements(path.read_text())
    for s in parts[:-1]:
        con.execute(s)
    return con.sql(parts[-1])


def plain(v):
    """A value as the console shows it: dates as ISO strings, decimals as numbers."""
    if isinstance(v, datetime.datetime):
        return v.isoformat(sep=" ")
    if isinstance(v, datetime.date):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


def main(out: str) -> int:
    results = {}
    for path in sorted(CASEBOOK.glob("*.sql")):
        con = console()
        rel = run(con, path)
        results[path.stem] = {"columns": rel.columns,
                              "rows": [[plain(v) for v in row] for row in rel.fetchall()]}
        con.close()
    target = pathlib.Path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(results))
    print(f"wrote {len(results)} results to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "build/casebook_expected.json"))
