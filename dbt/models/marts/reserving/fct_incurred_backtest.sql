-- The reported-incurred scoreboard (preregistration, M3b and Amendment 1): chain-ladder
-- with Mack's interval on reported incurred, scored against what it predicts, reported
-- incurred at lag 10 less reported incurred to date. One row per scored paid book.
-- It predicts a different quantity from the paid methods, so it is never compared
-- with them.
--   is_scored         reported incurred positive in every known cell, a lag-10 outcome
--                     for every accident year, and a positive reserve and standard error
--                     (a lognormal needs a positive mean)
--   is_scored_normal  the first two rules only: the normal-interval sensitivity

with outcomes as (
    select
        triangle_id,
        sum(incurred_cumulative - bulk_ibnr_reserve)
            filter (where dev_lag = {{ var('development_lags') }})               as actual_ultimate,
        -- SUM skips NULLs, so a missing outcome would silently shrink the actual
        count(incurred_cumulative - bulk_ibnr_reserve)
            filter (where dev_lag = {{ var('development_lags') }})
            = {{ var('development_lags') }}                                      as has_complete_outcome
    from {{ ref('stg_cas__triangle_cells') }}
    group by triangle_id
),

joined as (
    select
        b.triangle_id,
        b.company_code,
        b.lob,
        b.premium_net_total,
        q.n_negative_known_bulk,
        e.incurred_to_date,
        e.reserve                                          as estimated_reserve,
        e.mack_se,
        e.mack_cv,
        o.actual_ultimate - e.incurred_to_date             as actual_reserve,
        o.has_complete_outcome
            and e.mack_se > 0                              as is_scored_normal,
        o.has_complete_outcome
            and e.reserve > 0 and e.mack_se > 0            as is_scored
    from {{ ref('fct_reserve_backtest') }} as b
    inner join {{ ref('fct_incurred_reserve_estimate') }} as e on b.triangle_id = e.triangle_id
    inner join {{ ref('int_quality__triangle_rules') }} as q on b.triangle_id = q.triangle_id
    inner join outcomes as o on b.triangle_id = o.triangle_id
    where b.is_scored
),

bounds as (
    select
        *,
        case when is_scored then ln(estimated_reserve) - 0.5 * ln(1 + mack_cv ^ 2) end as ln_mu,
        case when is_scored then sqrt(ln(1 + mack_cv ^ 2)) end                         as ln_sigma
    from joined
)

select
    triangle_id,
    company_code,
    lob,
    premium_net_total,
    n_negative_known_bulk,
    incurred_to_date,
    estimated_reserve,
    actual_reserve,
    mack_se,
    mack_cv,
    is_scored,
    is_scored_normal,
    exp(ln_mu - 1.959963985 * ln_sigma)                                as lower_95,
    exp(ln_mu + 1.959963985 * ln_sigma)                                as upper_95,
    exp(ln_mu - 0.674489750 * ln_sigma)                                as lower_50,
    exp(ln_mu + 0.674489750 * ln_sigma)                                as upper_50,
    case when is_scored then lognorm_cdf(actual_reserve, estimated_reserve, mack_se) end as pit,
    case when is_scored_normal
         then norm_cdf((actual_reserve - estimated_reserve) / mack_se) end           as pit_normal,
    case when is_scored then interval_score(
        exp(ln_mu - 1.959963985 * ln_sigma), exp(ln_mu + 1.959963985 * ln_sigma), actual_reserve, 0.05)
    end                                                                as interval_score_95
from bounds
