{#
  Exact Gamma(shape, 1) variates for every row of `shapes`, a relation or CTE with
  triangle_id, replicate, draw, stream and shape. Returns one gamma_unit per row, keyed
  by those columns and any in `carry`. A carried column (such as the method) is part of
  the row's key but not of the random key, so two methods that share a stream read the
  same uniforms.
  Marsaglia & Tsang (2000): up to 8 candidates per draw, the first accepted is kept (a
  dbt test fails if none is); shapes below 1 are boosted by one and scaled by
  U^(1/shape). Normal deviates come from Box-Muller. Every uniform is keyed by the
  seed, stream, book, replicate, draw and candidate (preregistration, "Randomness").
#}
{% macro gamma_unit_draws(shapes, carry=[]) %}
{%- set extra -%}{% for c in carry %}, s.{{ c }}{% endfor %}{%- endset -%}
{%- set extra_bare -%}{% for c in carry %}, {{ c }}{% endfor %}{%- endset -%}
{%- set extra_join -%}{% for c in carry %} and a.{{ c }} = s.{{ c }}{% endfor %}{%- endset -%}
{%- set ln_u0 -%}ln(rng_uniform(rng_hash({{ var('bootstrap_seed') }}, s.stream, s.triangle_id, s.replicate, s.draw, 0), 0)){%- endset -%}
(
    with candidates as (
        select
            s.triangle_id, s.replicate, s.draw, s.stream, s.shape{{ extra }},
            a.attempt,
            (case when s.shape >= 1 then s.shape else s.shape + 1 end) - 1.0 / 3 as mt_d,
            rng_hash({{ var('bootstrap_seed') }}, s.stream, s.triangle_id, s.replicate, s.draw, a.attempt) as h
        from {{ shapes }} as s
        cross join range(1, 9) as a(attempt)
        where s.shape > 0
    ),

    -- materialized: each candidate's hash and normal deviate are computed once. Without
    -- it Postgres flattens these CTEs and repeats the hash in every expression that uses
    -- z (13 copies in the plan): at 100 draws int_bootstrap__reserve_draws took 86 s
    -- there instead of 30 s.
    normals as materialized (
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
            triangle_id, replicate, draw, stream{{ extra_bare }},
            arg_min(mt_d * v, attempt)          as gamma_boosted
        from cubed
        where v > 0
          and ln_u < 0.5 * z * z + mt_d - mt_d * v + mt_d * ln(greatest(v, 1e-300))
        group by triangle_id, replicate, draw, stream{{ extra_bare }}
    )

    select
        s.triangle_id, s.replicate, s.draw, s.stream{{ extra }},
        case
            when s.shape = 0 then 0.0
            when s.shape >= 1 then a.gamma_boosted
            -- U^(1/shape) for a shape near 0 can be too small for a double. Postgres
            -- raises an error where exp() or a product rounds to exactly 0 (below about
            -- exp(-745)), while DuckDB returns 0. Where the factor or the product falls
            -- below exp(-744), a few multiples of the smallest subnormal, it is written as 0.
            when a.gamma_boosted > 0
             and ({{ ln_u0 }} / s.shape < -744
                  or ln(a.gamma_boosted) + {{ ln_u0 }} / s.shape < -744) then 0.0
            else a.gamma_boosted * exp({{ ln_u0 }} / s.shape)
        end as gamma_unit
    from {{ shapes }} as s
    left join accepted as a
        on a.triangle_id = s.triangle_id and a.replicate = s.replicate
       and a.draw = s.draw and a.stream = s.stream{{ extra_join }}
)
{% endmacro %}
