-- One row per book, replicate and kept draw: the reserve the draw predicts.
--   1. Each accident year is projected from its pseudo-diagonal with the draw's factors.
--   2. Process variance: under the ODP model an increment with mean m is phi times a
--      Poisson-like variable of mean m / phi. Gammas with a common scale add, so the
--      positive expected increments become one Gamma(sum m+ / phi, scale phi) and the
--      negative ones another, and the reserve is their difference.
-- The projection and the gamma sampler are macros (macros/odp.sql), shared with the
-- other bootstrap methods.

-- The first bootstrap_draws non-degenerate candidates of each book and replicate, in
-- candidate order: a degenerate draw is replaced by the next candidate.
with kept as (
    select triangle_id, replicate, draw, kept_rank
    from (
        select
            triangle_id, replicate, draw,
            row_number() over (partition by triangle_id, replicate order by draw) as kept_rank
        from {{ ref('int_bootstrap__draw_factors') }}
        where not is_degenerate
        group by triangle_id, replicate, draw
    )
    where kept_rank <= {{ var('bootstrap_draws') }}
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
    k.kept_rank,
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
