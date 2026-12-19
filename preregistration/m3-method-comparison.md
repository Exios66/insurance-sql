# Pre-registration: M3 method comparison (chapter 9)

This file fixes the M3 analysis before any new method is scored. It lands in `main` in
its own pull request, before the pull request that scores a new method, so the
repository history is the timestamp. Any later change to it is a new commit with its
reason, and the report lists every such change.

## Already seen before this was written

A pre-registration is honest only if it says what had already been looked at. Two
adversarial reviews of the plan ran before this version, and some of what they
computed came close to a result.

### Published results

The M1/M2 result for paid chain-ladder with Mack's intervals, on 332 books:

- the 95% intervals covered 76% of outcomes;
- the 50% intervals covered 31%.

### Facts about the data

- 238 of the 332 scored books have at least one paid development factor ≤ 1, and 84
  have one below 1.
- Incurred losses at lag 10 exceed paid at lag 10 by 11.3% in aggregate, and by 63%
  in workers' compensation.
- `PostedReserves2007` varies by line within a company: 187 of 374 companies have more
  than one value.
- 107 of the 772 books are missing whole accident years.
- Net earned premium is constant within every accident year.

### Estimation-side diagnostics of this engine

These are computed without any outcome.

- Under a rule that drops a book when more than 1% of its draws are degenerate:
  - 63 of the 332 scored books would be dropped;
  - 238 have no degenerate draw at all.
- That is why this version keeps every book and replaces degenerate draws instead.
- On Taylor–Ashe, the parameter-only standard deviation of the reserve is:

  | Source | SD |
  |---|---|
  | This specification | 2.89–2.91M |
  | `chainladder` `BootstrapODPSample`, default hat adjustment | 2.78M |
  | `chainladder` without the hat adjustment, which also drops the n/(n − p) factor | 2.28M |
  | Analytic GLM parameter error | 2.77M |

### Point-estimate results on outcomes, for methods not scored here

- **Bornhuetter–Ferguson with a single pooled Cape Cod loss ratio per line.**
  - It over-reserved in 74% of scored books, with a median error of +24% of the
    reserve.
  - That a priori was dropped.
- **Bornhuetter–Ferguson with the a priori adopted below.**
  - It uses the median per line and accident year, leaving the company out.
  - It over-reserved in 46% of books, with a median error of −4.7% of the chain-ladder
    reserve. Chain-ladder's median error is +1.1%.

### Approximate primary contrast, from the second review

- The reviewer ran a numpy version of the bootstrap specified here. It used a
  different random-number generator, and D was divided by the chain-ladder reserve,
  not by premium.
- **On all 332 books.**
  - D was +2.22, with a cluster CI of −0.94 to 8.1.
  - One book contributed +2.76. Without the five largest contributions, D was −0.15.
- **On the 266 books it treated as valid.**
  - D was +0.12, with a CI of −0.17 to 0.39.
  - The median per-book difference was −0.021, with a CI of −0.038 to −0.005.
  - The bootstrap scored better on 41% of books.
- These numbers showed the statistic was dominated by a few books. The changes below
  respond to that:
  - D is divided by premium instead.
  - A consistency gate is added.
  - D is always also given without its five most influential books.
- None of these changes was chosen because of the direction of a result.
  - The premium-normalised D has not been computed.
  - Neither has any interval score on the CAS books with this engine.

## Question

M1 and M2 found that Mack's 95% intervals covered 76% of outcomes. M3 asks three
things:

1. Does that undercoverage belong to Mack's formula?
2. Does it belong to chain-ladder?
3. Or does it hold for standard reserving methods anchored to peers?

Each method is tested on the same books, at the same valuation date (31 December
2007), against the outcome that method predicts.

## Primary contrast (M3a): Mack against the ODP bootstrap

The primary contrast is the only result the wording of the finding depends on.

