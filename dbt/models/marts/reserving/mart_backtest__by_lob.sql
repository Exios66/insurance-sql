-- Headline table: interval coverage and error by line of business, with an all-lines row.

with scored as (
    select b.*, l.lob_name
    from {{ ref('fct_reserve_backtest') }} as b
    inner join {{ ref('lines_of_business') }} as l on l.lob = b.lob
    where b.is_scored
)

select
    case when grouping(lob) = 1 then 'all' else lob end         as lob,
    case when grouping(lob) = 1 then 'All lines'
         else any_value(lob_name) end                           as lob_name,
    grouping(lob) = 1                                           as is_total,
    count(*)                                                    as triangles,
    avg(case when pit between 0.025 and 0.975 then 1.0 else 0 end) as coverage_95,
    avg(case when pit between 0.25  and 0.75  then 1.0 else 0 end) as coverage_50,
    avg(case when pit > 0.975 then 1.0 else 0 end)              as share_above_95,
    avg(case when pit < 0.025 then 1.0 else 0 end)              as share_below_95,
    median(reserve_error_pct_of_premium)                        as median_error_pct_of_premium,
    -- the same error as a share of the estimated reserve: premium is ten years of
    -- premium, so a small share of it can still be a large share of the reserve
    median(reserve_error_pct_of_reserve)                        as median_error_pct_of_reserve,
    median(mack_cv)                                             as median_mack_cv
from scored
group by rollup (lob)
