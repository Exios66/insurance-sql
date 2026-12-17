-- One row per book, replicate and kept draw: the reserve the draw predicts.
--   1. Each accident year is projected from its pseudo-diagonal with the draw's factors.
--   2. Process variance: under the ODP model an increment with mean m is phi times a
--      Poisson-like variable of mean m / phi. Gammas with a common scale add, so the
--      positive expected increments become one Gamma(sum m+ / phi, scale phi) and the
--      negative ones another, and the reserve is their difference.
-- Gamma variates use Marsaglia & Tsang (2000): up to 8 candidates per draw, the first
-- accepted is kept (a test fails if none is); shapes below 1 are boosted by one and
-- scaled by U^(1/shape). Normal deviates come from Box-Muller.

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
    semi join kept as k
        on k.triangle_id = f.triangle_id and k.replicate = f.replicate and k.draw = f.draw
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

candidates as (
    select
        s.*,
        a.attempt,
        (case when s.shape >= 1 then s.shape else s.shape + 1 end) - 1.0 / 3 as mt_d,
        rng_hash({{ var('bootstrap_seed') }}, s.stream, s.triangle_id, s.replicate, s.draw, a.attempt) as h
    from shapes as s
    cross join range(1, 9) as a(attempt)
    where s.shape > 0
),

normals as (
    select
        *,
        sqrt(-2 * ln(rng_uniform(h, 0))) * cos(2 * pi() * rng_uniform(h, 1)) as z,
        ln(rng_uniform(h, 2))                                                as ln_u
    from candidates
),

cubed as (
    select *, (1 + z / sqrt(9 * mt_d)) ^ 3 as v from normals
),

accepted as (
    select
        triangle_id, replicate, draw, stream,
        any_value(shape)                    as shape,
        arg_min(mt_d * v, attempt)          as gamma_boosted
    from cubed
    where v > 0
      and ln_u < 0.5 * z * z + mt_d - mt_d * v + mt_d * ln(greatest(v, 1e-300))
    group by triangle_id, replicate, draw, stream
),

gammas as (
    select
        s.triangle_id, s.replicate, s.draw, s.stream, s.phi,
        case
            when s.shape = 0 then 0.0
            when s.shape >= 1 then a.gamma_boosted
            else a.gamma_boosted * exp(ln(rng_uniform(rng_hash(
                {{ var('bootstrap_seed') }}, s.stream, s.triangle_id, s.replicate, s.draw, 0), 0)) / s.shape)
        end as gamma_unit
    from shapes as s
    left join accepted as a
        on a.triangle_id = s.triangle_id and a.replicate = s.replicate
       and a.draw = s.draw and a.stream = s.stream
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