- **Books.** All 332 books of the scored set, fixed in advance. No book is dropped
  for how the bootstrap behaves on it.
- **What is compared.** Two predictive distributions, both built on paid chain-ladder.
  - Mack's interval is centred on the chain-ladder reserve R̂.
  - The bootstrap's mean drifts from R̂, because it projects from the pseudo-data
    diagonal (median +1.3% on CAS books).
  - So the contrast is between the two procedures, not between two intervals around
    one point. A mean-shifted bootstrap is reported as a sensitivity.
- **Outcome.** y = paid at lag 10 − paid to date. This is unchanged from M1/M2.
- **Mack interval.** The existing lognormal 2.5% and 97.5% points.
- **ODP interval.** The empirical 2.5% and 97.5% points of replicate 1's 1,000 kept
  draws. They are linear-interpolation percentiles (DuckDB `quantile_cont`).
- **Score.** The interval score at α = 0.05 (Gneiting & Raftery 2007, section 6.2):
  `IS = (U − L) + (2/α)(L − y)·[y < L] + (2/α)(y − U)·[y > U]`.
  - Each book's score is divided by its total net earned premium over the ten
    accident years.
  - That premium is known in 2007 and does not depend on any method.
  - Dividing by such a constant keeps the score proper for each book.
- **Statistic.** `d_b = (IS_Mack − IS_ODP) / premium_b` for each book, and
  `D = mean over books of d_b`. A positive D means the bootstrap scores better.
- **Uncertainty.**
  - A company-cluster bootstrap, as in M2: 4,000 draws, seed 20071231, 181 insurer
    groups resampled with replacement.
  - The 95% intervals are percentile intervals.
  - It gives one interval for D, and one for S, the share of books with d_b > 0.
- **Wording rule.** The finding is stated one of four ways, decided by the two
  intervals:

  | Cluster CI for D | Cluster CI for S | The report says |
  |---|---|---|
  | Entirely above 0 | Does not lie entirely below 50% | "The bootstrap interval scores better than Mack's" |
  | Entirely below 0 | Does not lie entirely above 50% | "The bootstrap interval scores worse than Mack's" |
  | Excludes 0 | Lies entirely on the other side of 50% | "Mixed: the average and the typical book disagree" |
  | Contains 0 | Any | "Not distinguishable" |

  Coverage is reported beside the finding, but it does not decide the wording. A
  wider interval always covers more, and the interval score charges for width.
- **Influence.** D is always also given without the five books with the largest
  |d_b|, with the same cluster interval.
- **Monte Carlo error.**
  - Replicate 2 is an independent random stream of another 1,000 kept draws. It
    repeats D, and the report gives |D₁ − D₂|.
  - If replicate 2 would change the wording, the report says so.

### Secondary results (reported, not decisive)

For the ODP interval, the report gives:

- coverage of the 95% and 50% intervals;
- the shares of outcomes above and below the 95% interval;
- PIT deciles;
- the paired coverage difference against Mack, with its cluster CI.

It also gives:

- the median d_b, with its cluster CI;
- D with each score divided by R̂ instead of premium, as the reviews first computed
  it;
- the interval score at 50%.

Three sensitivities are reported:

- **Mean-shifted bootstrap.** Each book's draws are shifted so their mean is R̂.
- **Books with no degenerate draw.** The contrast on those books only.
- **Books whose reserve ran out.** How many such books (actual ≤ 0) the bootstrap
  covers. Its lower bound can be negative; a lognormal's cannot.

## The ODP bootstrap, specified

The specification follows England & Verrall (2002) and Shapland (2016, CAS Monograph
3).

### How it differs from `chainladder`

It does not copy `chainladder`'s `BootstrapODPSample` (0.10.1), and differs from it in
four ways:

| | This specification | `chainladder` |
|---|---|---|
| Residual adjustment | The degrees-of-freedom factor √(n / (n − p)) | Shapland's hat-matrix factor per cell, by default |
| Cells with no expected payment | Excluded from n | Included in n |
| Degenerate draws | Replaced | No check |
| Process variance | Always included | Only through `transform()` |

