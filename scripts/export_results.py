"""Export the headline marts from the built warehouse to results/.

results/results.json is the single source for every number quoted in README.md and
DESIGN.md. It holds no timestamps, so it changes only when the results change.
"""
import csv
import json
import pathlib

import duckdb

ROOT = pathlib.Path(__file__).resolve().parents[1]
DB = ROOT / "build" / "loss_ledger.duckdb"
OUT = ROOT / "results"


def rows(con, sql):
    rel = con.sql(sql)
    cols = rel.columns
    return [
        {c: (round(v, 6) if isinstance(v, float) else v) for c, v in zip(cols, r)}
        for r in rel.fetchall()
    ]


def build_results(con) -> dict:
    with (ROOT / "data" / "manifest.csv").open(newline="") as f:
        data = {r["name"]: r["sha256"] for r in csv.DictReader(f)}
    return {
        "valuation_year": 2007,
        "data_sha256": data,
        "reference_mack_1993": rows(con, """
            select ultimate, reserve, mack_se from fct_reserve_estimate
            where triangle_id = 'reference:genins'""")[0],
        "quality_funnel": rows(con, "select step, rule, triangles from mart_quality__funnel order by step"),
        "backtest_by_lob": rows(con, """
            select lob, lob_name, triangles, coverage_95, coverage_50, share_above_95,
                   share_below_95, median_error_pct_of_premium, median_mack_cv
            from mart_backtest__by_lob order by is_total, lob"""),
        "sensitivity": rows(con, "select * from mart_backtest__sensitivity order by triangles desc"),
        "pit_deciles": rows(con, "select decile, triangles from mart_backtest__pit_deciles order by decile"),
    }


def main() -> None:
    con = duckdb.connect(str(DB), read_only=True)
    OUT.mkdir(exist_ok=True)
    (OUT / "results.json").write_text(json.dumps(build_results(con), indent=2) + "\n")
    con.sql("""
        copy (
            select triangle_id, company_name, lob, premium_net_total, paid_to_date,
                   round(estimated_reserve, 2) as estimated_reserve, actual_reserve,
                   round(mack_se, 2) as mack_se, round(reserve_p02_5, 2) as reserve_p02_5,
                   round(reserve_p97_5, 2) as reserve_p97_5, round(pit, 6) as pit,
                   flag_mostly_monotone_paid
            from fct_reserve_backtest where is_scored order by triangle_id
        ) to '{}' (header)
    """.format(OUT / "backtest_by_triangle.csv"))
    print(f"wrote {OUT / 'results.json'} and {OUT / 'backtest_by_triangle.csv'}")


if __name__ == "__main__":
    main()
