-- Bornhuetter-Ferguson and Cape Cod draws, one row per method, book, replicate and kept
-- draw (preregistration, M3b and Amendment 1). Each reuses CL-ODP's kept draw: the
-- same pseudo-triangle, refitted factors and pseudo-diagonals, so every contrast with
-- CL-ODP is paired draw by draw. Estimation only: no outcome is read.
--   paid_bf_odp          BF: U_i = P_i * ELR_i * exp(sigma * z), one z per book and draw
--   paid_bf_odp_line_lr  BF with one line loss ratio for every accident year (replicate 1)
--   paid_cc_odp          Cape Cod, decay 0.75, loss ratio re-estimated in each draw
--   paid_cc_odp_decay1   Cape Cod, decay 1 (replicate 1)
-- In a draw, s_k = 1 / CDF*_k is the share of paid by lag 10 that lag k has reached.
-- Accident year i, last known at lag L_i, still pays U_i * (s_{k+1} - s_k) at each step
-- k >= L_i, so its mean reserve is U_i * (1 - s_{L_i}). Process variance is added as for
-- CL-ODP: the positive and negative expected increments each become one gamma, with
-- the book's phi, from the method's own streams (bf_gamma_*, cc_gamma_*).

with books as (
    select distinct triangle_id from {{ ref('fct_reserve_apriori') }}
),

factors as (
    select f.triangle_id, f.replicate, f.draw, f.dev_lag, f.dev_factor, f.pseudo_diagonal
    from {{ ref('int_bootstrap__draw_factors') }} as f
    where exists (select 1 from books as b where b.triangle_id = f.triangle_id)
    -- CL-ODP's kept draws: the first bootstrap_draws non-degenerate candidates
      and exists (select 1 from {{ ref('int_bootstrap__reserve_draws') }} as k
                  where k.triangle_id = f.triangle_id and k.replicate = f.replicate and k.draw = f.draw)
),

developed as (
    select
        *,
        -- 1 / CDF* to lag 10; the factor at lag 10 is NULL (no next lag), so its share is 1
        1 / coalesce(product(dev_factor) over (
            partition by triangle_id, replicate, draw order by dev_lag desc
            rows between unbounded preceding and current row), 1)          as share_developed
    from factors
),

steps as (
    select
        *,
        lead(share_developed) over (
            partition by triangle_id, replicate, draw order by dev_lag)     - share_developed as step_share
    from developed
),

-- the rising and falling parts of the pattern still to come after each lag
remaining as (
    select
        *,
        coalesce(sum(greatest(step_share, 0)) over w, 0)                    as rising_share,
        coalesce(sum(greatest(-step_share, 0)) over w, 0)                   as falling_share
    from steps
    window w as (partition by triangle_id, replicate, draw order by dev_lag desc
                 rows between unbounded preceding and current row)
),

-- each accident year in each draw, at its latest known lag
years as (
    select
        r.triangle_id, r.replicate, r.draw, a.accident_year, a.premium,
        a.apriori_loss_ratio, a.line_loss_ratio, a.apriori_sigma,
        r.pseudo_diagonal, r.share_developed, r.rising_share, r.falling_share
    from remaining as r
    inner join {{ ref('fct_reserve_apriori') }} as a
        on r.triangle_id = a.triangle_id and r.dev_lag = a.latest_lag
),

-- one standard normal per book and draw, shared by every accident year. The hash is
-- taken once per draw and materialized: Postgres would otherwise flatten the CTE and
-- repeat it in both uniforms, for every accident year.
apriori_h as materialized (
    select triangle_id, replicate, draw,
           rng_hash({{ var('bootstrap_seed') }}, 'bf_apriori', triangle_id, replicate, draw, 0) as h
    from (select distinct triangle_id, replicate, draw from years) as d
),

apriori_z as (
    select triangle_id, replicate, draw,
           sqrt(-2 * ln(rng_uniform(h, 0))) * cos(2 * pi() * rng_uniform(h, 1)) as z
    from apriori_h
),