### Fit

The bootstrap runs on every estimable book, not only the scored ones, so nothing
about it depends on whether an outcome exists.

1. **Increments.** Paid increments are y_ij = C_ij − C_i,j−1, on known cells only.
2. **Fitted values.** The fitted cumulatives are back-filled from each accident
   year's latest known value with the volume-weighted factors. The fitted increments
   m_ij are their differences.
3. **Zero fitted values.**
   - A fitted increment counts as zero if |m_ij| ≤ 1e-9 × the book's largest |m|.
   - A factor of exactly 1 makes a whole column zero.
   - Such a cell has no residual, and its pseudo-value is 0.
4. **Residuals.** Unscaled Pearson residuals are r_ij = (y_ij − m_ij) / √|m_ij|.
   - n is the number of cells with a residual.
   - p = (accident years) + (development columns with any non-zero m) − 1.
5. **Scale.** φ = Σ r² / (n − p).
6. **Adjusted residuals.** The residuals are adjusted to r·√(n / (n − p)). Exact
   zeros are dropped (|r| < 1e-9 · max |r|), because the corner cells are zero by
   construction. The remaining residuals are re-centred to mean 0, and they form the
   book's residual pool.

### Each candidate draw

1. **Pseudo-data.** Each cell with a residual draws one uniformly from the pool, with
   replacement, and gets the pseudo-increment y* = m + r*·√|m|.
2. **Refit.** The volume-weighted factors are refitted on the cumulated pseudo-data.
3. **Degenerate draws.** A draw is degenerate if a refitted factor's denominator is
   ≤ 0.
   - It is replaced by the next candidate. There are up to 2 × 1,000 candidates per
     replicate.
   - So each book's distribution is conditional on pseudo-data whose factors exist.
   - Each book's degenerate share is reported.
   - If a book runs out of candidates, a test fails, and the report would say so.
4. **Project.** Each accident year is projected from its pseudo-data diagonal to
   lag 10, which gives the expected future increments m*.
5. **Process variance.** Increments with the same φ add exactly as gammas, so each
   draw takes one aggregated pair, not one gamma per cell:
   `reserve = G₊ − G₋`, where `G₊ ~ Gamma(shape = Σ m*⁺ / φ, scale = φ)` and
   `G₋ ~ Gamma(shape = Σ |m*⁻| / φ, scale = φ)`.
   - This matches a per-cell gamma with the sign restored, in distribution.
   - A shape of 0 gives 0.
6. **Gamma sampler.** The gamma draws are exact.
   - Shape ≥ 1 uses Marsaglia & Tsang (2000), with up to 8 candidates per draw; the
     first candidate accepted is used. The chance that none of the 8 is accepted is
     about 3e-11.
   - Shape < 1 uses Gamma(a) = Gamma(a + 1)·U^(1/a). For tiny a it underflows to 0,
     which is correct in distribution.
   - Normal deviates come from Box–Muller.
   - A dbt test fails if any draw has no accepted candidate.

### Randomness

- Every uniform is derived from MD5 of a delimited key:
  `seed|stream|triangle_id|replicate|draw|index`.
  - The fields always appear in exactly that order, seed first. The seed is 20071231.
  - The streams are `resid`, `gamma_pos` and `gamma_neg`.
  - MD5 mixes every field, so the order does not correlate the streams, unlike DuckDB's
    `hash()` of several arguments.
- The index depends on the stream:
  - for a residual, it is `accident_year.dev_lag`, and the draw uses field 0;
  - for a gamma candidate, it is the candidate number 1–8; fields 0 and 1 feed
    Box–Muller, and field 2 is the acceptance uniform;
  - index 0 field 0 is the U of the boost for shape < 1.
