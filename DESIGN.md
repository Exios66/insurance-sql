# Loss Ledger: design

**An insurance data warehouse and reserving backtest, written in SQL.**
*Do actuarial reserve intervals mean what they say? 332 real insurers' books, scored against what they actually paid.*

Status: **M1 (reserving core) is built**: the dbt warehouse in `dbt/`, golden tests in `tests/`, and `make all` reproduces every number in this document from a clean clone. The numbers come from [`results/results.json`](results/results.json). The original feasibility prototype is kept in `prototype/`.

---

## 1. Why this project, and why this shape

**The gap.** SQL appears in my skills list and coursework, but no featured project centres on it. In the portfolio it shows up only as plumbing (SQLite in Claims Desk MCP and Mailroom Reloaded, DuckDB in Crypto Signal Research). A reviewer screening for a data scientist or analyst role cannot currently *see* that I write serious SQL.

**The fit.** The project is designed to extend threads the portfolio already has, not to start a new one:

| Existing thread | Where it shows up today | How Loss Ledger extends it |
|---|---|---|
| Insurance | Digital-Mailroom (AmFam), Telematics Risk Model, Claims Desk MCP | Covers the other half of insurance analytics: reserving (what we owe on past claims), next to the pricing (what to charge) that Telematics covers |
| Calibration: "confidence that means something" | Mailroom-ML, Crypto Signal Research | Asks the same question of an industry-standard actuarial method, on real data |
| Evaluations that hold up | Claims Desk eval, pre-registered Crypto study | Golden tests against published figures; a real out-of-sample backtest; the data-quality funnel shown, not hidden |
| Operations / QA (Meijer) | Résumé | Data-quality rules as first-class, auditable tables |

**What it must demonstrate, for a hiring reader.** (1) Fluent analytical SQL: window functions, recursive CTEs, grouping sets, pivots, range joins, macros. (2) Analytics engineering: layered models, tests, documentation, lineage. (3) Statistical thinking expressed in SQL, not exported to Python to do the hard part. (4) Judgment: honest limits, sensitivity checks, and a finding someone could check.

## 2. The headline (already proven by the prototype)

> On 31 December 2007, 332 US insurer × line-of-business books from Schedule P estimated their outstanding claims with the paid chain-ladder method. Nine years later we know what they actually paid. **The method's nominal 95% intervals (Mack 1993) captured only 76% of the outcomes, and its 50% intervals only 31%.** The central estimates were close to unbiased (median error +0.1% of premium); the intervals were too narrow.

| Line of business | Triangles | In 95% interval | In 50% interval | Above | Below | Median error, % of premium |
|---|---:|---:|---:|---:|---:|---:|
| Commercial auto | 94 | 79% | 32% | 14% | 7% | −0.8 |
| Medical malpractice | 6 | 67% | 33% | 33% | 0% | −6.7 |
| Other liability | 88 | 74% | 35% | 17% | 9% | −0.3 |
| Private passenger auto | 96 | 77% | 25% | 4% | 19% | +0.4 |
| Product liability | 10 | 80% | 40% | 10% | 10% | +7.1 |
| Workers' comp | 38 | 68% | 29% | 18% | 13% | +0.6 |
| **All** | **332** | **76%** | **31%** | **13%** | **12%** | **+0.1** |

Calibration histogram (probability integral transform, in deciles; a calibrated model gives ~33 per bar):

```
0.0–0.1  ████████████████████████████████████████████████████████████████▌ 65
0.1–0.2  ██████████████████████████████ 30
0.2–0.3  ████████████████████ 20
0.3–0.4  ██████████████████ 18
0.4–0.5  █████████████████████ 21
0.5–0.6  █████████████████████ 21
0.6–0.7  ████████████████████ 20
0.7–0.8  ████████████████████ 20
0.8–0.9  █████████████████████████████████ 33
0.9–1.0  ████████████████████████████████████████████████████████████████████████████████████ 84
```

The U shape is the signature of overconfident intervals. It is the same failure mode as an uncalibrated classifier, which makes it a natural companion to Mailroom-ML.

**Sensitivity.** Restricting to the 159 triangles whose cumulative paid almost never decreases gives 74% coverage of the 95% interval and 31% of the 50% interval: the finding does not depend on that filtering choice. The larger half of books by premium (166) gives 75% and 28%.

