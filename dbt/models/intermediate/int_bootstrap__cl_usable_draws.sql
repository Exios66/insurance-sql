-- Chain-ladder ODP bootstrap on the usable draws (int_bootstrap__usable_draws): the
-- same projection and gamma streams as int_bootstrap__reserve_draws, so on a candidate
-- both models share, the reserve is the same. Bornhuetter-Ferguson and Cape Cod are
-- contrasted with this version, on exactly the same pseudo-data.

with kept as (
    select triangle_id, replicate, draw, usable_rank from {{ ref('int_bootstrap__usable_draws') }}
),

{{ odp_cl_projection('kept') }},

with_phi as (
    select d.*, b.phi, 'gamma_pos' as pos_stream, 'gamma_neg' as neg_stream
    from draws as d inner join {{ ref('int_bootstrap__books') }} as b on b.triangle_id = d.triangle_id
),

{{ odp_gammas('with_phi', ['triangle_id', 'replicate', 'draw']) }}

select
    d.triangle_id,
    d.replicate,
    d.draw,
    k.usable_rank,
    d.positive_increments - d.negative_increments                    as mean_reserve,
    d.positive_increments,
    d.negative_increments,
    case
        when b.phi > 0 then b.phi * (gp.gamma_unit - gn.gamma_unit)
        else d.positive_increments - d.negative_increments
    end                                                              as reserve
from draws as d
inner join kept as k on k.triangle_id = d.triangle_id and k.replicate = d.replicate and k.draw = d.draw
inner join {{ ref('int_bootstrap__books') }} as b on b.triangle_id = d.triangle_id
left join gammas as gp
    on gp.triangle_id = d.triangle_id and gp.replicate = d.replicate
   and gp.draw = d.draw and gp.stream = 'gamma_pos'
left join gammas as gn
    on gn.triangle_id = d.triangle_id and gn.replicate = d.replicate
   and gn.draw = d.draw and gn.stream = 'gamma_neg'