- The 128-bit digest is read as a little-endian integer (DuckDB `md5_number`). It is
  split into three 42-bit fields (bits 86–127, 44–85 and 2–43). Each field k maps to
  (k + 0.5) / 2⁴²; the field is masked and cast to a double first.
- Tests check that:
  - Python reproduces the uniforms exactly;
  - the uniforms are uniform;
  - the streams and fields are uncorrelated.

### Verification

| Check | Pass condition |
|---|---|
| Exact match | A Python reference implementation (`tests/odp_reference.py`), written from this specification, reads the same uniforms. On Taylor–Ashe and on 25 CAS books, it must reproduce the SQL's kept draws, and which candidates were kept. Each reserve must agree within 1e-9 × (Σ m*⁺ + Σ m*⁻), the size of what is subtracted. |
| Taylor–Ashe, 10,000 reference draws | The mean reserve is within 2% of 18,680,856. The prediction error is within 8% of the analytic ODP prediction error, 2,945,646 (England & Verrall 1999; recomputed in the test). The parameter-only SD is within 8% of the analytic parameter error, 2.77M. |
| Uniforms | Kolmogorov–Smirnov p > 0.001 on 10⁶ uniforms. The correlation between streams and between fields is below 0.005 in absolute value. |
| Gamma sampler | Kolmogorov–Smirnov p > 0.001 against scipy, at shapes from 0.01 to 250. |

## Look-ahead test (M3a)

The test is metamorphic: it changes the future and checks that nothing estimated
changes with it. It rebuilds the warehouse from altered copies of the raw CSV, in
which every value of every cell after 2007 is changed one of four ways:

| Variant | Change | What it catches |
|---|---|---|
| Scaled | Multiplied by a million | A read through MAX or SUM |
| Negated | Made negative | A read through MIN or a sign rule |
| Nulled | Removed | A read through a NULL count |
| Deleted | The whole row removed | A read through a row count |

The test passes only if all of the following hold:

- Every estimation model matches the original build. Integers, strings and booleans
  must match exactly, and floats to a relative difference of 1e-9.
  - The list of estimation models is read from the dbt manifest. It is every model
    outside staging that is not tagged `scoring`.
  - The tagged list is asserted, so a new model is an estimation model unless it is
    deliberately tagged.
- A positive control shows the comparison catches a leak: the scoring models must
  change.
- The scored set is exempt, because it depends on whether an outcome exists, which
  is future data. The exemption is stated in the test.
  - The quality rules that decide estimability and `passes_quality` read only known
    cells.
    - On `main` when this was written, they still counted all 100 cells and read
      premium on rows after 2007.
    - M3a rewrites them to read known cells before the test is added.
    - The two versions give the same 356 estimable and 334 quality books.
  - Under the delete variant, estimability is unchanged, while the scored set
    becomes empty.
- Before the test was merged, it was shown to fail on two leaks injected on purpose:
  - the old quality rules, which counted all 100 cells;
  - a lag-10 cell let into the estimation input.

## Exploratory contrasts (M3b, Holm-adjusted)

These are paid methods, scored by the same D statistic against the bootstrap
interval for paid chain-ladder, on the same 332 books. Both are labelled exploratory.

- **E1.** Bornhuetter–Ferguson with the ODP pattern and a-priori uncertainty, against
  CL-ODP.
- **E2.** Cape Cod with the ODP pattern, against CL-ODP.

The p-values are two-sided, from the cluster bootstrap:
`2·min((1 + #{D* ≤ 0}) / (B + 1), (1 + #{D* ≥ 0}) / (B + 1))`.
They are Holm-adjusted across E1 and E2 at a family-wise 5%.

The Holm result governs the wording:

- A contrast is described as "better" or "worse" only if:
  - its Holm-adjusted p-value is below 0.05; and
  - the same gate on S as for the primary contrast allows that direction.
