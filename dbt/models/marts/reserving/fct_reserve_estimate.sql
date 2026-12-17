-- Triangle totals. Accident years share estimated factors, so their errors are
-- correlated; Mack's total MSE adds, for each year i,
--   ultimate_i * (sum of ultimates of younger years) * covariance_weight_i.

with by_year as (
    select
        *,
        coalesce(sum(ultimate) over (
            partition by triangle_id order by accident_year desc
            rows between unbounded preceding and 1 preceding
        ), 0) as younger_ultimate
    from {{ ref('fct_reserve_by_accident_year') }}
),

totals as (
    select
        triangle_id,
        any_value(triangle_source)                                   as triangle_source,
        count(*)                                                     as n_accident_years,
        sum(paid_to_date)                                            as paid_to_date,
        sum(ultimate)                                                as ultimate,
        sum(reserve)                                                 as reserve,
        sqrt(sum(mack_mse) + sum(ultimate * younger_ultimate * covariance_weight)) as mack_se
    from by_year
    group by triangle_id
)

select
    *,
    mack_se / nullif(reserve, 0) as mack_cv
from totals
