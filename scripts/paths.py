"""Paths shared by the scripts and tests, so they always agree with dbt's profile."""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_DB = "build/loss_ledger.duckdb"


def warehouse_path() -> pathlib.Path:
    """The DuckDB file dbt writes: $LOSS_LEDGER_DB if set (relative to the repository
    root, as in dbt/profiles.yml), otherwise build/loss_ledger.duckdb."""
    # DuckDB expands a leading ~, so it must be expanded before the root is joined
    path = pathlib.Path(os.environ.get("LOSS_LEDGER_DB", DEFAULT_DB)).expanduser()
    return path if path.is_absolute() else ROOT / path


def dbt_target_dir() -> pathlib.Path:
    """Where dbt writes its manifest: $DBT_TARGET_PATH if set (relative to the dbt project,
    as dbt resolves it), otherwise dbt/target. Unlike DuckDB, dbt does not expand ~, so
    neither does this."""
    path = pathlib.Path(os.environ.get("DBT_TARGET_PATH", "target"))
    return path if path.is_absolute() else ROOT / "dbt" / path


def raw_dir() -> pathlib.Path:
    """Where dbt reads the raw files: $LOSS_LEDGER_RAW_DIR if set (relative to the
    repository root, where make runs dbt), otherwise data/raw."""
    path = pathlib.Path(os.environ.get("LOSS_LEDGER_RAW_DIR", "data/raw")).expanduser()
    return path if path.is_absolute() else ROOT / path
