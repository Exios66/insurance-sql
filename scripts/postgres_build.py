"""Build the staging, quality and reserving models on Postgres 16 (M6b, `make postgres`).

The models are the ones DuckDB builds, run unchanged through dbt's Postgres adapter:
the DuckDB built-ins they use that Postgres lacks are defined in the target schema by
macros/udfs.sql. This script

  1. checks that the server is Postgres 16 or later,
  2. drops and recreates the schemas `cas` (raw data) and `loss_ledger` (models),
  3. loads data/raw/clrd2025.csv into cas.clrd2025, every column as text, so the
     staging model's casts do the typing on both engines,
  4. runs `dbt build --target postgres --selector postgres_portable`: the seeds, every
     model upstream of the core, quality and reserving marts, and their tests.

tests/test_postgres.py then compares every table it built with the DuckDB warehouse.
The server is the reader's own; the LOSS_LEDGER_PG_* variables (dbt/profiles.yml) say
where it is. Run `make build` first: the raw file is fetched and hash-checked there.
"""
import csv
import os
import pathlib
import subprocess
import sys

import psycopg2

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = pathlib.Path(os.environ.get("LOSS_LEDGER_RAW_DIR", ROOT / "data" / "raw")) / "clrd2025.csv"
SCHEMAS = ("cas", "loss_ledger")


def connect():
    return psycopg2.connect(
        host=os.environ.get("LOSS_LEDGER_PG_HOST", "localhost"),
        port=int(os.environ.get("LOSS_LEDGER_PG_PORT", "5432")),
        user=os.environ.get("LOSS_LEDGER_PG_USER", "loss_ledger"),
        password=os.environ.get("LOSS_LEDGER_PG_PASSWORD", "loss_ledger"),
        dbname=os.environ.get("LOSS_LEDGER_PG_DBNAME", "loss_ledger"),
    )


def main() -> int:
    if not RAW.exists():
        sys.exit(f"{RAW} is missing: run `make build` first (it fetches and hash-checks the data)")
    with connect() as conn, conn.cursor() as cur:
        cur.execute("show server_version_num")
        version = int(cur.fetchone()[0])
        if version < 160000:
            sys.exit(f"Postgres 16 or later is needed (any_value, and the version the check "
                     f"was written for); this server is {version // 10000}")
        for schema in SCHEMAS:
            cur.execute(f"drop schema if exists {schema} cascade")
        cur.execute("create schema cas")
        with RAW.open(newline="") as f:
            header = next(csv.reader(f))
        columns = ", ".join(f'"{c.lower()}" text' for c in header)
        cur.execute(f"create table cas.clrd2025 ({columns})")
        with RAW.open() as f:
            cur.copy_expert("copy cas.clrd2025 from stdin with (format csv, header true)", f)
        cur.execute("analyze cas.clrd2025")
        cur.execute("select count(*) from cas.clrd2025")
        print(f"loaded {cur.fetchone()[0]} rows into cas.clrd2025 on Postgres {version}")
    dbt = ["dbt", "build", "--project-dir", "dbt", "--profiles-dir", "dbt",
           "--target", "postgres", "--selector", "postgres_portable",
           # keep the DuckDB build's artifacts where they are
           "--target-path", "target/postgres", *sys.argv[1:]]
    return subprocess.call(dbt, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
