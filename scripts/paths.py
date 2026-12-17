"""Paths shared by the scripts and tests, so they always agree with dbt's profile."""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_DB = "build/loss_ledger.duckdb"


def warehouse_path() -> pathlib.Path:
    """The DuckDB file dbt writes: $LOSS_LEDGER_DB if set (relative to the repository
    root, as in dbt/profiles.yml), otherwise build/loss_ledger.duckdb."""
    path = pathlib.Path(os.environ.get("LOSS_LEDGER_DB", DEFAULT_DB))
    return path if path.is_absolute() else ROOT / path
