"""Metamorphic look-ahead test: change the future, and nothing estimated may change.

The warehouse is rebuilt from altered copies of the raw CSV, in which every value of
every cell after 2007 is:
  scaled  - multiplied by a million (catches a read through MAX or SUM);
  negated - made negative (catches a read through MIN or a sign rule);
  nulled  - removed, leaving NULL (catches a read through a NULL count);
  deleted - the whole row removed (catches a read through a row count).
Every model outside staging that is not tagged `scoring` is an estimation model and
must be identical across the builds (floats to a relative 1e-9, since parallel sums
may add in a different order). Scoring models read the outcome after 2007 by design.
They are listed below, so tagging a model `scoring` is a visible change, and the
positive control checks that this comparison does see a change in them.

Staging is the raw data itself (it holds every cell), so it is exempt. So is the
scored set: which books have an outcome to score against is future information.
The pricing models (tag `pricing`, M4) and the synthetic ledger (tag `ledger`, M5)
read only the French motor files, never the CAS data, so they are left out of these
builds; tests/test_pricing.py and tests/test_ledger.py check that neither depends on
a CAS model.
"""
import csv
import json
import math
import os
import pathlib
import subprocess
import sys

import duckdb
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "clrd2025.csv"
VALUATION_YEAR = 2007
FUTURE_VALUE_COLUMNS = [
    "IncurredLosses", "CumPaidLoss", "BulkLoss", "EarnedPremDIR",
    "EarnedPremCeded", "EarnedPremNet", "PostedReserves2007",
]
SCORING_MODELS = {
    "fct_reserve_backtest",
    "mart_backtest__by_interval_width",
    "mart_backtest__by_lob",
    "mart_backtest__pit_deciles",
    "mart_backtest__sensitivity",
    "mart_quality__funnel",
    "fct_method_backtest",
    "mart_method_comparison",
    "fct_incurred_backtest",
    "mart_incurred__scoreboard",
    "mart_benchmark__point_estimates",
}
VARIANTS = ("scaled", "negated", "nulled", "deleted")
DRAWS = 20  # bootstrap draws per replicate: enough to exercise every code path


def _is_future(row: dict) -> bool:
    return int(row["AccidentYear"]) + int(row["DevelopmentLag"]) - 1 > VALUATION_YEAR


def _write_raw(variant: str, folder: pathlib.Path) -> None:
    folder.mkdir(parents=True)
    with RAW.open(newline="") as src, (folder / RAW.name).open("w", newline="") as dst:
        reader = csv.DictReader(src)
        writer = csv.DictWriter(dst, fieldnames=reader.fieldnames)
        writer.writeheader()
        for row in reader:
            if variant != "original" and _is_future(row):
                if variant == "deleted":
                    continue
                for col in FUTURE_VALUE_COLUMNS:
                    value = float(row[col]) if row[col] else 0.0
                    row[col] = {"scaled": repr(value * 1e6 + 1e6),
                                "negated": repr(-abs(value) - 1),
                                "nulled": ""}[variant]
            writer.writerow(row)


def _build(variant: str, tmp: pathlib.Path) -> tuple[pathlib.Path, dict]:
    work = tmp / variant
    _write_raw(variant, work / "raw")
    env = dict(os.environ,
               LOSS_LEDGER_RAW_DIR=str(work / "raw"),
               LOSS_LEDGER_DB=str(work / "warehouse.duckdb"),
               DBT_TARGET_PATH=str(work / "target"),
               DBT_LOG_PATH=str(work / "logs"))
    dbt = pathlib.Path(sys.executable).parent / "dbt"
    args = ["--project-dir", "dbt", "--profiles-dir", "dbt", "--vars", json.dumps({"bootstrap_draws": DRAWS}),
            "--exclude", "tag:pricing", "tag:ledger"]
    for command in ("seed", "run"):
        done = subprocess.run([str(dbt), command, *args], cwd=ROOT, env=env, capture_output=True, text=True)
        assert done.returncode == 0, f"dbt {command} failed for {variant}:\n{done.stdout[-3000:]}"
    manifest = json.loads((work / "target" / "manifest.json").read_text())
    return work / "warehouse.duckdb", manifest


@pytest.fixture(scope="module")
def builds(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("lookahead")
    out = {v: _build(v, tmp) for v in ("original", *VARIANTS)}
    con = duckdb.connect()
    for v, (db, _) in out.items():
        con.sql(f"attach '{db}' as {v} (read_only)")
    yield con, out["original"][1]
    con.close()


def _models(manifest: dict) -> dict[str, bool]:
    """Every reserving model outside staging, mapped to whether it is tagged `scoring`."""
    return {
        n["name"]: "scoring" in n["tags"]
        for n in manifest["nodes"].values()
        if n["resource_type"] == "model" and n["package_name"] == "loss_ledger"
        and "staging" not in n["fqn"] and "pricing" not in n["tags"] and "ledger" not in n["tags"]
    }


def _differences(con, db_a: str, db_b: str, table: str) -> list[str]:
    """Rows that differ between the same table in two builds: exact for every column
    but floats, which may differ by a relative 1e-9."""
    cols = con.sql(f"describe {db_a}.main.{table}").fetchall()
    floats = {c for c, t, *_ in cols if t in ("DOUBLE", "FLOAT") or t.startswith("DECIMAL")}
    names = [c for c, *_ in cols]
    order = ", ".join([f'"{c}"' for c in names if c not in floats] + [f'"{c}"' for c in names if c in floats])
    a = con.sql(f"select * from {db_a}.main.{table} order by {order}").fetchall()
    b = con.sql(f"select * from {db_b}.main.{table} order by {order}").fetchall()
    if len(a) != len(b):
        return [f"{table}: {len(a)} rows against {len(b)}"]
    diffs = []
    for ra, rb in zip(a, b):
        for name, x, y in zip(names, ra, rb):
            if name in floats and x is not None and y is not None:
                same = math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-9) or (math.isnan(x) and math.isnan(y))
            else:
                same = x == y
            if not same:
                diffs.append(f"{table}.{name}: {x!r} against {y!r}")
                break
        if len(diffs) > 5:
            break
    return diffs


def test_scoring_models_are_exactly_the_listed_ones(builds):
    _, manifest = builds
    tagged = {m for m, scoring in _models(manifest).items() if scoring}
    assert tagged == SCORING_MODELS


@pytest.mark.parametrize("variant", VARIANTS)
def test_no_estimate_changes_when_the_future_does(builds, variant):
    con, manifest = builds
    estimation = sorted(m for m, scoring in _models(manifest).items() if not scoring)
    # every a-priori input of M3b is an estimation model, so the future cannot reach it
    assert {"int_quality__triangle_rules", "fct_reserve_estimate", "fct_reserve_odp",
            "int_bootstrap__reserve_draws", "fct_reserve_apriori", "fct_reserve_methods",
            "fct_method_reserve_draws", "fct_incurred_reserve_estimate",
            "fct_carried_reserve"} <= set(estimation)
    diffs = [d for m in estimation for d in _differences(con, "original", variant, m)]
    assert not diffs, "\n".join(diffs)


def test_the_comparison_sees_a_change_in_the_future(builds):
    """Positive control: the same comparison does flag the scoring models."""
    con, _ = builds
    for variant in ("scaled", "negated"):
        assert _differences(con, "original", variant, "fct_reserve_backtest")
    scored = con.sql("""
        select (select count(*) from original.main.fct_reserve_backtest where is_scored),
               (select count(*) from deleted.main.fct_reserve_backtest where is_scored)""").fetchall()[0]
    assert scored[0] > 0 and scored[1] == 0
