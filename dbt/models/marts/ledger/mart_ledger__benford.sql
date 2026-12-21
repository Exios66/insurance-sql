-- Chapter 12. Do the claim amounts' first digits follow Benford's law?
-- Counts each leading digit, sets it against Benford's share log10(1 + 1/d) and adds
-- up Pearson's chi-square over the nine digits. With 8 degrees of freedom the p-value
-- has a closed form: P(chi2_8 > x) = exp(-x/2) (1 + x/2 + (x/2)^2/2 + (x/2)^3/6),
-- given also as a base-10 logarithm.
-- The amounts are the REAL freMTPL2 claim amounts carried by the ledger. Amounts that
-- recur at least `ledger_recurring_amount_count` times are shown apart. A screening
-- pattern only: a misfit says the amounts are not Benford-like, not that any is wrong.

with amounts as (
    select claim_amount from {{ ref('fct_ledger__claims') }}
),

recurring as (
    select claim_amount
    from amounts
    group by claim_amount
    having count(*) >= {{ var('ledger_recurring_amount_count') }}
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
        sum(count(x.digit)) over (partition by s.sample)    as n,
        log10(1 + 1.0 / d.digit)                            as benford_share
    from (select distinct sample from samples) as s
    cross join range(1, 10) as d(digit)
    left join digits as x on s.sample = x.sample and d.digit = x.digit
    group by s.sample, d.digit
),

scored as (
    select
        *,
        observed / n                                        as observed_share,
        n * benford_share                                   as expected,
        (observed - n * benford_share) ^ 2 / (n * benford_share) as chi2_term
    from counted
)

select
    *,
    round(sum(chi2_term) over (partition by sample), 9)    as chi2,
    exp(-sum(chi2_term) over (partition by sample) / 2) * (
        1
        + (sum(chi2_term) over (partition by sample) / 2)
        + (sum(chi2_term) over (partition by sample) / 2) ^ 2 / 2
        + (sum(chi2_term) over (partition by sample) / 2) ^ 3 / 6
    )                                                       as p_value,
    -- the same in logs, which stays finite where p underflows a double (all amounts)
    (-sum(chi2_term) over (partition by sample) / 2 + ln(
        1
        + (sum(chi2_term) over (partition by sample) / 2)
        + (sum(chi2_term) over (partition by sample) / 2) ^ 2 / 2
        + (sum(chi2_term) over (partition by sample) / 2) ^ 3 / 6
    )) / ln(10)                                             as log10_p_value
from scored
order by sample, digit
