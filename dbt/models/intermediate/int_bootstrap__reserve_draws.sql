-- One row per book, replicate and kept draw: the reserve the draw predicts.
--   1. Each accident year is projected from its pseudo-diagonal with the draw's factors.
--   2. Process variance: under the ODP model an increment with mean m is phi times a
--      Poisson-like variable of mean m / phi. Gammas with a common scale add, so the
--      positive expected increments become one Gamma(sum m+ / phi, scale phi) and the
--      negative ones another, and the reserve is their difference.
-- Gamma variates come from macros/gamma.sql (Marsaglia & Tsang 2000, exact), which
-- the Bornhuetter-Ferguson and Cape Cod draws share.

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

factors as (
    select f.*
    from {{ ref('int_bootstrap__draw_factors') }} as f
    where exists (select 1 from kept as k
                  where k.triangle_id = f.triangle_id and k.replicate = f.replicate and k.draw = f.draw)
),

-- each pseudo-diagonal carried through the factors of its own and later lags
paths as (
    select
        o.triangle_id,
        o.replicate,
        o.draw,
        f.dev_factor,
        o.pseudo_diagonal * coalesce(product(f.dev_factor) over (
            partition by o.triangle_id, o.replicate, o.draw, o.dev_lag order by f.dev_lag
            rows between unbounded preceding and 1 preceding
        ), 1) as level_before
    from factors as o
    inner join factors as f
        on  f.triangle_id = o.triangle_id
        and f.replicate   = o.replicate
        and f.draw        = o.draw
        and f.dev_lag    >= o.dev_lag
        and f.dev_factor is not null
    where o.pseudo_diagonal is not null
),

expected as (
    select
        triangle_id,
        replicate,
        draw,
        coalesce(sum(greatest(level_before * dev_factor - level_before, 0)), 0)  as positive_increments,
        coalesce(sum(greatest(level_before - level_before * dev_factor, 0)), 0)  as negative_increments
    from paths
    group by triangle_id, replicate, draw
),

-- every non-degenerate draw, including any with no future increments at all
draws as (
    select distinct d.triangle_id, d.replicate, d.draw,
           coalesce(e.positive_increments, 0) as positive_increments,
           coalesce(e.negative_increments, 0) as negative_increments
    from factors as d
    left join expected as e
        on e.triangle_id = d.triangle_id and e.replicate = d.replicate and e.draw = d.draw
),

shapes as (
    select d.triangle_id, d.replicate, d.draw, b.phi, 'gamma_pos' as stream, d.positive_increments / b.phi as shape
    from draws as d inner join {{ ref('int_bootstrap__books') }} as b on b.triangle_id = d.triangle_id
    where b.phi > 0
    union all
    select d.triangle_id, d.replicate, d.draw, b.phi, 'gamma_neg', d.negative_increments / b.phi
    from draws as d inner join {{ ref('int_bootstrap__books') }} as b on b.triangle_id = d.triangle_id
    where b.phi > 0
),

gammas as (
    select * from {{ gamma_unit_draws('shapes') }}
)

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
