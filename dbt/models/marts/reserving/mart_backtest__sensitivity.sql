-- Does the headline depend on the filtering choices? Same metrics on alternative subsets.

select
    'All scored triangles'                                          as subset,
    count(*)                                                        as triangles,
    avg(case when pit between 0.025 and 0.975 then 1.0 else 0 end)  as coverage_95,
    avg(case when pit between 0.25  and 0.75  then 1.0 else 0 end)  as coverage_50
from {{ ref('fct_reserve_backtest') }}
where is_scored

union all

select
    'Cumulative paid decreases at most twice',
    count(*),
    avg(case when pit between 0.025 and 0.975 then 1.0 else 0 end),
    avg(case when pit between 0.25  and 0.75  then 1.0 else 0 end)
from {{ ref('fct_reserve_backtest') }}
where is_scored and flag_mostly_monotone_paid

union all

select
    'Net earned premium above the median',
    count(*),
    avg(case when pit between 0.025 and 0.975 then 1.0 else 0 end),
    avg(case when pit between 0.25  and 0.75  then 1.0 else 0 end)
from {{ ref('fct_reserve_backtest') }}
where is_scored
  and premium_net_total > (
      select median(premium_net_total) from {{ ref('fct_reserve_backtest') }} where is_scored
  )