**Correctness.** The SQL chain-ladder and Mack standard errors reproduce the Taylor–Ashe example in Mack (1993) to the dollar (ultimate 53,038,946; total standard error 2,447,095), checked cell by cell against the `chainladder` Python package (max difference 0.0000). Forty real CAS books, spread across the lines, also match `chainladder` fitted independently from the raw CSV.

## 3. Data

| Source | What it is | Real or synthetic | Used for |
|---|---|---|---|
| **CAS Loss Reserve Database, 2025 edition** | NAIC Schedule P for 772 insurer × line triangles, accident years 1998–2007, developed 10 years to 2016, six lines of business. Includes the realized "lower triangle" | Real, public (Casualty Actuarial Society; mirrored in the `chainladder` package) | Reserving marts, backtest, calibration |
| **freMTPL2freq / freMTPL2sev** | 678,013 French motor third-party liability policies with exposure, rating factors and claim counts; 26,639 claim amounts | Real, public (OpenML 41214 / 41215; CASdatasets). Row counts are from the dataset documentation; confirm at ingest | Pricing marts: frequency, severity, relativities, Gini |
| **Claim transaction ledger** | Claim-level payments, reserve changes, status history, adjusters, policy terms | **Synthetic**, generated *in SQL* from the real freMTPL2sev claim amounts (real totals, simulated timing). Labelled as such everywhere | The engineering patterns that need transactional data: SCD2, as-of queries, gaps-and-islands, anomaly detection |

Raw files are pinned by SHA-256 in `data/manifest.csv`; the build refuses to run on a mismatch.

## 4. Architecture

```mermaid
flowchart LR
  subgraph raw[raw — immutable files, hashed]
    A[CAS LRDB 2025 CSV]
    B[freMTPL2 freq/sev]
    C[ledger seed: generate_series + hash-based RNG]
  end
  subgraph dbt[dbt-duckdb models]
    S[staging<br/>typed, renamed, one row per grain]
    I[intermediate<br/>link ratios, exposures, episodes]
    M[marts<br/>reserving · pricing · claims ops · data quality]
  end
  raw --> S --> I --> M
  M --> P[(Parquet exports)]
  P --> W[Quarto report + DuckDB-WASM<br/>SQL console on GitHub Pages]
  M --> T[golden tests<br/>pytest + dbt tests]
  S -. same models .-> PG[(Postgres run<br/>portability check)]
```

- **Engine: DuckDB.** Fast on a laptop, reads Parquet and CSV directly, and runs in the browser through DuckDB-WASM, so the published report can let a visitor run the real queries. This echoes Neuron Atlas's live-in-browser approach.
- **Modelling: dbt (dbt-duckdb).** This is the analytics-engineering standard: `ref()` lineage, schema tests, generated docs, and a lineage graph to show.
- **Portability: Postgres.** A `make postgres` target runs the staging and reserving models on Postgres 16 as well (in Docker). The few dialect differences (macros vs functions, `arg_max`, `PIVOT`) are isolated in `macros/` with a short write-up. This shows I can write SQL that isn't tied to one engine.
- **Lint and style: sqlfluff** with a committed config, run by `make lint`.

## 5. Data model

```mermaid
erDiagram
  dim_company ||--o{ fct_triangle_cell : reports
  dim_line_of_business ||--o{ fct_triangle_cell : classifies
  fct_triangle_cell }o--|| dim_valuation : "as of"
  dim_policy ||--o{ fct_policy_exposure : earns
  dim_policy ||--o{ fct_claim : has
  dim_driver ||--o{ dim_policy : holds
  dim_region ||--o{ dim_policy : rated_in
  fct_claim ||--o{ fct_claim_transaction : "payments & reserve changes"
  fct_claim ||--o{ dim_claim_status_scd2 : "status history"
  dim_adjuster ||--o{ fct_claim : handles
  dim_date ||--o{ fct_claim_transaction : on
```

Grain is documented for every fact table (`fct_triangle_cell`: one company × line × accident year × lag; `fct_claim_transaction`: one money movement). `dim_policy` and `dim_claim_status_scd2` are type-2 slowly changing dimensions with `valid_from` / `valid_to`.

## 6. The SQL casebook

The core of the portfolio piece. Each chapter is one business question, the SQL that answers it, the result, and a short "technique" note. Chapters 1, 7 and 8 already run in the prototype.

