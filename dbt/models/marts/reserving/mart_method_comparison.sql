-- Each method's calibration on the scored books (paid methods, all scored against paid
-- at lag 10): coverage, misses on either side, and
-- the mean interval score per unit of premium (lower is better). The paired contrast
-- and its company-cluster interval are computed in scripts/export_results.py.

select
    method,
    replicate,
    count(*)                                                        as triangles,
    avg(covered_95::int)                                            as coverage_95,
    avg(covered_50::int)                                            as coverage_50,
    avg(above_95::int)                                              as share_above_95,
    avg(below_95::int)                                              as share_below_95,
    avg(interval_score_95 / premium_net_total)                      as mean_interval_score_95,
    avg(interval_score_50 / premium_net_total)                      as mean_interval_score_50,
    -- books whose reserve ran out (actual <= 0): a lognormal can never cover them
    count(*) filter (where actual_reserve <= 0)                     as ran_out,
    count(*) filter (where actual_reserve <= 0 and covered_95)      as ran_out_covered_95
from {{ ref('fct_method_backtest') }}
group by method, replicate
