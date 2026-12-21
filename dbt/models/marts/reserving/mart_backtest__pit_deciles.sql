-- Calibration histogram: PIT values in ten equal bins. Flat means calibrated; a U shape
-- means the intervals were too narrow.

with bins as (
    select range as decile from range(0, 10)
),

counts as (
    select least(floor(pit * 10), 9)::integer as decile, count(*) as triangles
    from {{ ref('fct_reserve_backtest') }}
    where is_scored
    group by decile
)

select
    b.decile,
    b.decile / 10.0                                     as pit_from,
    (b.decile + 1) / 10.0                               as pit_to,
    coalesce(c.triangles, 0)                            as triangles,
    sum(coalesce(c.triangles, 0)) over () / 10.0        as expected_if_calibrated
from bins as b
left join counts as c on b.decile = c.decile
order by b.decile
