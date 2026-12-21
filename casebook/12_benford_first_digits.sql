-- Chapter 12. Do the claim amounts' first digits follow Benford's law?
-- Reads: ledger_claims
-- Counts each leading digit, sets it against Benford's share log10(1 + 1/d), and adds
-- up Pearson's chi-square over the nine digits. With 8 degrees of freedom the p-value
-- has a closed form: P(chi2_8 > x) = exp(-x/2) (1 + x/2 + (x/2)^2/2 + (x/2)^3/6),
-- also given as a base-10 logarithm, which stays finite where p underflows.
-- The amounts are the REAL freMTPL2 claim amounts the synthetic ledger carries.
-- Amounts that recur 500 times or more are shown apart. A screening pattern only: a
-- misfit says the amounts are not Benford-like, not that any of them is wrong.

with amounts as (
    select claim_amount from ledger_claims
),

recurring as (
    select claim_amount
    from amounts
    group by claim_amount
    having count(*) >= 500
),

samples as (
    select 'all amounts' as sample, claim_amount from amounts
    union all
    select 'without recurring amounts', claim_amount from amounts
    where claim_amount not in (select r.claim_amount from recurring as r)
),

digits as (
    -- every amount is at least 1, so the first character of its whole part is its
    -- first significant digit (no floating-point log10 at powers of ten)
    select sample, left(floor(claim_amount)::bigint::varchar, 1)::integer as digit
    from samples
    where claim_amount >= 1
),

counted as (
    select
        s.sample,
        d.digit,
        count(x.digit)                                     as observed,
        sum(count(x.digit)) over (partition by s.sample)   as n,
        log10(1 + 1.0 / d.digit)                           as benford_share
    from (select distinct sample from samples) as s
    cross join range(1, 10) as d(digit)
    left join digits as x on s.sample = x.sample and d.digit = x.digit
    group by s.sample, d.digit
),

scored as (
    select
        *,
        observed / n                                             as observed_share,
        n * benford_share                                        as expected,
        (observed - n * benford_share) ^ 2 / (n * benford_share) as chi2_term
    from counted
),

tests as (
    select *, sum(chi2_term) over (partition by sample) as chi2_exact
    from scored
)

select
    sample,
    digit,
    observed,
    n,
    observed_share,
    benford_share,
    expected,
    chi2_term,
    round(chi2_exact, 9)                                                          as chi2,
    exp(-chi2_exact / 2)
        * (1 + chi2_exact / 2 + (chi2_exact / 2) ^ 2 / 2 + (chi2_exact / 2) ^ 3 / 6) as p_value,
    (-chi2_exact / 2
        + ln(1 + chi2_exact / 2 + (chi2_exact / 2) ^ 2 / 2 + (chi2_exact / 2) ^ 3 / 6))
        / ln(10)                                                                  as log10_p_value
from tests
order by sample, digit
