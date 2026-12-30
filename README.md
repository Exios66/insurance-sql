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

**Is it chain-ladder? Partly.** Under the same pre-registration, Bornhuetter–Ferguson and Cape Cod, which anchor the reserve to premium, ran on the same bootstrap draws and were scored against the chain-ladder bootstrap. Bornhuetter–Ferguson, with an a priori loss ratio from other insurers' books in the line, came closest to the promise: its 95% intervals caught 90% of outcomes and its 50% intervals 54%. Its average interval score was better (paired difference per unit of premium 0.643, 95% CI 0.047 to 1.517, Holm-adjusted p = 0.029), but it scored better on only 32% of books (27–38%), so by the pre-registered rule the result is mixed: the average and the typical book disagree. Cape Cod, with each book's own loss ratio, scored better (0.419, 0.003 to 1.179, Holm-adjusted p = 0.045, better on 75% of books) while its 95% intervals caught only 70%. No method tried is both honest and sharp.

Two yardsticks are scored apart, against what each predicts. Chain-ladder on reported incurred losses (paid plus case reserves) also fell short: its 95% intervals caught 60% of outcomes on 288 books, and 79% of 330 with a normal interval. The reserves the insurers actually carried ran over the tenth-year paid outcome on 83% of books; they also cover payments after the tenth year, so this is a benchmark, not a contest.

This replicates, on the 1998–2007 edition of the database and in SQL, the kind of retrospective test Meyers (2015, CAS Monograph No. 1) ran on the earlier 1988–1997 edition, where standard models' predictive distributions also failed to match the outcomes.

## A second case: pricing French motor insurance

A separate case on separate data, kept apart from the reserving finding: 678,013 French motor third-party liability policies (freMTPL2, from the CASdatasets collection via OpenML), priced in SQL. No pricing model reads the reserving data, and a test checks that.

