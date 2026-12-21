-- The bootstrap's pseudo-triangles, kept only as what the projection needs: one row
-- per book, replicate, draw and development lag, with the refitted factor from that
-- lag to the next and the pseudo-diagonal of the accident year whose latest known lag
-- it is (int_bootstrap__books checks there is exactly one such year).
--
-- Each known cell with a residual draws one from its book's pool, with replacement:
--   pseudo increment = fitted + residual * sqrt(|fitted|)
-- and the cumulated pseudo-data are refitted with volume-weighted factors.

with draws as (
    select r.replicate, d.draw
    from range(1, {{ var('bootstrap_replicates') }} + 1) as r(replicate)
    -- candidate draws: a degenerate one is replaced by the next (int_bootstrap__reserve_draws)
    cross join range(1, {{ var('bootstrap_candidate_draws_per_draw') }} * {{ var('bootstrap_draws') }} + 1) as d(draw)
),

pool_sizes as (
    select distinct triangle_id, pool_size from {{ ref('int_bootstrap__residual_pool') }}
),

picks as (
    select
        f.triangle_id,
        d.replicate,
        d.draw,
        f.accident_year,
        f.dev_lag,
        f.latest_lag,
        f.fitted_incremental,
        f.residual,
        case when f.residual is not null and s.pool_size > 0 then
            floor(rng_uniform(rng_hash(
                {{ var('bootstrap_seed') }}, 'resid', f.triangle_id, d.replicate, d.draw,
                f.accident_year || '.' || f.dev_lag), 0) * s.pool_size)::integer
        end as pool_index
    from {{ ref('int_bootstrap__fit') }} as f
    left join pool_sizes as s on f.triangle_id = s.triangle_id
    cross join draws as d
),

pseudo as (
    select
        k.triangle_id, k.replicate, k.draw, k.accident_year, k.dev_lag, k.latest_lag,
        case
            when k.residual is null then 0                       -- expected to pay nothing
            else k.fitted_incremental + coalesce(p.residual * sqrt(abs(k.fitted_incremental)), 0)
        end                                                      as pseudo_incremental
    from picks as k
    left join {{ ref('int_bootstrap__residual_pool') }} as p
        on k.triangle_id = p.triangle_id and k.pool_index = p.pool_index
),

cumulative as (
    select
        *,
        sum(pseudo_incremental) over w_to_here                          as pseudo_cumulative,
        lead(pseudo_incremental) over w                                 as next_incremental
    from pseudo
    window
        w as (partition by triangle_id, replicate, draw, accident_year order by dev_lag),
        w_to_here as (partition by triangle_id, replicate, draw, accident_year order by dev_lag
                      rows between unbounded preceding and current row)
),

by_lag as (
    select
        triangle_id,
        replicate,
        draw,
        dev_lag,
        sum(pseudo_cumulative + next_incremental) filter (where next_incremental is not null) as factor_numerator,
        sum(pseudo_cumulative) filter (where next_incremental is not null)                     as factor_denominator,
        sum(pseudo_cumulative) filter (where dev_lag = latest_lag)                             as pseudo_diagonal
    from cumulative
    group by triangle_id, replicate, draw, dev_lag
)

select
    triangle_id,
    replicate,
    draw,
    dev_lag,
    case when factor_denominator > 0 then factor_numerator / factor_denominator end as dev_factor,
    factor_denominator,
    pseudo_diagonal,
    -- a factor whose denominator is not positive is undefined: the whole draw is dropped
    bool_or(factor_denominator <= 0) over (partition by triangle_id, replicate, draw) as is_degenerate
from by_lag
