-- The estimation input: only cells known at the valuation date, from books that
-- chain-ladder can run on (is_estimable), plus the Mack (1993) reference triangle.
-- Nothing after the valuation year may appear here (tested: assert_no_lookahead).

select
    c.triangle_id,
    'cas'                    as triangle_source,
    c.accident_year,
    c.dev_lag,
    c.paid_cumulative
from {{ ref('stg_cas__triangle_cells') }} as c
inner join {{ ref('int_quality__triangle_rules') }} as q
    on c.triangle_id = q.triangle_id
where q.is_estimable
  and c.is_known

union all

select
    triangle_id,
    'reference'              as triangle_source,
    accident_year,
    dev_lag,
    paid_cumulative
from {{ ref('stg_reference__genins') }}
