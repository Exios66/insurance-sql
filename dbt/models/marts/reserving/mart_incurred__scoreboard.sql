-- The reported-incurred scoreboard's calibration: coverage, misses on each side and the
-- mean interval score per unit of premium, with the lognormal interval (the headline)
-- and a normal one (the sensitivity, which can score a reserve of zero or less).

select
    1                                                                as check_order,
    'Lognormal interval'                                             as interval_shape,
    count(*)                                                         as triangles,
    avg((pit between 0.025 and 0.975)::int)                          as coverage_95,
    avg((pit between 0.25 and 0.75)::int)                            as coverage_50,
    avg((pit > 0.975)::int)                                          as share_above_95,
    avg((pit < 0.025)::int)                                          as share_below_95,
    avg(interval_score_95 / premium_net_total)                       as mean_interval_score_95,
    count(*) filter (where n_negative_known_bulk > 0)                as books_with_negative_bulk
from {{ ref('fct_incurred_backtest') }}
where is_scored

union all

select
    2,
    'Normal interval, including reserves of zero or less',
    count(*),
    avg((pit_normal between 0.025 and 0.975)::int),
    avg((pit_normal between 0.25 and 0.75)::int),
    avg((pit_normal > 0.975)::int),
    avg((pit_normal < 0.025)::int),
    null,
    count(*) filter (where n_negative_known_bulk > 0)
from {{ ref('fct_incurred_backtest') }}
where is_scored_normal
