# M3b implementation notes

An addendum to [`m3-method-comparison.md`](m3-method-comparison.md), written on
17 December 2026. It fixes choices the pre-registration left open for M3b, before
any M3b interval, score or error on outcomes was computed. The pre-registration still
governs. Where these notes change it, the change is listed under "Changes" with its
reason.

## Already seen since the pre-registration

- The M3a results, as published in insurance-sql#5: CL-ODP against Mack.
- Estimation-side facts, computed without outcomes while writing and reviewing these
  notes. An adversarial review of the draft computed the later ones; it computed no
  score, coverage or error for any M3b method.
  - In the kept CL-ODP draws, 496 refitted factors are ≤ 0, in 487 draws on 31 books
    (27 of them scored); the lowest is −1,204. Where a draw has one such factor its
    cumulative development factor is ≤ 0, and Bornhuetter–Ferguson and Cape Cod have
    no meaning there (see "Draws"). Some scored books have 38–42 such draws in 1,000.
  - Dropping those draws from CL-ODP replicate 1 narrows its 95% interval by 0.0042
    of premium on average over the 332 books, and by 0.46 on one book.
  - 96 kept factors lie between 0 and 0.1, and 80 kept draws on scored books have a
    cumulative factor between 0 and 0.1.
  - Books that pass every quality rule, by line: comauto 95, medmal 6, othliab 89,
    ppauto 96, prodliab 10, wkcomp 38. Each such book is a distinct company and line,
    so leaving the company out leaves out exactly the book itself.
  - The a-priori σ, as specified below, by line: comauto 0.39, medmal 0.45, othliab
    0.65, ppauto 0.21, prodliab 0.77, wkcomp 0.33; pooled 0.35. In othliab, σ is 0.59
    on accident years 1998–2002 and 0.80 on 2005–2007. Book residuals from the line
    median correlate across adjacent accident years between 0.06 (prodliab) and 0.71
    (ppauto).
  - Reported incurred is positive in every known cell on 330 of the 332 scored books.
    On 42 of those, the chain-ladder reserve on reported incurred is ≤ 0.
  - 3 scored books have a carried reserve ≤ 0. Bulk IBNR is 17.5M of the 31.9M
    carried in aggregate (thousands of dollars).
- Nothing about BF, Cape Cod, reported incurred or the carried reserve beyond the
  pre-registration's own "Already seen" list.

## The exploratory contrasts, E1 and E2

- **Books.** The same 332 scored books as the primary contrast.
- **Statistic.** For E1 (BF) and E2 (Cape Cod), each against CL-ODP on the same
  draws (see "Draws"), replicate 1:
  `d_b = (IS_CL-ODP − IS_X) / premium_b`, and `D = mean over books of d_b`.
  - A positive D means the challenger X scores better, as in the primary contrast.
  - S is the share of books with d_b > 0.
- **Intervals.** The same 4,000 company-cluster resamples as the primary contrast
  (seed 20071231, 181 groups, the same resample lists), with percentile intervals. The
  export asserts that the company list is the primary contrast's.
- **p-value.** Two-sided, from the same resamples:
  `p = min(1, 2·min((1 + #{D* ≤ 0}) / (B + 1), (1 + #{D* ≥ 0}) / (B + 1)))`, with
  B = 4,000. Holm's adjustment runs over E1 and E2 only: the smaller p becomes
  min(1, 2·p_min) and the larger max(2·p_min, p_max), capped at 1.
- **Wording.**
  - Holm-adjusted p ≥ 0.05: "not distinguishable".
  - Holm-adjusted p < 0.05: the sign of D gives "better" or "worse", unless the CI
    for S lies entirely on the other side of 50%, which gives "mixed".
- **Also reported, not decisive.**
  - The same contrast against the published CL-ODP draws, which keep the draws BF and
    Cape Cod replace, and whether its wording differs.
  - Replicate 2: both sides use replicate 2, Holm is recomputed on its p-values, and
    the report says whether the wording changes.
  - D without the five books with the largest |d_b|; coverage at 95% and 50%; the
  shares above and below the 95% interval; the mean interval score; how many books
  with an outcome ≤ 0 each method covers; and the paired coverage difference against
  CL-ODP, with its cluster CI.