| # | Business question | SQL techniques shown | Data |
|---|---|---|---|
| 1 | Which data can we trust? A data-quality funnel with every rule named and counted | `LAG` window checks, boolean rule columns, `UNION ALL` funnel, dbt tests | CAS |
| 2 | How much exposure did each policy earn in each calendar year? | Date spine with `generate_series`, range join on overlapping intervals | Ledger |
| 3 | What are frequency and severity by rating factor, with subtotals? | `GROUPING SETS` / `ROLLUP`, `FILTER`, safe ratios | freMTPL2 |
| 4 | How much should a small region trust its own experience? | Bühlmann–Straub credibility computed from variance components in SQL | freMTPL2 |
| 5 | How well does a rating plan rank risk? | Lorenz curve and Gini with cumulative window sums (ties to Telematics) | freMTPL2 |
| 6 | Multiplicative relativities without a GLM library | Bailey minimum-bias iteration as a **recursive CTE**, checked against a statsmodels Poisson GLM | freMTPL2 |
| 7 | What do we still owe on past accidents? | Triangles via `PIVOT`, volume-weighted link ratios, `exp(sum(ln f))` product windows, Mack standard errors with correlated-year covariance | CAS |
| 8 | Did the reserve intervals mean what they said? | Backtest join to realized lower triangle, normal and lognormal CDF as SQL macros, PIT histogram, coverage by line | CAS |
| 9 | Does a premium-anchored method calibrate better? | Bornhuetter–Ferguson and Cape Cod beside chain-ladder; paid vs incurred; scored on the same backtest | CAS |
| 10 | What did we believe about this claim on 30 June? | SCD2 status history, **as-of joins** (`ASOF JOIN` in DuckDB, `LATERAL` in Postgres) | Ledger |
| 11 | When do claims reopen, and for how long? | Gaps-and-islands episodes (`ROW_NUMBER` difference trick), duration percentiles | Ledger |
| 12 | Are any payment streams suspicious? | Benford first-digit test with chi-square in SQL; robust z-scores (median absolute deviation) per adjuster; planted anomalies with a precision/recall check | Ledger |
| 13 | Why is this query slow, and what fixed it? | `EXPLAIN ANALYZE`, join order, pre-aggregation, Parquet partitioning; before/after timings in a table | All |

Chapter 9 turns the headline into a comparison: if Bornhuetter–Ferguson's intervals (via the bootstrap or Mack-style approximation) calibrate better on the same 332 triangles, that is a second, sharper finding. If they don't, that is reported as well.

## 7. Verification: how a reader can trust it

- **Golden tests (pytest).** The SQL must reproduce, to a set tolerance: Mack (1993) Taylor–Ashe (done, exact); the `chainladder` package on a sample of CAS triangles; statsmodels Poisson GLM relativities (chapter 6); a hand-computed Gini on a 10-row fixture.
- **dbt tests.** Uniqueness and not-null on every grain key, relationships between facts and dimensions, accepted values for line of business, and custom tests: cumulative paid non-decreasing *except where recorded as a recovery*, exposure in (0, 1] per policy-year, SCD2 intervals do not overlap.
- **Backtest hygiene.** Nothing after calendar year 2007 is visible to the estimation models: the `is_known` flag lives in staging and a dbt test asserts that no estimation model reads an unknown cell.
- **Sensitivity checks.** Every filter in the quality funnel gets a "with / without" result (the prototype already does this for the monotone-paid rule).
- **One local gate, no hosted CI.** `make all` builds and tests everything on DuckDB and must pass from a clean clone before any squash merge into `main`. The published report is built from the same commit, and every number on it is read from `results.json`, never typed by hand.

## 8. Deliverables

