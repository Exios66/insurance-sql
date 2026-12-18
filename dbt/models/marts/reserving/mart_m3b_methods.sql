-- Coverage and the mean interval score of each M3b method, per replicate. The paired
-- contrasts, Holm adjustment and wording are computed in scripts/export_results.py.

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
    count(*) filter (where actual_reserve <= 0)                     as ran_out,
    count(*) filter (where actual_reserve <= 0 and covered_95)      as ran_out_covered_95
from {{ ref('fct_m3b_backtest') }}
group by method, replicate
