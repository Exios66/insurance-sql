-- Were the most confident estimates the most reliable? Books split into quarters by
-- the width of their interval (Mack coefficient of variation), narrowest first.

with ranked as (
    select
        *,
        ntile(4) over (order by mack_cv, triangle_id) as width_quartile
    from {{ ref('fct_reserve_backtest') }}
    where is_scored
)

select
    width_quartile,
    count(*)                                                        as triangles,
    min(mack_cv)                                                    as min_mack_cv,
    median(mack_cv)                                                 as median_mack_cv,
    max(mack_cv)                                                    as max_mack_cv,
    avg(case when pit between 0.025 and 0.975 then 1.0 else 0 end)  as coverage_95,
    avg(case when pit between 0.25  and 0.75  then 1.0 else 0 end)  as coverage_50,
    avg(case when pit > 0.975 then 1.0 else 0 end)                  as share_above_95,
    avg(case when pit < 0.025 then 1.0 else 0 end)                  as share_below_95
from ranked
group by width_quartile
