-- Chapter 5's chart: each plan's hold-out Lorenz curve, thinned to at most one point
-- per percent of exposure (the last point in each percent), plus the origin.

with curve as (
    {{ lorenz_points(ref('fct_pricing__holdout_scores')) }}
)

select plan, 0.0 as x, 0.0 as y
from (select distinct plan from curve)

union all

select plan, x, y
from curve
qualify row_number() over (partition by plan, ceil(x * 100) order by x desc) = 1
