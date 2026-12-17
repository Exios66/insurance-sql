import pathlib

import duckdb
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DB = ROOT / "build" / "loss_ledger.duckdb"
RAW = ROOT / "data" / "raw" / "clrd2025.csv"


@pytest.fixture(scope="session")
def warehouse():
    if not DB.exists():
        pytest.fail(f"{DB} not found: run `make build` first")
    con = duckdb.connect(str(DB), read_only=True)
    yield con
    con.close()
