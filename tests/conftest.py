import pathlib
import sys

import duckdb
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from paths import warehouse_path  # noqa: E402

RAW = ROOT / "data" / "raw" / "clrd2025.csv"


@pytest.fixture(scope="session")
def warehouse():
    db = warehouse_path()
    if not db.exists():
        pytest.fail(f"{db} not found: run `make build` first")
    con = duckdb.connect(str(db), read_only=True)
    yield con
    con.close()