-- Cape Cod's loss ratio, re-estimated in each draw from its pseudo-diagonals and factors
cape_cod as (
    select
        i.triangle_id, i.replicate, i.draw, i.accident_year,
        sum(0.75 ^ abs(i.accident_year - j.accident_year) * j.pseudo_diagonal)
            / sum(0.75 ^ abs(i.accident_year - j.accident_year) * j.premium * j.share_developed) as cc_loss_ratio,
        sum(j.pseudo_diagonal) / sum(j.premium * j.share_developed)                             as cc_loss_ratio_decay1
    from years as i
    inner join years as j
        on i.triangle_id = j.triangle_id and i.replicate = j.replicate and i.draw = j.draw
    group by i.triangle_id, i.replicate, i.draw, i.accident_year
),

-- U_i, the expected amount to develop to lag 10, for each method
exposures as (
    select 'paid_bf_odp' as method, 'bf' as streams, y.*,
           y.premium * y.apriori_loss_ratio * exp(y.apriori_sigma * z.z) as expected_ultimate
    from years as y inner join apriori_z as z using (triangle_id, replicate, draw)
    union all
    select 'paid_bf_odp_line_lr', 'bf', y.*,
           y.premium * y.line_loss_ratio * exp(y.apriori_sigma * z.z)
    from years as y inner join apriori_z as z using (triangle_id, replicate, draw)
    where y.replicate = 1
    union all
    select 'paid_cc_odp', 'cc', y.*, y.premium * c.cc_loss_ratio
    from years as y inner join cape_cod as c using (triangle_id, replicate, draw, accident_year)
    union all
    select 'paid_cc_odp_decay1', 'cc', y.*, y.premium * c.cc_loss_ratio_decay1
    from years as y inner join cape_cod as c using (triangle_id, replicate, draw, accident_year)
    where y.replicate = 1
),

expected as (
    select
        method, any_value(streams) as streams, triangle_id, replicate, draw,
        sum(expected_ultimate * (1 - share_developed))                               as mean_reserve,
        sum(greatest(expected_ultimate, 0) * rising_share
            + greatest(-expected_ultimate, 0) * falling_share)                       as positive_increments,
        sum(greatest(expected_ultimate, 0) * falling_share
            + greatest(-expected_ultimate, 0) * rising_share)                        as negative_increments
    from exposures
    group by method, triangle_id, replicate, draw
),

shapes as (
    select e.method, e.triangle_id, e.replicate, e.draw, b.phi,
           e.streams || '_gamma_pos' as stream, e.positive_increments / b.phi as shape
    from expected as e inner join {{ ref('int_bootstrap__books') }} as b on e.triangle_id = b.triangle_id
    where b.phi > 0
    union all
    select e.method, e.triangle_id, e.replicate, e.draw, b.phi,
           e.streams || '_gamma_neg', e.negative_increments / b.phi
    from expected as e inner join {{ ref('int_bootstrap__books') }} as b on e.triangle_id = b.triangle_id
    where b.phi > 0
),

gammas as (
    select * from {{ gamma_unit_draws('shapes', carry=['method']) }}
)

select
    e.method,
    e.triangle_id,
    e.replicate,
    e.draw,
    e.mean_reserve,
    e.positive_increments,
    e.negative_increments,
    case
        when b.phi > 0 then b.phi * (gp.gamma_unit - gn.gamma_unit)
        else e.mean_reserve
    end                                                              as reserve
from expected as e
inner join {{ ref('int_bootstrap__books') }} as b on e.triangle_id = b.triangle_id
left join gammas as gp
    on e.method = gp.method and e.triangle_id = gp.triangle_id and e.replicate = gp.replicate
   and e.draw = gp.draw and gp.stream = e.streams || '_gamma_pos'
left join gammas as gn
    on e.method = gn.method and e.triangle_id = gn.triangle_id and e.replicate = gn.replicate
   and e.draw = gn.draw and gn.stream = e.streams || '_gamma_neg'