## Draws

- **Books.** BF, Cape Cod and the matched CL-ODP run on the CAS books that pass every
  quality rule (334). BF and Cape Cod need a positive premium in every accident year,
  which the premium rule checks on known cells; the 332 scored books are among them.
- BF and Cape Cod reuse the CL-ODP candidate draws: the same pseudo-data and refitted
  factors, by book, replicate and candidate number.
- For a draw, `CDF*_k` is the product of the draw's factors from lag k to lag 9, and
  `G*_k = 1 / CDF*_k` is the share paid by lag k. `G*_10 = 1`.
- **Usable draws.** A candidate is usable if it is not degenerate and every refitted
  factor of the book is > 0. Every factor matters: accident year 2007's cumulative
  factor uses all nine, and Cape Cod's loss ratio uses every year's.
  - BF, Cape Cod and a matched CL-ODP ("CL-ODP, usable draws") each keep the first
    1,000 usable candidates of each replicate, in candidate order, so all three are
    computed on exactly the same pseudo-data. CL-ODP's gamma streams are keyed on the
    candidate number, so its reserve on a candidate is the same in both sets.
  - E1 and E2 are decided against this matched CL-ODP. The published CL-ODP keeps
    draws with a factor ≤ 0. Scoring BF and Cape Cod on replaced draws against it
    would let that difference in draws, not the methods, move d_b: through the width,
    and through the miss penalty when the outcome falls outside.
  - The number of books and draws affected is reported, and so is the number of
    usable draws in which some G*_k exceeds 2, the near-zero cumulative factors the
    rule keeps.
  - The worst book and replicate today needs candidate 1,843 of 2,000. If a book runs
    out of usable candidates, a test fails.
- **Process variance.** As for CL-ODP, one aggregated pair of gammas per draw:
  - The expected future increments are `m*_ik = U*_i · (G*_(k+1) − G*_k)` for each
    lag k from accident year i's latest known lag to 9, where U*_i is the draw's
    expected ultimate loss for that year.
  - `reserve = φ·(G₊ − G₋)`, with shapes `Σ m*⁺ / φ` and `Σ |m*⁻| / φ`.
  - φ is the book's scale from the paid chain-ladder fit. BF and Cape Cod have no
    fit of their own, so this borrows the chain-ladder's estimate; the report says so.
  - The gamma sampler is the same algorithm as CL-ODP's, on its own streams.
- **Streams.** New streams keep each method's randomness independent of the others
  and leave every CL-ODP draw unchanged: `bf_prior`, `bf_pos`, `bf_neg`, `cc_pos`
  and `cc_neg`. The key and field rules are those of the pre-registration. The
  sensitivities reuse their method's streams and the same z, so each stays paired
  with its main version.

## Bornhuetter–Ferguson

- **Exposure.** P_i is the book's net earned premium for accident year i, from known
  cells. It is constant within an accident year.
- **A priori.**
  - "The company" is the CAS group code (`company_code`), the cluster unit.
  - For book b in line l and accident year i:
    `ELR0_bi = median over books b′ in line l, with passes_quality and
    company_code ≠ company_code(b), of ult_b′i / P_b′i`.
  - ult is the paid chain-ladder ultimate from `fct_reserve_by_accident_year`, fitted
    on the original data. For accident year 2007 it rests on lag 1 alone.
  - If no other book qualifies, the median over every line's other books is used.
    No line is that small today.
