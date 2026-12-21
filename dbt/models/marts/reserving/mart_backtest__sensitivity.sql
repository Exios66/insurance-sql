-- Does the headline depend on the filtering and modelling choices? The same coverage
-- metrics on alternative subsets and with a different interval shape.

with b as (
    select
        *,
        pit        between 0.025 and 0.975 as in_95,
        pit        between 0.25  and 0.75  as in_50,
        pit_normal between 0.025 and 0.975 as in_95_normal,
        pit_normal between 0.25  and 0.75  as in_50_normal
    from {{ ref('fct_reserve_backtest') }}
    where is_scorable
),

median_premium as (
    select median(premium_net_total) as m from b where is_scored
)

select 1 as check_order, 'All scored books (headline)' as subset,
       count(*) as triangles, avg(cast(in_95 as integer)) as coverage_95, avg(cast(in_50 as integer)) as coverage_50
from b where is_scored

union all
select 2, 'Cumulative paid fell at most twice before the valuation date',
       count(*), avg(cast(in_95 as integer)), avg(cast(in_50 as integer))
from b where is_scored and flag_mostly_monotone_paid

union all
select 3, 'Net earned premium above the median',
       count(*), avg(cast(in_95 as integer)), avg(cast(in_50 as integer))
from b where is_scored and premium_net_total > (select mp.m from median_premium as mp)

union all
select 4, 'Actual reserve above zero (a lognormal cannot cover zero or less)',
       count(*), avg(cast(in_95 as integer)), avg(cast(in_50 as integer))
from b where is_scored and actual_reserve > 0

union all
select 5, 'Normal instead of lognormal interval',
       count(*), avg(cast(in_95_normal as integer)), avg(cast(in_50_normal as integer))
from b where is_scored

union all
select 6, 'Books failing only the premium rule added back',
       count(*), avg(cast(in_95 as integer)), avg(cast(in_50 as integer))
from b