**[Read the pricing report →](https://exios66.github.io/insurance-sql/pricing.html)**

- **Ranking.** Fitted on four policies in five and scored on the fifth, which no model sees, the seven-factor plan ranks risk with a Gini index of 0.277, against 0.163 for bonus-malus alone and exactly 0 for a flat rate.
- **Relativities without a GLM library.** Bailey's minimum-bias iteration runs as a recursive CTE, and its relativities equal a statsmodels Poisson GLM's to within a relative 1e-9 (the milestone asked for 0.5%): the balance equations are the GLM's score equations. One factor at a time overstates: drivers aged 18–20 claim ×2.30 the base rate on their own but ×1.12 with the other factors fitted, as 93% of them are rated 81 or above on bonus-malus.
- **Credibility.** Bühlmann–Straub weights from variance components in SQL give the smallest region a weight of 0.23 on its own experience (k = 1,556 car-years). On the hold-out, the credibility estimate had a Poisson deviance of 40.0, against 44.2 for each region's own frequency and 181.1 for one frequency for all.
- **Frequency and severity by factor** in one `GROUPING SETS` query. Severity is dominated by a few claims: the 41 claims of 100,000 euros or more are 25% of the total amount.
- **Known data errors counted, not hidden.** 1,224 exposures over one year and 9 claim counts over four are capped, and 9,116 policies with claims have no claim amount.

## SQL patterns on a synthetic claims ledger

Some SQL patterns need claim-level transactions, which Schedule P does not have. They are shown on a **synthetic** ledger, generated in SQL and kept apart from both findings above: only the 26,444 French motor claim amounts are real (to the cent); every date, payment split, reserve, adjuster and status change is drawn from a seeded hash, so the ledger is the same on every machine. Nothing on that page is a finding about real claims.

**[Read the SQL patterns page →](https://exios66.github.io/insurance-sql/ledger.html)**

- **The ledger.** 160,904 transactions and 62,233 status versions; payments add back to each claim's real amount to the cent, and every reserve ends at zero.
- **Exposure by calendar year** (chapter 2): a `generate_series` year spine range-joined to policy terms, splitting each term pro rata to its days.
- **As-of joins on a type-2 history** (chapter 10): DuckDB's `ASOF JOIN` reads each claim's status version and balances at every quarter end, and a claim that sat closed on 30 June reads as closed, though it reopened later.
- **Gaps and islands** (chapter 11): the `row_number()` difference turns status versions into open and closed episodes.
- **Screening queries** (chapter 12): Benford's first-digit test with its chi-square and p-value in SQL, and robust z-scores per adjuster. Shown as patterns only. On the real amounts, 58.7% begin with a 1 against Benford's 30.1%, mostly because four amounts, each beginning with 1, are shared by 10,750 claims between them; on synthetic adjusters, a flag could only measure the generator.
- **Each pattern has a dbt unit test on a hand-made fixture**, broken on purpose to see it fail, and is recomputed over the whole ledger in pandas, numpy and scipy.

## Run the queries yourself

**[Open the SQL console →](https://exios66.github.io/insurance-sql/console.html)**

The casebook ([`casebook/`](casebook)) holds the standalone queries behind chapters 1 to 12 of the three cases, 13 in all (chapter 12 has two): chain-ladder with Mack's standard errors, the backtest, Bornhuetter–Ferguson and Cape Cod, the minimum-bias recursive CTE, the as-of joins and the rest. Each reads only the tables published as Parquet in [`docs/data/`](docs/data), so the console can run it in the browser on DuckDB-WASM: pick a query, edit it, run it. Nothing is sent to a server.

- **Same answers as the warehouse.** `test_casebook.py` runs every query on the published files, in a fresh DuckDB as the browser does, and compares it row for row, to a relative 1e-9, with the dbt mart it condenses. The same tests compare each file with the warehouse table it came from.
- **Checked in a browser.** `make console-check` opens the page in headless Chromium, runs every query through its Run button on DuckDB-WASM 1.32.0 (DuckDB 1.4.3), and compares each result with DuckDB's outside the browser. It needs Node and Playwright (`npm install --no-save playwright`, then `npx playwright install chromium`), so it is not part of `make all`.

## The same models on Postgres

`make postgres` runs the staging, quality and reserving models, 36 of them with the bootstrap, on Postgres 16 and compares every table they make with the DuckDB warehouse: the same rows, text and integers equal, doubles to a relative 1e-9. The bootstrap's net reserves, a difference of two gross sums that the engines add in different orders, are held to 1e-10 of those gross sums instead; the largest difference seen was 4.1e-12. The SQL is one text for both engines. Postgres gets the DuckDB functions it lacks (`median`, `quantile_cont`, `product`, `arg_min`, `arg_max`, `range` and the bootstrap's hash-based random numbers) from `macros/udfs.sql`, and [DESIGN.md](DESIGN.md#4-architecture) lists what else had to change. It needs a server, so it is not part of `make all`. Run `make all` first, then, for example with the official image:

```bash
docker run -d -p 127.0.0.1:5432:5432 -e POSTGRES_USER=loss_ledger -e POSTGRES_PASSWORD=loss_ledger postgres:16
make postgres
```

The port is bound to this machine only, as the password is in this README. `LOSS_LEDGER_PG_HOST`, `_PORT`, `_USER`, `_PASSWORD` and `_DBNAME` point it at another server; give it a database of its own, as it drops and rebuilds the schemas `cas` and `loss_ledger` (it refuses to drop either if it did not create it). Run one build at a time per database. On a 4-core machine with Postgres 16.15 the build and comparison took 33 minutes, 32 of them in the three bootstrap models that write 17 million rows.

## Why is this query slow?

**[Read chapter 13 →](https://exios66.github.io/insurance-sql/performance.html)**

Chapter 13 takes four queries from this warehouse that were slow, or could have been, and times each before and after one fix, on the engine where it mattered, with what the query plan showed and a check that both versions give the same answer. Two of the fixes are ones the Postgres run needed: staging as analysed tables, without which a nested loop recomputed one median for every accident year, and a `materialized` CTE, without which Postgres computed the bootstrap's hash again in every expression that used it. The other two are an aggregate-then-join rewrite, on both engines, and a Parquet file written in the order it is read, so that DuckDB's row-group statistics skip all but one group. `make performance` reruns the study into [`results/performance.json`](results/performance.json), with the machine and versions; it needs the Postgres server and build above, and as its timings depend on the machine it is not part of `make all`.

## Quick start

```bash
uv sync      # Python 3.13, dbt-duckdb, test dependencies
make all     # lint the SQL, fetch + hash-check the data, build and test the warehouse, run the golden tests
```

`make report` rebuilds the published pages, `docs/index.html` (reserving), `docs/pricing.html` (pricing), `docs/ledger.html` (SQL patterns, synthetic), `docs/console.html` (the SQL console) and `docs/performance.html` (query performance), with the index their search reads (`docs/search-index.js`), from the exported results. `make interface-check` uses the pages' controls in Chromium, Firefox and WebKit. `make lint` runs sqlfluff over the dbt models, their tests and the casebook, with the rules in [`.sqlfluff`](.sqlfluff), which also names each rule left off and why. `make results` exports the results and the console's tables. The warehouse is written to `build/loss_ledger.duckdb`; the headline numbers are exported to [`results/results.json`](results/results.json), per-book estimates to [`results/backtest_by_triangle.csv`](results/backtest_by_triangle.csv), and every method's per-book intervals to [`results/methods_by_triangle.csv`](results/methods_by_triangle.csv).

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
  dev --> boot[int_bootstrap__*<br/>ODP pseudo-triangles and draws]
  ay --> apr[fct_reserve_apriori<br/>a priori, Cape Cod loss ratios]
  boot --> md[fct_method_reserve_draws<br/>Bornhuetter–Ferguson, Cape Cod]
  apr --> md
  boot --> mb[fct_method_backtest<br/>every method's interval vs. actuals]
  md --> mb
```

All of the actuarial work happens in SQL ([`dbt/models`](dbt/models)), on DuckDB through dbt:

- **Valuation cut.** Staging marks every cell after calendar year 2007 as unknown. The estimation input contains only known cells, and a test fails the build if a single future cell leaks in.
- **Data quality as data.** Each rule is a named boolean column, and the funnel shows how many books each rule removes: 772 → 665 complete 10 × 10 squares → 462 with positive premium → 334 with positive paid in every known cell → 332 with a positive reserve to score. Premium is needed only as the denominator for error as a share of premium, so the 22 books that fail that rule alone are still estimated, for a sensitivity check.
- **Chain-ladder.** Volume-weighted development factors, cumulative factors as `exp(sum(ln f))` window products, and the latest diagonal via `arg_max`.
- **Mack (1993) standard errors.** Process and parameter variance per accident year, Mack's rule for extrapolating the last sigma, and the covariance between accident years that share estimated factors.
- **Bornhuetter–Ferguson and Cape Cod.** The a priori is a leave-the-company-out median over the line's other books, a self-join in SQL; both methods run on the bootstrap's pseudo-triangles, with process variance from the same exact gamma sampler.
- **One implementation, two measures.** Chain-ladder and Mack live in dbt macros (`dbt/macros/chain_ladder.sql`) that the paid and the reported-incurred models both call.
- **Calibration.** A method-of-moments lognormal per book and the probability integral transform, using normal and lognormal CDFs written as SQL macros (DuckDB has none built in). The export adds a company-cluster bootstrap (fixed seed) for the confidence intervals.

## Why you can trust the numbers

| Check | What it proves |
|---|---|
| `assert_reproduces_mack_1993` (dbt) and `test_reference_mack_1993.py` | The Taylor–Ashe triangle from Mack's paper flows through the **production** models and reproduces the published total ultimate 53,038,946 and standard error 2,447,095, and every accident year matches the `chainladder` package |
| `test_cas_triangles_match_chainladder.py` | 40 real books across the lines match `chainladder` fitted independently from the raw CSV (ultimates to 1e-9, standard errors to 1e-6 relative) |
| `assert_no_lookahead` | No cell after the valuation year reaches the estimation models |
| `tests/test_lookahead.py` | Changing every value after 2007 (scaled, negated, nulled, deleted) changes no estimation model, including every a-priori input of Bornhuetter–Ferguson and Cape Cod |
| `test_odp_bootstrap.py` | The SQL bootstrap equals an independent Python implementation draw for draw (Taylor–Ashe and 25 CAS books). Its uniforms are uniform and uncorrelated, its gamma sampler matches SciPy, and on Taylor–Ashe its prediction error is within 8% of the analytic ODP value, 2,945,646 |
| `test_methods.py` | chainladder's own Bornhuetter–Ferguson and Cape Cod give the SQL's point reserves; the a priori is recomputed with pandas from the raw CSV; a Python reference matches every Bornhuetter–Ferguson and Cape Cod draw; reported-incurred chain-ladder and Mack match chainladder |
| `test_method_comparison.py` | The pre-registered wording rules, the Holm adjustment, the bootstrap p-value and the paired company-cluster bootstrap |
| `development_factors_are_volume_weighted` (dbt unit test) | Factors are weighted by volume, not a simple average of link ratios |
| `quality_rules_reject_bad_books_without_looking_ahead` (dbt unit test) | Duplicated or missing cells fail the rules, and the paid-decrease flag never counts a cell after the valuation year |
| `test_udfs.py` | The SQL normal CDF is within 2e-7 of `math.erf`; the lognormal CDF matches SciPy |
| `test_pricing.py` | Pricing, from the raw files with no SQL in the path: a statsmodels Poisson GLM gives every minimum-bias relativity to 1e-8; the hold-out Gini, the credibility weights, the split and the data counts are recomputed in Python; and dbt's lineage shows no pricing model reads the reserving data, nor the reverse |
| `gini_matches_a_hand_computed_fixture` (dbt unit test) | Ten hand-made policies, two of them tied, give the Gini worked out on paper (5/11) |
| Six ledger unit tests (dbt), `scd2_contiguous` | Hand-made fixtures for exposure across a year end and a leap year, a five-version status history, as-of reads before and after a reopening, a reassignment inside an open episode, Benford counts with a recurring amount, and a half-cent median; the type-2 history has no overlaps or gaps |
| `test_ledger.py` | The synthetic ledger, from outside SQL: its amounts are the raw file's to the cent; a Python copy of the hash reproduces its draws; numpy, `pandas.merge_asof`, a plain loop and scipy recompute the exposure, the as-of join, the islands, the chi-square and the robust z-scores over the whole ledger; and dbt's lineage shows it reads only the French motor files |
| 50+ dbt schema tests | Grain uniqueness, relationships, accepted values and ranges on every layer |
| `test_casebook.py` | Every casebook query reproduces its mart from the published Parquet files alone, and every published file matches the warehouse |
| `test_postgres.py` (`make postgres`) | The staging, quality and reserving models, bootstrap included, give the same tables on Postgres 16 as on DuckDB, and the functions Postgres is given agree with DuckDB's at edge inputs |
| `test_performance.py` | Chapter 13's committed timings hold every case the page tells, each pair of queries gave the same answer, and the fixes it times are on by default |
| `check_interface.cjs` (`make interface-check`) | In three browser engines: search, theme, quick menu, enlarged charts, copy buttons and text morphs work by pointer and keyboard, and hold still under reduced motion; the page tabs keep to one row; every chart, wide table and wide code block can be read by keyboard, on a desktop and a phone; and every enlarged chart shows the same data as the one on the page |
| `make lint` (sqlfluff) | Every model, dbt test and casebook query follows one style: lower-case keywords, explicit join types and sort directions, qualified columns, no implicit joins |
| `test_results.py` | The committed `results/` and the numbers quoted in this README match the pipeline |
| `data/manifest.csv` | Every raw file is SHA-256 pinned; any change stops the build |

`make all` runs every one of these checks but two: the Postgres comparisons in `test_postgres.py`, which need a server (`make postgres`), though it does run that file's check of the comparison's tolerance; and the browser check in `check_interface.cjs`, which needs Node and Playwright (`make interface-check`). `make all` must pass from a clean clone before anything is merged into `main`.

## Data

[CAS Loss Reserve Database](https://www.casact.org/publications-research/research/research-resources/loss-reserving-data-pulled-naic-schedule-p), 2025 edition: NAIC Schedule P filings for US insurer groups, accident years 1998–2007, each developed ten years to 2016, across six lines of business. Fetched from the copy distributed with the [`chainladder`](https://github.com/casact/chainladder-python) package (v0.10.1) and checked against a pinned hash.

The pricing case, and the claim amounts and exposures of the synthetic ledger, use freMTPL2freq and freMTPL2sev (OpenML datasets 41214 and 41215, from C. Dutang and A. Charpentier's CASdatasets collection): French motor third-party liability policies with exposure, rating factors and claim counts, and their claim amounts. Both files are pinned by hash in `data/manifest.csv`.

## Limits

- **Aggregated data.** Schedule P reports company × line × year totals, not individual claims.
- **Filtered set.** Results describe the 332 books that pass the quality rules, which are larger than the excluded ones; the excluded books are listed in `int_quality__triangle_rules`.
- **One valuation year.** Every book is evaluated at 2007, so a shock shared across insurers in 2008–2016 affects many books at once. The confidence intervals resample insurer groups, but a shock shared by a whole line or by every book is not in them, so the real uncertainty is wider.
- **Target.** The outcome is paid by the tenth year of development, not the true ultimate; the estimate targets the same thing.
- **Selected on survival.** The CAS kept only insurers whose data were complete through 2016 and agreed with later filings. Insurers that failed or restated their reserves are missing, which probably flatters every method's coverage.
- **A synthetic ledger.** The SQL patterns page runs on simulated dates, payments, reserves, adjusters and statuses; it shows that the queries work, not how claims behave.
- **Methods anchored to peers.** For recent accident years, Bornhuetter–Ferguson's a priori is close to the industry's own chain-ladder, so a shock shared across insurers moves both together. The comparison asks about methods anchored to peers, not about independent information.

## Repository layout

```
├── dbt/                 models (staging → intermediate → marts), seeds, macros, tests
├── tests/               golden tests against chainladder, SciPy and Mack (1993)
├── casebook/            one standalone query per chapter, run by the SQL console
├── scripts/             data fetch with hash check; results and console-data export; browser checks; Postgres build; performance study
├── data/manifest.csv    raw data source and SHA-256 pin (data/raw/ is git-ignored)
├── results/             exported headline numbers and per-book estimates; chapter 13's timings
├── report/              templates, styles, charts, controls and motion for the published report
├── .sqlfluff            the SQL lint rules (make lint), and the ones left off with their reasons
├── docs/                the built report and the console's Parquet tables (served by GitHub Pages; generated, do not edit)
├── prototype/           the original feasibility prototype, kept for provenance
└── DESIGN.md            full project design and roadmap
```