- **A-priori uncertainty.**
  - `σ_l = 1.4826 · median |r|`, over every qualifying book b′ in line l and
    accident year i, where `r = ln(ult_b′i / P_b′i) − ln(median_i)`. The median is
    over all qualifying books in the line, none left out.
  - If b's line has fewer than 10 qualifying books from other companies, b uses
    `σ_all`: the same statistic with the r of every line pooled, each still taken
    against its own line's median. Today that is medmal (5 others) and prodliab (9).
    The pre-registration fixed this fallback; for prodliab it shrinks σ from 0.77 to
    0.35, and the sensitivity below shows what that does.
  - σ includes the book's own residuals. It is one value per line, so leaving one book
    out would change it very little.
  - Each draw takes one `z` from Box–Muller, with stream `bf_prior`, index 0 and
    fields 0 and 1. `ELR*_i = ELR0_i · exp(σ·z)` for every accident year of that draw.
- **Projection.** `U*_i = P_i · ELR*_i`, and the mean reserve of the draw is
  `Σ_i U*_i · (1 − G*_(latest_i))`. Process variance is added as above.
- **Sensitivities.** Replicate 1 only, the same z:
  - A single loss ratio for the line, leaving the company out: the median over the
    same books of `Σ_i ult_b′i / Σ_i P_b′i`, for every accident year, with the same σ.
  - Own-line σ from the mature accident years 1998–2002 only, with no fallback.
- **Stated limits.**
  - One z per draw means the a-priori error is perfectly correlated across accident
    years. Peer residuals correlate less (0.06 to 0.71 at a one-year gap).
  - The median-preserving multiplier raises the mean a priori by exp(σ²/2), +23% in
    othliab.
  - The peers' 2007 diagonals were not public on 31 December 2007, so BF has
    information an actuary then lacked.
  - Each book's ELR0 comes from other companies' books, which the company resamples
    also draw, but every resample holds each book's ELR0 fixed. So E1's interval is
    conditional on the a priori and somewhat too narrow.

## Cape Cod

- **Loss ratio.** For each draw:
  `ELR*_i = Σ_j 0.75^|i−j| · C*_j / Σ_j 0.75^|i−j| · P_j · G*_(latest_j)`.
  C*_j is the draw's pseudo-diagonal for accident year j. Accident years are indexed
  1998–2007.
- **Projection.** `U*_i = P_i · ELR*_i`, then as for BF.
- A drawn loss ratio may be ≤ 0, because pseudo-data can be negative. Such a draw is
  kept; no book or draw is dropped for it.
- **Sensitivity.** A decay of 1, the unweighted Cape Cod. Replicate 1 only.

## Point versions

The deterministic BF and Cape Cod run on the original fit: BF with ELR0 and the
chain-ladder CDFs, and Cape Cod with the actual diagonal. They are used to check the
SQL against `chainladder` and to report point errors. They do not enter E1 or E2.

## Reported-incurred chain-ladder, a separate scoreboard

- **Measure.** Reported incurred is `IncurredLosses − BulkLoss` per cell.
- **Method.** The paid chain-ladder and Mack's standard error, unchanged, applied to
  reported incurred. The SQL is shared through macros, so paid and reported incurred
  run the same code. Every paid table must be unchanged by the refactor.
- **Books.** The 332 scored books with positive reported incurred in every known
  cell; 330 today. The positivity rule reads known cells only, and the restriction to
  the scored set sits only in models tagged `scoring`.
- **Outcome.** Reported incurred at lag 10, summed over accident years, minus
  reported incurred to date.
- **Interval.** A lognormal needs a positive reserve and standard error, which 288
  books have. Reported incurred often develops downward, so the 42 without are not a
  random subset. The scoreboard therefore gives two coverages side by side, and every
  headline sentence quotes both: the lognormal on the books where it is defined, and
  a normal interval on every eligible book.
- **Reported.** Coverage at 95% and 50% with the cluster CI for each 95% figure, the
  shares above and below, and the median error per unit of premium. It is not set
  against any paid method.
- 79 books have negative BulkLoss, as the pre-registration states, and the report
  says so.

## The carried reserve, a point-only benchmark

- `carried_b = Σ (IncurredLosses − CumPaidLoss)` over the 2007 diagonal cells.
- **Its own target.** It is scored first against the insurer's own view at lag 10:
  `y_inc = Σ_i IncurredLosses_(i,10) − paid to date`. Both sides then include case
  reserves and bulk IBNR beyond lag 10, and accident year 1998, already at lag 10 in
  2007, contributes its own run-off. It reports the median error per unit of premium,
  the share of books over-reserved with its cluster CI, and the median absolute error
  per unit of premium.
