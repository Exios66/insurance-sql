# Loss Ledger

**An insurance data warehouse and reserving backtest, written in SQL.**

*Do actuarial reserve intervals mean what they say?* At the end of 2007, 332 US insurer books (one insurer group in one line of business) still owed money on past accidents, and nine years later we know what they actually paid. Taking each book's payment history as it stood at the end of 2007, Loss Ledger applies the industry-standard paid chain-ladder estimate and Mack's (1993) uncertainty interval in SQL, then scores every interval against the outcome.

**[Read the interactive report →](https://exios66.github.io/insurance-sql/)**

> **The finding:** Mack's nominal **95% intervals captured only 76%** of actual outcomes (95% CI 71–80%, resampling whole insurer groups), and the **50% intervals only 31%** (26–36%). They missed most on the books where they were narrowest: 64% coverage for the narrowest quarter, against 80% for the rest. Pooled across lines the median estimate was close (+1.1% of the reserve), but within lines it ran in opposite directions, from 9.8% short in commercial auto to 6.0% over in private passenger auto.

| Line of business | Books | In 95% interval | In 50% interval | Above | Below | Median error, % of reserve |
|---|---:|---:|---:|---:|---:|---:|
| Commercial auto liability | 94 | 79% | 32% | 14% | 7% | −9.8 |
| Medical malpractice | 6 | 67% | 33% | 33% | 0% | −58.9 |
| Other liability | 88 | 74% | 35% | 17% | 9% | −1.7 |
| Private passenger auto liability | 96 | 77% | 25% | 4% | 19% | +6.0 |
| Product liability | 10 | 80% | 40% | 10% | 10% | +23.9 |
| Workers' compensation | 38 | 68% | 29% | 18% | 13% | +5.0 |
| **All lines** | **332** | **76%** | **31%** | **13%** | **12%** | **+1.1** |

"Above" and "below" are outcomes outside the 95% interval on each side; a calibrated model puts 2.5% on each. Median error is (estimate − actual) / estimate, so a positive number means the estimate ran over. Medical malpractice and product liability have too few books to read on their own. Where each outcome landed in its predicted distribution (the probability integral transform) should be uniform; instead it piles up at both ends:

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

It doesn't hinge on how the data was filtered or on the interval's shape: books whose cumulative paid fell at most twice before 2008 (269) give 76% and 31%; the larger half by premium (166) give 75% and 28%; adding back the 22 books that fail only the premium rule gives 75% and 31%; and a normal instead of a lognormal interval gives 79% and 35%.

**Is it Mack's formula? No.** A pre-registered test ([`preregistration/m3-method-comparison.md`](preregistration/m3-method-comparison.md)) kept the same chain-ladder and swapped Mack's interval for the over-dispersed Poisson bootstrap (England & Verrall 2002), simulated in SQL with hash-based random numbers. Its 95% intervals caught 79% of outcomes (+3.3 points over Mack, 95% CI +0.3 to +6.2), and its 50% intervals 35%. By the interval score, which charges for width as well as for misses, the two are not distinguishable: the paired difference per unit of premium was −0.24 (−0.83 to 0.09), and the bootstrap scored better on 46% of books (40–52%). So the shortfall is not a quirk of one formula.

**Do other methods do better?** The remaining choices were fixed in [`preregistration/m3b-implementation-notes.md`](preregistration/m3b-implementation-notes.md) before any of these scores. Against a matched chain-ladder bootstrap on the same 332 books, Bornhuetter–Ferguson is mixed: the paired difference per unit of premium was 0.645 (0.048 to 1.518), Holm-adjusted p 0.029, and it scored better on 32% of books (26–37%). Bornhuetter–Ferguson's 95% intervals covered 90%, a difference of +11.7 points against the matched chain-ladder (95% CI +6.3 to +17.0). Cape Cod's difference was 0.415 (0.001 to 1.178), Holm-adjusted p 0.049, and it scored better on 74% of books (70–79%), so the pre-registered rule calls it better. Cape Cod's 95% intervals covered 69%, a difference of −9.9 points against the matched chain-ladder (95% CI −14.2 to −5.5): the score rewards a narrower interval. Without the five most influential books Cape Cod's difference is −0.020 (−0.076 to 0.039), and a second run of the random numbers changes Cape Cod's wording to not distinguishable.

Reported incurred is scored on its own outcome, not against the paid methods. A lognormal interval covered 60% of 288 books (95% CI 54–66%), and a normal interval covered 79% of 330 books (95% CI 74–84%). The reserve insurers carried sat above their own lag-10 incurred on 77% of books (73–82%).

This replicates, on the 1998–2007 edition of the database and in SQL, the kind of retrospective test Meyers (2015, CAS Monograph No. 1) ran on the earlier 1988–1997 edition, where standard models' predictive distributions also failed to match the outcomes.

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
- **Data quality as data.** Each rule is a named boolean column, and the funnel shows how many books each rule removes: 772 → 665 complete 10 × 10 squares → 462 with positive premium → 334 with positive paid in every known cell → 332 with a positive reserve to score. Premium is needed only as the denominator for error as a share of premium, so the 22 books that fail that rule alone are still estimated, for a sensitivity check.
- **Chain-ladder.** Volume-weighted development factors, cumulative factors as `exp(sum(ln f))` window products, and the latest diagonal via `arg_max`.
- **Mack (1993) standard errors.** Process and parameter variance per accident year, Mack's rule for extrapolating the last sigma, and the covariance between accident years that share estimated factors.
- **Calibration.** A method-of-moments lognormal per book and the probability integral transform, using normal and lognormal CDFs written as SQL macros (DuckDB has none built in). The export adds a company-cluster bootstrap (fixed seed) for the confidence intervals.

## Why you can trust the numbers

| Check | What it proves |
|---|---|
| `assert_reproduces_mack_1993` (dbt) and `test_reference_mack_1993.py` | The Taylor–Ashe triangle from Mack's paper flows through the **production** models and reproduces the published total ultimate 53,038,946 and standard error 2,447,095, and every accident year matches the `chainladder` package |
| `test_cas_triangles_match_chainladder.py` | 40 real books across the lines match `chainladder` fitted independently from the raw CSV (ultimates to 1e-9, standard errors to 1e-6 relative) |
| `assert_no_lookahead` | No cell after the valuation year reaches the estimation models |
| `tests/test_lookahead.py` | Changing every value after 2007 (scaled, negated, nulled, deleted) changes no estimation model |
| `test_odp_bootstrap.py` | The SQL bootstrap equals an independent Python implementation draw for draw (Taylor–Ashe and 25 CAS books). Its uniforms are uniform and uncorrelated, its gamma sampler matches SciPy, and on Taylor–Ashe its prediction error is within 8% of the analytic ODP value, 2,945,646 |
| `test_method_comparison.py` | The pre-registered wording rule and the paired company-cluster bootstrap |
| `test_m3b_scoring.py` | Bornhuetter–Ferguson, Cape Cod, reported incurred and the carried reserve stay on the books and the eligibility the notes fixed |
| `development_factors_are_volume_weighted` (dbt unit test) | Factors are weighted by volume, not a simple average of link ratios |
| `quality_rules_reject_bad_books_without_looking_ahead` (dbt unit test) | Duplicated or missing cells fail the rules, and the paid-decrease flag never counts a cell after the valuation year |
| `test_udfs.py` | The SQL normal CDF is within 2e-7 of `math.erf`; the lognormal CDF matches SciPy |
| 50+ dbt schema tests | Grain uniqueness, relationships, accepted values and ranges on every layer |
| `test_results.py` | The committed `results/` and the numbers quoted in this README match the pipeline |
| `data/manifest.csv` | The raw file is SHA-256 pinned; any change stops the build |

`make all` runs every one of these checks, and it must pass from a clean clone before anything is merged into `main`.

## Data

[CAS Loss Reserve Database](https://www.casact.org/publications-research/research/research-resources/loss-reserving-data-pulled-naic-schedule-p), 2025 edition: NAIC Schedule P filings for US insurer groups, accident years 1998–2007, each developed ten years to 2016, across six lines of business. Fetched from the copy distributed with the [`chainladder`](https://github.com/casact/chainladder-python) package (v0.10.1) and checked against a pinned hash.

## Limits

- **Aggregated data.** Schedule P reports company × line × year totals, not individual claims.
- **Filtered set.** Results describe the 332 books that pass the quality rules, which are larger than the excluded ones; the excluded books are listed in `int_quality__triangle_rules`.
- **One valuation year.** Every book is evaluated at 2007, so a shock shared across insurers in 2008–2016 affects many books at once. The confidence intervals resample insurer groups, but a shock shared by a whole line or by every book is not in them, so the real uncertainty is wider.
- **Target.** The outcome is paid by the tenth year of development, not the true ultimate; the estimate targets the same thing.
- **Selected on survival.** The CAS kept only insurers whose data were complete through 2016 and agreed with later filings. Insurers that failed or restated their reserves are missing, which probably flatters every method's coverage.
- **The shortfall is not one method.** Mack, the bootstrap, Bornhuetter–Ferguson and Cape Cod are all scored above, and none of the 95% intervals reaches 95%. Bornhuetter–Ferguson's a priori uses other companies' diagonals, which were not public on 31 December 2007, and its interval is conditional on that a priori.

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