- Otherwise it is "not distinguishable", or "mixed" if the gate fails.
- The influence report applies as for the primary contrast.

### Bornhuetter–Ferguson

- **Exposure.** Net earned premium by accident year, read from known cells.
- **A priori.**
  - It is the industry loss ratio for that line and accident year, leaving the
    company out.
  - It is the median, over other companies' books in the line that pass every
    quality rule (`passes_quality`, never the scored set), of their chain-ladder
    ultimate divided by premium for that accident year.
  - It uses no data after 2007, so the look-ahead test covers it.
- **A-priori uncertainty.**
  - Each draw multiplies the a priori by exp(σ·z). One z per book and draw is shared
    across accident years, and the multiplier keeps the median.
  - σ is one value per line, pooled over accident years: 1.4826 × the median
    absolute deviation of the log loss ratios behind the medians.
  - A line with fewer than 10 other books uses the σ pooled over all lines.
- **Projection.** In each draw, the reserve is Σᵢ Pᵢ·ELR*ᵢ·(1 − 1/CDF*ᵢ), using that
  draw's pseudo-data CDFs. Process variance is added as for CL-ODP.
- **Sensitivity (reported).** A single line loss ratio, leaving the company out, for
  all accident years.
- **Limit (stated).** For recent accident years this a priori is close to the
  industry's own chain-ladder. A shock shared across the industry moves BF and CL
  together, so the comparison asks about methods anchored to peers, not about
  independent information.

### Cape Cod

- **Loss ratio.** Each book's own loss ratio, with Gluck's decay of 0.75:
  ELRᵢ = Σⱼ 0.75^|i−j|·Cⱼ / Σⱼ 0.75^|i−j|·Pⱼ/CDFⱼ.
- **In each draw.** The loss ratio is re-estimated from that draw's pseudo-data and
  CDFs.
- **Sensitivity (reported).** A decay of 1, which is the unweighted Cape Cod.

### Separate scoreboards (not compared with paid methods)

These two predict different quantities from the paid methods, so they are not scored
against them.

- **Reported-incurred chain-ladder with Mack intervals.**
  - Reported incurred is IncurredLosses − BulkLoss (Schedule P Part 2 less Part 4).
  - It is scored against reported incurred at lag 10 minus reported incurred to date.
  - Books need positive reported incurred in every known cell, so the set is at most
    330.
  - 79 books have negative BulkLoss, and the report states that.
- **The carried reserve as a point-only benchmark.**
  - The carried reserve is IncurredLosses − CumPaidLoss on the 2007 diagonal, per
    book.
  - Its error against y is reported beside chain-ladder's.
  - It targets the ultimate, not lag 10, and the report says so.
- `PostedReserves2007` is not used.

## Limits fixed now

- **Selection on later filings.** The CAS kept an insurer only if its data were
  complete through accident year + 9 and agreed with later filings (Meyers & Shi 2011,
  Step III). So the data are selected on survival through 2016.
  - Insurers that failed or restated are missing, so extreme reserve deteriorations
    are probably under-represented.
  - That would flatter every method's coverage.
  - This is a hypothesis, stated as one; the data cannot test it.
- **One valuation date and no shared shocks.** These limits carry over from M2.

## Amendment 1: details fixed before M3b was scored (December 2026)

The specification above leaves some implementation details open. They are fixed here,
in a commit made before any M3b method (Bornhuetter–Ferguson, Cape Cod, reported-incurred
chain-ladder or the carried reserve) was computed on the CAS books. None of them changes
a rule above. The report lists this amendment.

### Shared draws and random numbers

- **Paired draws.** Bornhuetter–Ferguson and Cape Cod reuse CL-ODP's kept draws: for each
  book, replicate and draw, the same pseudo-triangle, refitted factors and
  pseudo-diagonals. Every contrast with CL-ODP is paired draw by draw, and both methods
  inherit CL-ODP's replacement of degenerate draws.
