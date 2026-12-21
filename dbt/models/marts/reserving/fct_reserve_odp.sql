-- The ODP bootstrap's predictive distribution of each book's reserve, one row per book
-- and replicate. Replicate 1 is the one scored; replicate 2 repeats it with independent
-- random numbers, to measure Monte Carlo error. Estimation only: no outcome is read.
-- A candidate draw whose refitted factor is undefined (a denominator <= 0) is
-- degenerate and replaced by the next candidate, so the distribution is conditional on
-- pseudo-data whose factors exist; how often that happened is reported per book.

with candidates as (
    select triangle_id, replicate, count(distinct draw) as n_candidates
    from {{ ref('int_bootstrap__draw_factors') }}
    group by triangle_id, replicate
),

summary as (
    select
        triangle_id,
        replicate,
        count(*)                                              as n_draws,
        -- the last candidate used: degenerate share among the candidates examined
        max(draw)                                             as last_candidate,
        avg(mean_reserve)                                     as mean_parameter_reserve,
        stddev_samp(mean_reserve)                             as sd_parameter_reserve,
        avg(reserve)                                          as mean_reserve,
        stddev_samp(reserve)                                  as sd_reserve,
        quantile_cont(reserve, 0.025)                         as reserve_p02_5,
        quantile_cont(reserve, 0.25)                          as reserve_p25,
        quantile_cont(reserve, 0.5)                           as reserve_p50,
        quantile_cont(reserve, 0.75)                          as reserve_p75,
        quantile_cont(reserve, 0.975)                         as reserve_p97_5
    from {{ ref('int_bootstrap__reserve_draws') }}
    group by triangle_id, replicate
)

select
    c.triangle_id,
    c.replicate,
    s.n_draws,
    c.n_candidates,
    -- degenerate candidates among those used, i.e. draws that had to be replaced;
    -- spare candidates after the last kept draw are never examined
    s.last_candidate - s.n_draws                              as n_degenerate,
    -- the cast keeps the division real on Postgres, where integer / integer truncates
    cast(s.last_candidate - s.n_draws as double precision) / s.last_candidate as degenerate_share,
    s.mean_parameter_reserve,
    s.sd_parameter_reserve,
    s.mean_reserve,
    s.sd_reserve,
    s.reserve_p02_5,
    s.reserve_p25,
    s.reserve_p50,
    s.reserve_p75,
    s.reserve_p97_5,
    b.phi,
    b.n_residuals,
    b.n_parameters
from candidates as c
left join summary as s on s.triangle_id = c.triangle_id and s.replicate = c.replicate
inner join {{ ref('int_bootstrap__books') }} as b on b.triangle_id = c.triangle_id
