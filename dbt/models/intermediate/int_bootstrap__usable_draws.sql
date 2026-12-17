-- The candidate draws shared by the M3b bootstrap methods (preregistration/
-- m3b-implementation-notes.md, "Draws"): the first bootstrap_draws candidates of each
-- CAS book and replicate, in candidate order, that are not degenerate and whose every
-- refitted factor is > 0. A factor <= 0 makes a cumulative development factor <= 0,
-- which has no meaning as a share paid for Bornhuetter-Ferguson or Cape Cod; such a
-- draw is replaced by the next usable candidate. The matched chain-ladder bootstrap
-- uses the same draws, so the contrasts compare methods on the same pseudo-data.

with candidates as (
    select
        triangle_id,
        replicate,
        draw,
        bool_or(is_degenerate)                                  as is_degenerate,
        min(dev_factor)                                         as min_factor
    from {{ ref('int_bootstrap__draw_factors') }}
    where triangle_id in (select triangle_id from {{ ref('int_bf__apriori') }})
    group by triangle_id, replicate, draw
),

ranked as (
    select
        *,
        row_number() over (partition by triangle_id, replicate order by draw) as usable_rank
    from candidates
    where not is_degenerate
      and min_factor > 0
)

select triangle_id, replicate, draw, usable_rank
from ranked
where usable_rank <= {{ var('bootstrap_draws') }}
