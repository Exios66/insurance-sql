"""Export the tables the casebook queries read to docs/data/, as Parquet.

The SQL console (docs/console.html) runs every query in casebook/ in the reader's
browser, on DuckDB-WASM, against these files. Each table is a warehouse table as dbt
built it, sorted by its key so that a rebuild of the same data writes the same rows in
the same order. tests/test_casebook.py checks that each file still matches the
warehouse and that every casebook query reproduces the mart it shows.
"""
import pathlib

import duckdb

from paths import warehouse_path

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "data"

# console table -> (what it holds, the warehouse query that fills it, sorted by its key)
TABLES = {
    "cas_cells": (
        "Schedule P triangle cells: one row per book, accident year and development lag, "
        "with is_known marking the cells known at 31 December 2007",
        "select * from stg_cas__triangle_cells order by triangle_id, accident_year, dev_lag"),
    "reserve_by_accident_year": (
        "Chapter 7's paid chain-ladder estimate for each accident year of each book",
        """select * exclude (triangle_source) from fct_reserve_by_accident_year
           where triangle_source = 'cas' order by triangle_id, accident_year"""),
    "reserve_estimate": (
        "Chapter 7's estimate for each book: reserve, Mack standard error and coefficient of variation",
        """select * exclude (triangle_source) from fct_reserve_estimate
           where triangle_source = 'cas' order by triangle_id"""),
    "pricing_policies": (
        "French motor policies with their rating factors, exposure, claim count and "
        "training or hold-out sample",
        "select * from int_pricing__policies order by policy_id"),
    "pricing_claims": (
        "French motor claim amounts, one row per claim",
        "select * from stg_fremtpl__claim_amounts order by policy_id, claim_seq"),
    "pricing_holdout_scores": (
        "Every hold-out policy priced by each rating plan fitted on the training sample",
        "select * from fct_pricing__holdout_scores order by plan, policy_id"),
    "ledger_policies": (
        "Policy terms of the synthetic ledger: real exposures, simulated start dates",
        "select * from int_ledger__policies order by policy_id"),
    "ledger_claims": (
        "Claims of the synthetic ledger: real amounts, simulated dates and handling",
        "select * from fct_ledger__claims order by claim_id"),
    "ledger_status": (
        "The synthetic ledger's claim status history as a type-2 dimension",
        "select * from dim_ledger__claim_status_scd2 order by claim_id, version"),
    "ledger_transactions": (
        "The synthetic ledger's payments and case reserve movements",
        "select * from fct_ledger__transactions order by transaction_id"),
}

# the columns that identify a row of each table (its ORDER BY above)
KEYS = {
    "cas_cells": ["triangle_id", "accident_year", "dev_lag"],
    "reserve_by_accident_year": ["triangle_id", "accident_year"],
    "reserve_estimate": ["triangle_id"],
    "pricing_policies": ["policy_id"],
    "pricing_claims": ["policy_id", "claim_seq"],
    "pricing_holdout_scores": ["plan", "policy_id"],
    "ledger_policies": ["policy_id"],
    "ledger_claims": ["claim_id"],
    "ledger_status": ["claim_id", "version"],
    "ledger_transactions": ["transaction_id"],
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(warehouse_path()), read_only=True)
    for name, (_, sql) in TABLES.items():
        path = OUT / f"{name}.parquet"
        # one thread keeps the row groups, and so the bytes, the same on every run
        con.execute("set threads = 1")
        con.execute(f"copy ({sql}) to '{path}' (format parquet, compression zstd)")
        print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.1f} MB)")
    con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
