"""The casebook (casebook/*.sql) and the data the SQL console runs it on.

Each casebook file is one chapter's showcase query, written to stand alone: it reads
only the tables published in docs/data/, by their console names, and nothing else.
These tests run every query on those Parquet files, in a fresh in-memory DuckDB as the
browser does, and require it to reproduce the warehouse mart it shows, row for row.
They also require every published file to match the warehouse table it was exported
from, so the console never runs on stale data.
"""
import datetime
import decimal
import math
import pathlib
import re
import sys

import duckdb
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from casebook_results import console, run  # noqa: E402
from export_console_data import KEYS, TABLES  # noqa: E402

CASEBOOK = ROOT / "casebook"
DATA = ROOT / "docs" / "data"
FILES = sorted(CASEBOOK.glob("*.sql"))

# casebook file -> (the warehouse query it must reproduce, the columns that key a row)
EXPECTED = {
    "01_which_data_can_we_trust.sql": (
        "select step, rule, triangles from mart_quality__funnel where step <= 4",
        ["step"]),
    "02_exposure_by_calendar_year.sql": (
        "select * from mart_ledger__exposure_by_year", ["calendar_year"]),
    "03_frequency_and_severity_by_factor.sql": (
        "select * exclude (level_order) from mart_pricing__one_way", ["factor", "level"]),
    "04_credibility_for_small_regions.sql": (
        "select * from mart_pricing__region_credibility", ["region"]),
    "05_gini_of_a_rating_plan.sql": (
        """select plan, policies, exposure, claims, predicted_claims, poisson_deviance,
                  gini, distinct_predictions
           from mart_pricing__gini""", ["plan"]),
    "06_minimum_bias_relativities.sql": (
        """select factor, level, base_level, exposure, claims, frequency,
                  one_way_relativity, relativity, base_frequency
           from fct_pricing__relativities""", ["factor", "level"]),
    "07_chain_ladder_and_mack.sql": (
        """select triangle_id, paid_to_date, ultimate, reserve, mack_se, mack_cv
           from fct_reserve_estimate where triangle_source = 'cas'""", ["triangle_id"]),
    "08_did_the_intervals_hold.sql": (
        """select lob, triangles, coverage_95, coverage_50, share_above_95, share_below_95,
                  median_error_pct_of_premium, median_error_pct_of_reserve, median_mack_cv
           from mart_backtest__by_lob""", ["lob"]),
    "09_bornhuetter_ferguson_and_cape_cod.sql": (
        """select triangle_id, lob, premium_total, cl_reserve, bf_reserve,
                  bf_line_lr_reserve, cc_reserve, cc_decay1_reserve
           from fct_reserve_methods""", ["triangle_id"]),
    "10_as_of_joins.sql": (
        """select valuation_date, claims_reported, claims_open, paid_to_date, case_reserve,
                  incurred
           from mart_ledger__as_of_snapshot""", ["valuation_date"]),
    "11_gaps_and_islands.sql": (
        "select * from mart_ledger__reopen_summary", ["episode_kind"]),
    "12_benford_first_digits.sql": (
        """select sample, digit, observed, n, observed_share, benford_share, expected,
                  chi2_term, chi2, p_value, log10_p_value
           from mart_ledger__benford""", ["sample", "digit"]),
    "12_robust_z_by_adjuster.sql": (
        """select adjuster_id, payments, median_payment, median_of_medians, mad, robust_z
           from mart_ledger__adjuster_screen""", ["adjuster_id"]),
}

REL_TOL = 1e-9



def keyed(rel, key: list[str]) -> tuple[list[str], dict]:
    cols = rel.columns
    idx = [cols.index(k) for k in key]
    out = {}
    for row in rel.fetchall():
        k = tuple(row[i] for i in idx)
        assert k not in out, f"duplicate key {k}"
        out[k] = row
    return cols, out


def same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float, decimal.Decimal)) and not isinstance(a, bool):
        a, b = float(a), float(b)
        return math.isclose(a, b, rel_tol=REL_TOL, abs_tol=1e-12)
    if isinstance(a, datetime.timedelta) or isinstance(b, datetime.timedelta):
        return a == b
    return a == b


