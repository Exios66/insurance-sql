-- Reported-incurred chain-ladder, one row per interval shape. The cluster intervals
-- on the 95% coverage are added in scripts/export_results.py.

select
    interval_shape,
    count(*)                                                            as triangles,
    avg(covered_95::int)                                                as coverage_95,
    avg(covered_50::int)                                                as coverage_50,
    avg(above_95::int)                                                  as share_above_95,
    avg(below_95::int)                                                  as share_below_95,
    median(error_per_premium)                                           as median_error_per_premium
from {{ ref('fct_incurred_backtest') }}
group by interval_shape