1. **Repository** (this one), with the structure below and a README that leads with the finding and a 60-second quick start (`uv sync && make all`).
2. **Interactive report on GitHub Pages** (Quarto, matching the portfolio's look). It includes the casebook chapters, charts (PIT histogram, coverage by line, a triangle heatmap, a Lorenz curve), and a **DuckDB-WASM SQL console** preloaded with each chapter's query against the published Parquet files.
3. **Portfolio case-study page** `projects/loss-ledger.qmd` in the `resume` repo, following its conventions: project-nav (Case study · Interactive report · Code), At-a-glance stats, a "Terms used on this page" glossary, a synthetic-data caveat for the ledger, a cover SVG and a Mermaid diagram partial.
4. **Résumé entry** (draft):
   > **Loss Ledger** — *Insurance data warehouse & reserving backtest · SQL (DuckDB, dbt, Postgres)*
   > Built a dbt + DuckDB warehouse over real Schedule P and French motor data, with chain-ladder and Mack reserving written in pure SQL and verified to the dollar against Mack (1993). Backtested on 332 real insurer books: nominal 95% reserve intervals captured only 76% of realized outcomes.

### Repository layout

```
insurance-sql/
├── README.md                  # finding first, then quick start
├── DESIGN.md                  # this document
├── Makefile                   # make data | build | test | report | all
├── data/manifest.csv          # source URLs + SHA-256 pins (raw files git-ignored)
├── dbt/
│   ├── models/{staging,intermediate,marts/{reserving,pricing,claims,quality}}/
│   ├── macros/                # norm_cdf, lognorm_cdf, dialect shims
│   └── tests/                 # custom data tests
├── casebook/NN_<question>.sql # the 13 showcase queries, each standalone
├── tests/                     # pytest golden tests
├── report/                    # Quarto site + DuckDB-WASM console
├── prototype/                 # the feasibility prototype (kept for provenance)
```

## 9. Milestones

Each milestone ends in something shippable, so the project is portfolio-worthy even if later ones slip.

| Milestone | Scope | Done when |
|---|---|---|
| **M1 Reserving core** ✅ | dbt project, CAS staging, quality funnel, chain-ladder + Mack marts, backtest, golden tests | `make all` reproduces section 2's table from a clean clone |
| **M2 Report v1** | Quarto report for chapters 1, 7, 8; charts; publish to Pages; portfolio card + case-study page | Live URL; numbers read from `results.json` |
| **M3 Pricing marts** | freMTPL2 ingest; chapters 3–6; GLM golden test | Relativities match statsmodels within 0.5% |
| **M4 Claims ledger** | SQL data generator; SCD2; chapters 2, 10–12 with planted anomalies | Anomaly detection precision/recall reported |
| **M5 Method comparison** | Chapter 9: BF, Cape Cod, incurred vs paid on the same backtest | Comparison table with intervals |
| **M6 Polish** | DuckDB-WASM console, Postgres portability run, chapter 13 performance study, sqlfluff clean | Console runs every casebook query in the browser |

M1 + M2 alone are a complete, strong portfolio piece; M3–M6 deepen it.

## 10. Limits to state up front

- **Schedule P is aggregated.** It reports company × line × year totals, not individual claims, so it cannot show claim-level behaviour. That is why the ledger exists, and the ledger is synthetic.
- **The backtest set is filtered.** 772 → 334 triangles pass the quality rules (complete square, positive premium, positive paid). Two more drop out because their estimated reserve or standard error is zero, leaving 332. Excluded books are likely to be mostly small or in run-off; M1 should check this. Results describe reasonably sized, active books.
- **Paid chain-ladder only (so far).** Incurred-based and premium-anchored methods may calibrate differently (chapter 9).
- **Intervals assume a lognormal.** It is the standard choice for Mack, and the PIT shape is unlikely to be an artefact of it, but chapter 9 adds a bootstrap as a check.
- **One evaluation year.** All books are evaluated at 2007, so a shock shared across insurers in 2008–2016 (the financial crisis, tort or inflation trends) affects many triangles at once. The 332 triangles are not 332 independent trials. The write-up should say this plainly and, where possible, show coverage by company size and line to see whether the miss is concentrated.
- Earlier work on the 1988–1997 edition of this database (Meyers, CAS Monograph 1, 2015) also found that standard reserving models' intervals were too narrow. Loss Ledger re-asks the question on the newer data, in SQL, and the write-up should cite that work and compare with it.

## 11. The prototype

`prototype/` is the feasibility check behind this document: about 200 lines of DuckDB SQL plus a runner.

```
prototype/
├── sql/00_macros.sql            # norm_cdf, lognorm_cdf (DuckDB has no erf)
├── sql/10_staging.sql           # CAS CSV -> tidy cells, is_known flag at 2007
├── sql/20_quality.sql           # named rules + funnel view
├── sql/30_chain_ladder_mack.sql # link ratios, factors, Mack sigma, MSE incl. covariance
├── sql/40_backtest.sql          # realized outcomes, PIT, coverage by line (ROLLUP)
└── run_prototype.py             # verify vs chainladder on GenIns, then backtest
```

Run it:

```bash
cd prototype && pip install -r requirements.txt && python run_prototype.py
```
