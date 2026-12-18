-- Every book Bornhuetter-Ferguson runs on must keep bootstrap_draws usable draws in
-- each replicate. A book whose candidates are all unusable emits no rows, so a count
-- on int_bootstrap__usable_draws alone would miss it and the later joins would drop
-- the book.

with expected as (
    select distinct a.triangle_id, r.replicate
    from {{ ref('int_bf__apriori') }} as a
    cross join range(1, {{ var('bootstrap_replicates') }} + 1) as r(replicate)
),

kept as (
    select triangle_id, replicate, count(*) as n_draws
    from {{ ref('int_bootstrap__usable_draws') }}
    group by triangle_id, replicate
)

select e.triangle_id, e.replicate, coalesce(k.n_draws, 0) as n_draws
from expected as e
left join kept as k
    on k.triangle_id = e.triangle_id and k.replicate = e.replicate
where coalesce(k.n_draws, 0) <> {{ var('bootstrap_draws') }}

union all

select k.triangle_id, k.replicate, k.n_draws
from kept as k
anti join expected as e
    on e.triangle_id = k.triangle_id and e.replicate = k.replicate
