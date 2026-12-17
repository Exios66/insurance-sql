-- Process variance for an over-dispersed Poisson projection, shared by every bootstrap
-- method. Emits CTEs (shapes ... gammas); the caller selects from `gammas`.
--
-- `source` is a CTE with the `keys` columns (which include triangle_id, replicate and
-- draw), positive_increments, negative_increments, phi, and the names of the two random
-- streams, pos_stream and neg_stream. Each draw's reserve is phi * (G+ - G-), with
--   G+ ~ Gamma(sum of positive expected increments / phi) and
--   G- ~ Gamma(sum of |negative expected increments| / phi), both of unit scale.
-- Gamma variates use Marsaglia & Tsang (2000): up to 8 candidates per draw, the first
-- accepted is kept (a test fails if none is); shapes below 1 are boosted by one and
-- scaled by U^(1/shape). Normal deviates come from Box-Muller. The random key is
-- seed|stream|triangle_id|replicate|draw|attempt, so two methods that share a stream
-- share their uniforms.

{% macro odp_gammas(source, keys) %}
{%- set k = keys | join(', ') -%}
{%- set on_keys -%}
    {%- for c in keys %}{% if not loop.first %} and {% endif %}a.{{ c }} = s.{{ c }}{% endfor %} and a.stream = s.stream
{%- endset -%}
shapes as (
    select {{ k }}, phi, pos_stream as stream, positive_increments / phi as shape
    from {{ source }}
    where phi > 0
    union all
    select {{ k }}, phi, neg_stream, negative_increments / phi
    from {{ source }}
    where phi > 0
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
        {{ k }}, stream,
        any_value(shape)                    as shape,
        arg_min(mt_d * v, attempt)          as gamma_boosted
    from cubed
    where v > 0
      and ln_u < 0.5 * z * z + mt_d - mt_d * v + mt_d * ln(greatest(v, 1e-300))
    group by {{ k }}, stream
),

gammas as (
    select
        {% for c in keys %}s.{{ c }}, {% endfor %}s.stream, s.phi,
        case
            when s.shape = 0 then 0.0
            when s.shape >= 1 then a.gamma_boosted
            else a.gamma_boosted * exp(ln(rng_uniform(rng_hash(
                {{ var('bootstrap_seed') }}, s.stream, s.triangle_id, s.replicate, s.draw, 0), 0)) / s.shape)
        end as gamma_unit
    from shapes as s
    left join accepted as a
        on {{ on_keys }}
)
{% endmacro %}


-- The chain-ladder projection of each draw in `kept` (triangle_id, replicate, draw):
-- each accident year's pseudo-diagonal carried through the draw's factors to lag 10.
-- Emits CTEs factors, paths, expected and draws; `draws` has one row per kept draw with
-- its positive and negative expected future increments.
{% macro odp_cl_projection(kept) %}
factors as (
    select f.*
    from {{ ref('int_bootstrap__draw_factors') }} as f
    semi join {{ kept }} as k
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
)
{% endmacro %}