- **Beside chain-ladder.** It is also scored against the paid outcome y, beside
  chain-ladder: the median error per unit of premium, the share of books where the
  estimate is above y (so labelled, not "over-reserved") with its cluster CI, and the
  median absolute error per unit of premium. Every statement of that comparison says
  that the carried reserve includes payments after lag 10, all of accident year
  1998's remaining reserve, and bulk IBNR, while y counts none of them, so a carried
  reserve above y is expected.
- Errors are divided by premium, not by the estimate, because 3 carried reserves are
  ≤ 0.
- `PostedReserves2007` is not used.

## Look-ahead and verification

- Every new estimation model is covered by the metamorphic look-ahead test unless it
  is tagged `scoring`. The tagged list in the test is updated deliberately.
- **Refactor.** A build of 39603c6 and a build of the M3b branch are compared: every
  table that exists in the first has the same rows and values in the second (exact
  for integers, strings and booleans, relative 1e-9 for floats), and every M1–M3a key
  of `results.json` is unchanged. Reported incurred gets its own estimability rule on
  known cells; the paid estimation input is not changed.
- **A priori.** ELR0 and σ for every book are recomputed in pandas straight from the
  raw CSV, with chain-ladder ultimates fitted there, and must match the SQL to a
  relative 1e-9. Medians of an even count interpolate (DuckDB `median`, numpy
  `median`).
- **Point methods.** On the 40 books of the existing reference test:
  - `BornhuetterFerguson(apriori=1.0)` with `sample_weight` = P_i·ELR0_i must match the
    SQL point BF to a relative 1e-9. Its `apriori_sigma` is not used.
  - `CapeCod(decay=0.75, trend=0)` with `sample_weight` = the premium triangle's latest
    diagonal must match the SQL point Cape Cod to a relative 1e-9.
- **Reported incurred.** The SQL ultimates and Mack standard errors match
  `chainladder`'s `MackChainladder` on the same 40 books, as for paid.
- **Draws.** The Python reference reproduces the SQL's BF, Cape Cod and matched
  CL-ODP usable draws, and which candidates were kept, on the 25 sampled CAS books.
  The sample includes six books with factors ≤ 0, which is deliberate. Each reserve
  must agree within 1e-9 × Σ|m*|, because 1/CDF* amplifies differences.
- **A priori.** A dbt unit test fixes the leave-company-out median and the σ
  fallback on a small fixture.
- **Normals.** The `bf_prior` normals pass a Kolmogorov–Smirnov test against N(0, 1),
  p > 0.001.

## Changes to the pre-registration

1. **Usable draws, and the CL-ODP E1 and E2 are set against.** The pre-registration
   did not foresee factors ≤ 0 in non-degenerate draws. Where one occurs, BF and Cape
   Cod replace the draw, because a negative CDF has no meaning as a share paid. So
   that the contrast stays on the same draws, E1 and E2 are decided against CL-ODP on
   the same usable candidates. The published CL-ODP is unchanged, and the contrast
   against it is reported as a sensitivity.
2. **The carried reserve's target.** The pre-registration scored it against y only.
   y leaves out what the carried reserve includes, so it is now scored first against
   the insurer's own lag-10 incurred, with the y comparison beside chain-ladder.
3. **Two added sensitivities.** BF with σ from mature accident years, and E1/E2 against
   the published CL-ODP.
4. **Wording.** The pre-registration says a contrast is "better" or "worse" only if
   Holm and the gate on S allow it, and otherwise "not distinguishable, or mixed if
   the gate fails". These notes read "the gate fails" as the S interval lying on the
   other side of 50% when Holm-adjusted p < 0.05, the same rule as the primary
   contrast.
5. **σ.** "The median absolute deviation of the log loss ratios behind the medians"
   is fixed as the median absolute log residual from each accident year's line
   median, pooled over accident years.
