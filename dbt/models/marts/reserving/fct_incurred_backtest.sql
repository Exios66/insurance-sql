-- Reported-incurred chain-ladder scored against the outcome it predicts: reported
-- incurred at lag 10, summed over accident years, minus reported incurred to date.
-- A lognormal interval needs a positive reserve and standard error. A normal interval
-- is scored on every eligible book, because the books without a lognormal are not a
-- random subset. Eligibility (positive reported incurred on known cells) is decided
-- in estimation; the scored-set restriction is only here.

with at_lag_10 as (
    select
        triangle_id,
        sum(incurred_cumulative - bulk_ibnr_reserve) as reported_at_10
    from {{ ref('stg_cas__triangle_cells') }}
    where dev_lag = {{ var('development_lags') }}
    group by triangle_id
),

books as (
    select
        s.triangle_id,
        s.company_code,
        s.lob,
        s.premium_net_total,
        e.reserve                                                    as estimated_reserve,
        e.mack_se,
        a.reported_at_10 - e.reported_to_date                        as actual_reserve
    from {{ ref('fct_reserve_backtest') }} as s
    inner join {{ ref('fct_reserve_incurred_estimate') }} as e on e.triangle_id = s.triangle_id
    inner join at_lag_10 as a on a.triangle_id = s.triangle_id
    where s.is_scored
),

lognormal as (
    select
        triangle_id, company_code, lob, premium_net_total, estimated_reserve, mack_se, actual_reserve,
        'lognormal' as interval_shape,
        exp(ln(estimated_reserve) - 0.5 * ln(1 + (mack_se / estimated_reserve) ^ 2)
            - 1.959963985 * sqrt(ln(1 + (mack_se / estimated_reserve) ^ 2))) as lower_95,
        exp(ln(estimated_reserve) - 0.5 * ln(1 + (mack_se / estimated_reserve) ^ 2)
            + 1.959963985 * sqrt(ln(1 + (mack_se / estimated_reserve) ^ 2))) as upper_95,
        exp(ln(estimated_reserve) - 0.5 * ln(1 + (mack_se / estimated_reserve) ^ 2)
            - 0.674489750 * sqrt(ln(1 + (mack_se / estimated_reserve) ^ 2))) as lower_50,
        exp(ln(estimated_reserve) - 0.5 * ln(1 + (mack_se / estimated_reserve) ^ 2)
            + 0.674489750 * sqrt(ln(1 + (mack_se / estimated_reserve) ^ 2))) as upper_50
    from books
    where estimated_reserve > 0 and mack_se > 0
),

normal as (
    select
        triangle_id, company_code, lob, premium_net_total, estimated_reserve, mack_se, actual_reserve,
        'normal' as interval_shape,
        estimated_reserve - 1.959963985 * mack_se                       as lower_95,
        estimated_reserve + 1.959963985 * mack_se                       as upper_95,
        estimated_reserve - 0.674489750 * mack_se                       as lower_50,
        estimated_reserve + 0.674489750 * mack_se                       as upper_50
    from books
),

intervals as (
    select * from lognormal
    union all
    select * from normal
)

select
    *,
    actual_reserve between lower_95 and upper_95                       as covered_95,
    actual_reserve between lower_50 and upper_50                       as covered_50,
    actual_reserve > upper_95                                          as above_95,
    actual_reserve < lower_95                                          as below_95,
    interval_score(lower_95, upper_95, actual_reserve, 0.05)           as interval_score_95,
    (estimated_reserve - actual_reserve) / premium_net_total           as error_per_premium
from intervals
