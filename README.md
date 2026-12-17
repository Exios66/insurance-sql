# Loss Ledger

**An insurance data warehouse and reserving backtest, written in SQL.**

*Do actuarial reserve intervals mean what they say?* At the end of 2007, 332 US insurer books (one insurer group in one line of business) still owed money on past accidents, and nine years later we know what they actually paid. Using only what their regulatory filings showed in 2007, Loss Ledger rebuilds the industry-standard paid chain-ladder estimate of that debt and its Mack uncertainty interval in SQL, then scores every one against the outcome.

**[Read the interactive report →](https://exios66.github.io/insurance-sql/)**

> **The finding:** Mack's nominal **95% intervals captured only 76%** of actual outcomes, and the **50% intervals only 31%**. The central estimates were close to unbiased (median error +0.1% of premium), but the intervals were far too narrow.

| Line of business | Books | In 95% interval | In 50% interval | Above | Below | Median error, % of premium |
|---|---:|---:|---:|---:|---:|---:|
| Commercial auto liability | 94 | 79% | 32% | 14% | 7% | −0.8 |
| Medical malpractice | 6 | 67% | 33% | 33% | 0% | −6.7 |
| Other liability | 88 | 74% | 35% | 17% | 9% | −0.3 |
| Private passenger auto liability | 96 | 77% | 25% | 4% | 19% | +0.4 |
| Product liability | 10 | 80% | 40% | 10% | 10% | +7.1 |
| Workers' compensation | 38 | 68% | 29% | 18% | 13% | +0.6 |
| **All lines** | **332** | **76%** | **31%** | **13%** | **12%** | **+0.1** |

"Above" and "below" are outcomes outside the 95% interval on each side; a calibrated model puts 2.5% on each. Where each outcome landed in its predicted distribution (the probability integral transform) should be uniform; instead it piles up at both ends:

```
PIT decile   books (33 expected in each if calibrated)
0.0–0.1  █████████████████████████████████████████████████████████████████ 65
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

It doesn't hinge on how the data was filtered: books whose cumulative paid almost never decreases (159) give 74% and 31%; the larger half of books by premium (166) give 75% and 28%.

## Quick start

```bash
uv sync      # Python 3.13, dbt-duckdb, test dependencies
make all     # fetch + hash-check the data, build and test the warehouse, run the golden tests
```

`make report` rebuilds the published page, `docs/index.html`, from the exported results. The warehouse is written to `build/loss_ledger.duckdb`; the headline numbers are exported to [`results/results.json`](results/results.json) and per-book estimates to [`results/backtest_by_triangle.csv`](results/backtest_by_triangle.csv).

## How it works

```mermaid
flowchart LR
  raw[(CAS Loss Reserve DB<br/>Schedule P, SHA-256 pinned)] --> stg[stg_cas__triangle_cells]
  ref[(Mack 1993 reference<br/>triangle, seed)] --> stgr[stg_reference__genins]
  stg --> q[int_quality__triangle_rules] --> funnel[mart_quality__funnel]
  stg --> known[int_reserving__known_cells<br/>cells known at 2007 only]
  q --> known
  stgr --> known
  known --> links[int_reserving__link_ratios] --> dev[int_reserving__development_factors<br/>f, sigma², CDF]
  dev --> ay[fct_reserve_by_accident_year<br/>ultimate, reserve, Mack SE]
  ay --> est[fct_reserve_estimate<br/>totals with covariance]
  est --> bt[fct_reserve_backtest<br/>vs. 2016 actuals, PIT]
  bt --> lob[mart_backtest__by_lob]
  bt --> pit[mart_backtest__pit_deciles]
  bt --> sens[mart_backtest__sensitivity]
```

All of the actuarial work happens in SQL ([`dbt/models`](dbt/models)), on DuckDB through dbt:

- **Valuation cut.** Staging marks every cell after calendar year 2007 as unknown. The estimation input contains only known cells, and a test fails the build if a single future cell leaks in.
- **Data quality as data.** Each rule is a named boolean column, and the funnel shows how many books each rule removes: 772 → 665 complete 10 × 10 squares → 462 with positive premium → 334 with positive paid in every known cell → 332 with a non-zero reserve to score.
- **Chain-ladder.** Volume-weighted development factors, cumulative factors as `exp(sum(ln f))` window products, and the latest diagonal via `arg_max`.
- **Mack (1993) standard errors.** Process and parameter variance per accident year, Mack's rule for extrapolating the last sigma, and the covariance between accident years that share estimated factors.
- **Calibration.** A method-of-moments lognormal per book and the probability integral transform, using normal and lognormal CDFs written as SQL macros (DuckDB has none built in).

## Why you can trust the numbers

| Check | What it proves |
|---|---|
| `assert_reproduces_mack_1993` (dbt) and `test_reference_mack_1993.py` | The Taylor–Ashe triangle from Mack's paper flows through the **production** models and reproduces the published total ultimate 53,038,946 and standard error 2,447,095, and every accident year matches the `chainladder` package |
| `test_cas_triangles_match_chainladder.py` | 40 real books across the lines match `chainladder` fitted independently from the raw CSV (ultimates to 1e-9, standard errors to 1e-6 relative) |
| `assert_no_lookahead` | No cell after the valuation year reaches the estimation models |
| `development_factors_are_volume_weighted` (dbt unit test) | Factors are weighted by volume, not a simple average of link ratios |
| `test_udfs.py` | The SQL normal CDF is within 2e-7 of `math.erf`; the lognormal CDF matches SciPy |
| 50+ dbt schema tests | Grain uniqueness, relationships, accepted values and ranges on every layer |
| `test_results.py` | The committed `results/` and the numbers quoted in this README match the pipeline |
| `data/manifest.csv` | The raw file is SHA-256 pinned; any change stops the build |

`make all` runs every one of these checks, and it must pass from a clean clone before anything is merged into `main`.

## Data

[CAS Loss Reserve Database](https://www.casact.org/publications-research/research/research-resources/loss-reserving-data-pulled-naic-schedule-p), 2025 edition: NAIC Schedule P filings for US insurer groups, accident years 1998–2007, each developed ten years to 2016, across six lines of business. Fetched from the copy distributed with the [`chainladder`](https://github.com/casact/chainladder-python) package (v0.10.1) and checked against a pinned hash.

## Limits

- **Aggregated data.** Schedule P reports company × line × year totals, not individual claims.
- **Filtered set.** Results describe the 332 books that pass the quality rules, which are likely to be reasonably sized and active; the excluded books are listed in `int_quality__triangle_rules`.
- **One valuation year.** Every book is evaluated at 2007, so a shock shared across insurers in 2008–2016 affects many books at once: the 332 books are not 332 independent trials.
- **One method so far.** Paid chain-ladder with lognormal intervals. Incurred losses, Bornhuetter–Ferguson and bootstrap intervals are planned in [`DESIGN.md`](DESIGN.md).

## Repository layout

```
├── dbt/                 models (staging → intermediate → marts), seeds, macros, tests
├── tests/               golden tests against chainladder, SciPy and Mack (1993)
├── scripts/             data fetch with hash check; results export
├── data/manifest.csv    raw data source and SHA-256 pin (data/raw/ is git-ignored)
├── results/             exported headline numbers and per-book estimates
├── report/              template, styles and charts for the published report
├── docs/                the built report (served by GitHub Pages; generated, do not edit)
├── prototype/           the original feasibility prototype, kept for provenance
└── DESIGN.md            full project design and roadmap
```
