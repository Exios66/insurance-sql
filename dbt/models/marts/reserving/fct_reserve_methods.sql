-- The M3b bootstrap methods' predictive distributions of each book's reserve, one row
-- per method, book and replicate (preregistration/m3b-implementation-notes.md):
-- chain-ladder on the usable draws (cl_usable), Bornhuetter-Ferguson and Cape Cod, and
-- their sensitivities. Also how many candidates were replaced because a refitted factor
-- was <= 0, and how many kept draws have a cumulative factor below 0.5 (a share paid
-- above 2). Estimation only.

with draws as (
    select 'cl_usable' as method, triangle_id, replicate, draw, mean_reserve, reserve
    from {{ ref('int_bootstrap__cl_usable_draws') }}
    union all
    select method, triangle_id, replicate, draw, mean_reserve, reserve
    from {{ ref('int_bootstrap__method_draws') }}
),

candidates as (
    select
        triangle_id, replicate, draw,
        bool_or(is_degenerate)                                           as is_degenerate,
        min(dev_factor)                                                  as min_factor,
        -- the largest share paid at any lag: 1 / the smallest cumulative factor
        max(1 / cdf)                                                     as max_share_paid
    from (
        select *, product(dev_factor) over (
            partition by triangle_id, replicate, draw order by dev_lag desc
            rows between unbounded preceding and current row) as cdf
        from {{ ref('int_bootstrap__draw_factors') }}
    )
    group by triangle_id, replicate, draw
),

usage as (
    select
        u.triangle_id,
        u.replicate,
        max(u.draw)                                                      as last_candidate,
        count(*) filter (where c.max_share_paid > 2)                     as n_share_paid_above_2
    from {{ ref('int_bootstrap__usable_draws') }} as u
    inner join candidates as c
        on c.triangle_id = u.triangle_id and c.replicate = u.replicate and c.draw = u.draw
    group by u.triangle_id, u.replicate
),

replaced as (
    select
        s.triangle_id, s.replicate,
        count(*) filter (where c.is_degenerate)                          as n_degenerate,
        count(*) filter (where not c.is_degenerate and c.min_factor <= 0) as n_nonpositive_factor
    from usage as s
    inner join candidates as c
        on c.triangle_id = s.triangle_id and c.replicate = s.replicate and c.draw <= s.last_candidate
    group by s.triangle_id, s.replicate
)

select
    d.method,
    d.triangle_id,
    d.replicate,
    count(*)                                                             as n_draws,
    any_value(s.last_candidate)                                          as last_candidate,
    any_value(r.n_degenerate)                                            as n_degenerate,
    any_value(r.n_nonpositive_factor)                                    as n_nonpositive_factor,
    any_value(s.n_share_paid_above_2)                                    as n_share_paid_above_2,
    avg(d.mean_reserve)                                                  as mean_parameter_reserve,
    avg(d.reserve)                                                       as mean_reserve,
    stddev_samp(d.reserve)                                               as sd_reserve,
    quantile_cont(d.reserve, 0.025)                                      as reserve_p02_5,
    quantile_cont(d.reserve, 0.25)                                       as reserve_p25,
    quantile_cont(d.reserve, 0.5)                                        as reserve_p50,
    quantile_cont(d.reserve, 0.75)                                       as reserve_p75,
    quantile_cont(d.reserve, 0.975)                                      as reserve_p97_5
from draws as d
inner join usage as s on s.triangle_id = d.triangle_id and s.replicate = d.replicate
inner join replaced as r on r.triangle_id = d.triangle_id and r.replicate = d.replicate
group by d.method, d.triangle_id, d.replicate
