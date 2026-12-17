"""Scripts and tests must open the same warehouse dbt writes (dbt/profiles.yml)."""
import re

from conftest import ROOT
from paths import DEFAULT_DB, warehouse_path


def test_default_matches_the_dbt_profile(monkeypatch):
    monkeypatch.delenv("LOSS_LEDGER_DB", raising=False)
    profile = (ROOT / "dbt" / "profiles.yml").read_text()
    assert re.search(r"env_var\('LOSS_LEDGER_DB', '([^']+)'\)", profile).group(1) == DEFAULT_DB
    assert warehouse_path() == ROOT / DEFAULT_DB


def test_env_var_is_honoured(monkeypatch, tmp_path):
    monkeypatch.setenv("LOSS_LEDGER_DB", "elsewhere/ll.duckdb")
    assert warehouse_path() == ROOT / "elsewhere" / "ll.duckdb"
    monkeypatch.setenv("LOSS_LEDGER_DB", str(tmp_path / "abs.duckdb"))
    assert warehouse_path() == tmp_path / "abs.duckdb"
