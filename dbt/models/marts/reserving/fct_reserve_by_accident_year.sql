-- Chain-ladder ultimate, reserve and Mack (1993) standard error per accident year.

with factors as (
    select * from {{ ref('int_reserving__development_factors') }}
),

latest as (  -- the latest known diagonal
    select
        triangle_id,
        any_value(triangle_source)              as triangle_source,
        accident_year,
        max(dev_lag)                            as latest_lag,
        arg_max(paid_cumulative, dev_lag)       as paid_to_date
    from {{ ref('int_reserving__known_cells') }}
    group by triangle_id, accident_year
),

with_cdf as (
    select
        l.*,
        coalesce(f.cdf_to_ultimate, 1)          as cdf_to_ultimate   -- fully developed: 1
    from latest as l
    left join factors as f
        on f.triangle_id = l.triangle_id and f.from_lag = l.latest_lag
),

future_steps as (  -- one row per accident year per remaining development step
    select
        c.triangle_id,
        c.accident_year,
        c.paid_to_date * c.cdf_to_ultimate / f.cdf_to_ultimate  as projected_paid,  -- C-hat at step k
        f.dev_factor,
        f.weight_sum,
        f.sigma2
    from with_cdf as c
    inner join factors as f
        on f.triangle_id = c.triangle_id and f.from_lag >= c.latest_lag
),

step_sums as (
    select
        triangle_id,
        accident_year,
        -- process variance + parameter (estimation) variance, Mack (1993) theorem 3
        sum(sigma2 / dev_factor ^ 2 * (1 / projected_paid + 1 / weight_sum)) as mse_multiplier,
        -- this year's share of the covariance between years that use the same factors
        sum(2 * sigma2 / dev_factor ^ 2 / weight_sum)                        as covariance_weight
    from future_steps
    group by triangle_id, accident_year
)

select
    c.triangle_id,
    c.triangle_source,
    c.accident_year,
    c.latest_lag,
    c.paid_to_date,
    c.cdf_to_ultimate,
    c.paid_to_date * c.cdf_to_ultimate                                       as ultimate,
    c.paid_to_date * c.cdf_to_ultimate - c.paid_to_date                      as reserve,
    (c.paid_to_date * c.cdf_to_ultimate) ^ 2 * coalesce(s.mse_multiplier, 0) as mack_mse,
    sqrt((c.paid_to_date * c.cdf_to_ultimate) ^ 2 * coalesce(s.mse_multiplier, 0)) as mack_se,
    coalesce(s.covariance_weight, 0)                                         as covariance_weight
from with_cdf as c
left join step_sums as s
    on s.triangle_id = c.triangle_id and s.accident_year = c.accident_year
