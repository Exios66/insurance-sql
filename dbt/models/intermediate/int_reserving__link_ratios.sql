-- Each known cell paired with the next development lag of the same accident year.

select
    cur.triangle_id,
    cur.accident_year,
    cur.dev_lag                                   as from_lag,
    cur.paid_cumulative                           as paid_from,
    nxt.paid_cumulative                           as paid_to,
    nxt.paid_cumulative / cur.paid_cumulative     as link_ratio
from {{ ref('int_reserving__known_cells') }} as cur
inner join {{ ref('int_reserving__known_cells') }} as nxt
    on  nxt.triangle_id   = cur.triangle_id
    and nxt.accident_year = cur.accident_year
    and nxt.dev_lag       = cur.dev_lag + 1