def header(path: pathlib.Path) -> tuple[str, list[str]]:
    lines = path.read_text().splitlines()
    title = re.fullmatch(r"-- Chapter (\d+)\. (.+)", lines[0])
    reads = re.fullmatch(r"-- Reads: (.+)", lines[1])
    assert title and reads, f"{path.name}: lines 1-2 must be '-- Chapter N. <question>' and '-- Reads: <tables>'"
    assert path.name.startswith(f"{int(title[1]):02d}_"), f"{path.name}: number differs from its chapter"
    return title[2], [t.strip() for t in reads[1].split(",")]


def test_every_casebook_file_is_checked():
    assert [p.name for p in FILES] == sorted(EXPECTED)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_casebook_reads_only_what_it_declares(path):
    """A query may name only published tables, and exactly those its header lists, so
    the console can say what each one reads and nothing else is needed to run it."""
    _, reads = header(path)
    assert set(reads) <= set(TABLES), f"{path.name} declares an unpublished table"
    sql = re.sub(r"--[^\n]*", "", path.read_text())
    named = {t for t in TABLES if re.search(rf"\b{t}\b", sql)}
    assert named == set(reads), f"{path.name} reads {sorted(named)}, declares {sorted(reads)}"
    # no file paths, no warehouse tables: only the console names
    assert "read_parquet" not in sql and "'docs/" not in sql
    assert not re.search(r"\b(stg|int|fct|dim|mart)_\w+", sql), f"{path.name} names a warehouse table"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_casebook_reproduces_its_mart(path, warehouse):
    expected_sql, key = EXPECTED[path.name]
    con = console()
    got_cols, got = keyed(run(con, path), key)
    want_cols, want = keyed(warehouse.sql(expected_sql), key)
    assert got_cols == want_cols, f"{path.name}: columns differ"
    assert got.keys() == want.keys(), f"{path.name}: rows differ"
    for k, row in want.items():
        for c, a, b in zip(want_cols, got[k], row):
            assert same(a, b), f"{path.name} {k} {c}: casebook {a!r}, warehouse {b!r}"
    con.close()



@pytest.mark.parametrize("name", list(TABLES))
def test_published_data_matches_the_warehouse(name, warehouse):
    """Each Parquet file holds exactly the warehouse table it was exported from: the same
    columns and types, the same rows by key, and the same values, floating-point ones to a
    relative 1e-9 (a rebuild may add doubles in another order). Run `make results` after a
    model changes."""
    path = DATA / f"{name}.parquet"
    assert path.exists(), f"{path.relative_to(ROOT)} is missing: run `make results`"
    sql, key = TABLES[name][1], KEYS[name]
    warehouse.execute(f"create or replace temp view published as select * from read_parquet('{path}')")
    want = warehouse.sql(f"describe ({sql})").fetchall()
    got = warehouse.sql("describe published").fetchall()
    assert [r[:2] for r in got] == [r[:2] for r in want], f"{name}: columns or types differ"
    differs = []
    for col, typ in (r[:2] for r in want):
        if col in key:
            continue
        if typ in ("DOUBLE", "FLOAT"):
            # coalesce: with one side NULL the tolerance test is NULL, which must count as a difference
            differs.append(f"not (p.{col} is not distinct from w.{col} or coalesce(abs(p.{col} - w.{col}) "
                           f"<= 1e-9 * greatest(abs(p.{col}), abs(w.{col})), false))")
        else:
            differs.append(f"p.{col} is distinct from w.{col}")
    on = " and ".join(f"p.{k} = w.{k}" for k in key)
    bad = warehouse.sql(f"""
        select count(*) from (select *, true as in_p from published) as p
        full join (select *, true as in_w from ({sql})) as w on {on}
        where p.in_p is null or w.in_w is null or {" or ".join(differs)}""").fetchall()[0][0]
    dupes = warehouse.sql(f"select count(*) - count(distinct ({', '.join(key)})) from published").fetchall()[0][0]
    assert dupes == 0, f"{name}: the key {key} is not unique"
    assert bad == 0, f"{name}: {bad} rows differ from the warehouse: run `make results`"

def test_readme_counts_the_casebook():
    readme = (ROOT / "README.md").read_text()
    assert f"the standalone queries behind chapters 1 to {max(int(p.name[:2]) for p in FILES)} of the three cases, {len(FILES)} in all" in readme