- **New streams.** They use the key layout and the gamma sampler above, with streams of
  their own: `bf_apriori` (the a-priori z, Box–Muller from fields 0 and 1 of index 0),
  `bf_gamma_pos`, `bf_gamma_neg`, `cc_gamma_pos` and `cc_gamma_neg`. Each sensitivity
  reuses its method's streams, so it differs from the method only in the rule it changes.
- **Replicates.** Replicate 1 is scored. Replicate 2 repeats E1 and E2 with independent
  random numbers, and the report gives |D₁ − D₂| for each, as for the primary contrast.

### Bornhuetter–Ferguson

- **Premium.** Pᵢ is the net earned premium of accident year i, read from its lag-1
  cell, which is known for every accident year.
- **Other books.** The a priori for a book and accident year is the DuckDB `median`
  (the mean of the middle two for an even count) of Ûⱼᵢ / Pⱼᵢ over the line's other books
  that pass every quality rule. Û is the paid chain-ladder ultimate.
- **σ.** For each line and accident year, each quality book's deviation is
  ln(Û/P) minus the median ln(Û/P) of that line and accident year, over all of the
  line's quality books. σ for the line is 1.4826 × the median absolute deviation, pooled
  over its accident years. The pooled σ does the same over every line. A book whose line
  has fewer than 10 other quality books uses the pooled σ.
- **Process variance.** The expected future increment of accident year i at each
  future step k → k + 1 is Uᵢ·(1/CDF*ₖ₊₁ − 1/CDF*ₖ), where Uᵢ = Pᵢ·ELR*ᵢ and CDF* runs
  to lag 10 (1 at lag 10). Positive and negative increments are aggregated into the two
  gammas exactly as for CL-ODP, with the book's CL-ODP φ.
- **Line loss ratio sensitivity.** The a priori is the median, over the line's other
  quality books, of each book's all-years ratio ΣᵢÛᵢ / ΣᵢPᵢ, the same for every
  accident year, with the same σ.

### Cape Cod

- Cⱼ is accident year j's paid to date (in a draw, its pseudo-diagonal), and CDFⱼ its
  factor to lag 10 (in a draw, the refitted one; 1 for the oldest accident year).
- The reserve is Σᵢ Pᵢ·ELRᵢ·(1 − 1/CDFᵢ). Process variance is added as for
  Bornhuetter–Ferguson, with Uᵢ = Pᵢ·ELRᵢ.

### Point estimates

Each method's point reserve on the original data (no bootstrap) is reported beside its
interval: Bornhuetter–Ferguson with no a-priori uncertainty, and Cape Cod with the
loss ratio from the original data. Point errors use the same definition as M1/M2,
(estimate − actual) / estimate.

### Holm adjustment

With the two raw p-values ordered p₍₁₎ ≤ p₍₂₎, the adjusted values are 2p₍₁₎ and
max(2p₍₁₎, p₍₂₎), each capped at 1.

### Reported-incurred chain-ladder

- **Books.** Scored books (of the 332) whose reported incurred is positive in every
  known cell, whose reported incurred is known at lag 10 for every accident year, and
  whose estimated incurred reserve and Mack standard error are positive. The last rule
  is the one the paid backtest applies, because a lognormal needs a positive mean.
- **Interval and scores.** The lognormal interval of M1/M2. Coverage, the shares above
  and below, PIT deciles and the interval score per unit of premium are reported. They
  are not compared with any paid method.
- **Sensitivity.** A normal interval on every book that passes the first two rules,
  including those with a reserve of zero or less, which the lognormal cannot score.

### Carried reserve

- Per book, Σᵢ (IncurredLosses − CumPaidLoss) over each accident year's 2007 cell.
- On the scored books it is reported beside paid chain-ladder: the median error as a
  share of each method's estimate, the share of books where the estimate ran over, and
  the median error per unit of premium. It is a point estimate and has no interval.
