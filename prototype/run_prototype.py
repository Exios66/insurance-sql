"""Feasibility prototype for the Loss Ledger SQL project.

1. Verify: the SQL chain-ladder + Mack implementation must reproduce the reference
   Python package `chainladder` on the Taylor-Ashe (GenIns) triangle used in Mack (1993).
2. Backtest: run the same SQL over every clean triangle in the CAS Loss Reserve
   Database (2025 edition), estimating at 31 Dec 2007 and scoring against 2016 actuals.
"""
import json
import pathlib

import chainladder as cl
import duckdb

ROOT = pathlib.Path(__file__).parent
SQL = ROOT / "sql"


def run(con, name):
    con.execute((SQL / name).read_text())


con = duckdb.connect()
run(con, "00_macros.sql")

# ---- 1. Verification on GenIns ------------------------------------------------
con.execute("""
    create or replace view tri_known as
    select 'genins' as tri_id, origin as ay, development - origin + 1 as lag, "values" as c
    from read_csv_auto('data/genins.csv')
""")
run(con, "30_chain_ladder_mack.sql")
sql_ay = con.sql("select ay, ultimate, reserve, sqrt(mse) se from cl_by_ay order by ay").fetchall()
sql_tot = con.sql("select ultimate, reserve, mack_se from cl_by_triangle").fetchall()[0]

# Mack's own extrapolation rule for the last sigma, as in the 1993 paper.
dev = cl.Development(sigma_interpolation="mack").fit_transform(cl.load_sample("genins"))
ref = cl.MackChainladder().fit(dev)
summary = ref.summary_.to_frame().fillna(0)
ref_ult = summary["Ultimate"].tolist()
ref_se_ay = summary["Mack Std Err"].tolist()
ref_total_se = float(ref.total_mack_std_err_.values.ravel()[0])

max_ult_diff = max(abs(a[1] - b) for a, b in zip(sql_ay, ref_ult))
max_se_diff = max(abs(a[3] - b) for a, b in zip(sql_ay, ref_se_ay))
print("GenIns verification")
print(f"  total ultimate  SQL {sql_tot[0]:,.0f}   reference {sum(ref_ult):,.0f}")
print(f"  total reserve   SQL {sql_tot[1]:,.0f}")
print(f"  total Mack SE   SQL {sql_tot[2]:,.0f}   reference {ref_total_se:,.0f}")
print(f"  max |diff| per accident year: ultimate {max_ult_diff:.4f}, Mack SE {max_se_diff:.4f}")
assert max_ult_diff < 0.01 and max_se_diff < 0.01 and abs(sql_tot[2] - ref_total_se) < 0.01

# ---- 2. Backtest on the CAS Loss Reserve Database ------------------------------
run(con, "10_staging.sql")
run(con, "20_quality.sql")
con.execute("""
    create or replace view tri_known as
    select s.tri_id, s.ay, s.lag, s.paid_cum as c
    from stg_cells s join dq_triangle d using (tri_id)
    where d.passes_all and s.is_known
""")
run(con, "30_chain_ladder_mack.sql")
run(con, "40_backtest.sql")

print("\nData-quality funnel"); con.sql("from dq_funnel").show()
print("Backtest by line of business (paid chain-ladder, Mack lognormal intervals)")
con.sql("from bt_by_lob").show()
print("PIT deciles (flat = calibrated)"); con.sql("from bt_pit_deciles").show()

out = {
    "genins": {"ultimate": sql_tot[0], "reserve": sql_tot[1], "mack_se": sql_tot[2],
               "ref_mack_se": ref_total_se, "max_abs_diff_ultimate": max_ult_diff,
               "max_abs_diff_se": max_se_diff},
    "funnel": con.sql("from dq_funnel").df().to_dict("records"),
    "by_lob": con.sql("from bt_by_lob").df().fillna("ALL").to_dict("records"),
    "pit_deciles": con.sql("from bt_pit_deciles").df().to_dict("records"),
}
(ROOT / "prototype_results.json").write_text(json.dumps(out, indent=2, default=float))
con.sql("copy bt_triangle to 'prototype_backtest.csv' (header)")
print("wrote prototype_results.json and prototype_backtest.csv")
