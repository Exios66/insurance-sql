-- The estimates made at the valuation date, scored against what was actually paid by
-- development lag 10. One row per estimable CAS book. The headline set is is_scored:
-- books that pass every quality rule, have a positive reserve and standard error, and
-- have every accident year's lag-10 paid value to score against. is_scorable drops the
-- premium rule, for the sensitivity check. The outcome rule reads future cells, so it
-- decides only which books can be scored, never what was estimated.

with actuals as (
    select
        triangle_id,
        any_value(company_code)                                          as company_code,
        any_value(company_name)                                          as company_name,
        any_value(lob)                                                   as lob,
        sum(paid_cumulative) filter (where dev_lag = {{ var('development_lags') }}) as actual_ultimate,
        -- SUM skips NULLs, so a missing outcome would silently shrink the actual
        count(paid_cumulative) filter (where dev_lag = {{ var('development_lags') }})
            = {{ var('development_lags') }}                              as has_complete_outcome,
        sum(premium_net)     filter (where dev_lag = 1)                  as premium_net_total
    from {{ ref('stg_cas__triangle_cells') }}
    group by triangle_id
),

joined as (
    select
        e.triangle_id,
        a.company_code,
        a.company_name,
        a.lob,
        q.flag_mostly_monotone_paid,
        q.passes_quality,
        a.premium_net_total,
        e.paid_to_date,
        e.ultimate                                  as estimated_ultimate,
        a.actual_ultimate,
        e.reserve                                   as estimated_reserve,
        a.actual_ultimate - e.paid_to_date          as actual_reserve,
        e.mack_se,
        e.mack_cv,
        a.has_complete_outcome,
        a.has_complete_outcome and e.reserve > 0 and e.mack_se > 0 as is_scorable,
        q.passes_quality and a.has_complete_outcome and e.reserve > 0 and e.mack_se > 0 as is_scored
    from {{ ref('fct_reserve_estimate') }} as e
    inner join actuals as a on a.triangle_id = e.triangle_id
    inner join {{ ref('int_quality__triangle_rules') }} as q on q.triangle_id = e.triangle_id
    where e.triangle_source = 'cas'
),

lognormal as (  -- method-of-moments lognormal for the reserve
    select
        *,
        case when is_scorable then ln(estimated_reserve) - 0.5 * ln(1 + mack_cv ^ 2) end as ln_mu,
        case when is_scorable then sqrt(ln(1 + mack_cv ^ 2)) end                         as ln_sigma
    from joined
)

select
    triangle_id,
    company_code,
    company_name,
    lob,
    flag_mostly_monotone_paid,
    passes_quality,
    premium_net_total,
    paid_to_date,
    estimated_ultimate,
    actual_ultimate,
    estimated_reserve,
    actual_reserve,
    mack_se,
    mack_cv,
    has_complete_outcome,
    is_scorable,
    is_scored,
    estimated_reserve - actual_reserve                        as reserve_error,
    -- premium is the denominator only where the premium rule holds
    case when passes_quality
         then (estimated_reserve - actual_reserve) / premium_net_total end as reserve_error_pct_of_premium,
    case when is_scorable
         then (estimated_reserve - actual_reserve) / estimated_reserve end as reserve_error_pct_of_reserve,
    exp(ln_mu - 1.959963985 * ln_sigma)                       as reserve_p02_5,
    exp(ln_mu + 1.959963985 * ln_sigma)                       as reserve_p97_5,
    -- Probability integral transform: where the actual outcome landed in the predicted
    -- distribution. Calibrated intervals give PIT values uniform on [0, 1].
    case when is_scorable
         then lognorm_cdf(actual_reserve, estimated_reserve, mack_se) end as pit,
    -- The same test with a normal instead of a lognormal shape. A lognormal puts no
    -- mass at or below zero, so a book whose reserve ran out (actual <= 0) is a
    -- certain miss; the normal can score it.
    case when is_scorable
         then norm_cdf((actual_reserve - estimated_reserve) / mack_se) end as pit_normal,
    -- Order of the scored books from the narrowest interval to the widest. Every
    -- consumer (the width quarters, the bootstrap, the published chart) reads this one
    -- ranking, so none re-derives it from rounded values or breaks ties differently.
    case when is_scored
         then row_number() over (partition by is_scored order by mack_cv, triangle_id) end as width_rank
from lognormal
