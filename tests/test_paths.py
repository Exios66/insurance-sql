"""Scripts and tests must open the same warehouse dbt writes (dbt/profiles.yml)."""
import re

from conftest import ROOT
from export_results import write_backtest_csv
from paths import DEFAULT_DB, dbt_target_dir, warehouse_path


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


def test_a_home_relative_override_is_expanded(monkeypatch, tmp_path):
    # dbt hands the profile path to DuckDB, which expands ~; the scripts must agree
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("LOSS_LEDGER_DB", "~/ll.duckdb")
    assert warehouse_path() == tmp_path / "ll.duckdb"


def test_manifest_is_read_from_dbt_target_path(monkeypatch, tmp_path):
    monkeypatch.delenv("DBT_TARGET_PATH", raising=False)
    assert dbt_target_dir() == ROOT / "dbt" / "target"
    # dbt resolves a relative target path against the project directory
    monkeypatch.setenv("DBT_TARGET_PATH", "other-target")
    assert dbt_target_dir() == ROOT / "dbt" / "other-target"
    monkeypatch.setenv("DBT_TARGET_PATH", str(tmp_path))
    assert dbt_target_dir() == tmp_path
    # dbt 1.12 writes ~/x under the project as a literal "~" folder
    monkeypatch.setenv("DBT_TARGET_PATH", "~/x")
    assert dbt_target_dir() == ROOT / "dbt" / "~" / "x"


def test_backtest_csv_can_be_written_under_a_path_with_an_apostrophe(warehouse, tmp_path):
    out = tmp_path / "o'brien" / "backtest.csv"
    out.parent.mkdir()
    write_backtest_csv(warehouse, out)
    assert out.read_text().startswith("triangle_id,")
