-- Chapter 7. What do we still owe on past accidents?
-- Reads: cas_cells
-- Paid chain-ladder with Mack's (1993) standard errors, for every book chain-ladder
-- can run on, from the cells known at 31 December 2007 only.
--   link ratios   each known cell paired with the next lag of the same accident year
--   f_k           volume-weighted development factors, sum(C_k+1) / sum(C_k)
--   sigma^2_k     Mack's variance parameters, the last one extrapolated by his rule
--   CDF           the cumulative factor to ultimate, a product written as exp(sum(ln))
--   Mack MSE      process plus parameter variance per accident year, then the
--                 covariance between years that share the same estimated factors

with known as (
    select triangle_id, accident_year, dev_lag, paid_cumulative
    from cas_cells
    where is_known
),

estimable as (
    -- a complete triangle (55 distinct cells, ten accident years) with positive paid
    select triangle_id
    from known
    group by triangle_id
    having count(*) = 55
       and count(distinct (accident_year, dev_lag)) = 55  -- noqa: ST08, LT06
       and count(distinct accident_year) = 10
       and count(*) filter (where paid_cumulative is null) = 0
       and min(paid_cumulative) > 0
),

cells as (
    select k.* from known as k semi join estimable using (triangle_id)
),

link_ratios as (
    select
        cur.triangle_id,
        cur.dev_lag                                       as from_lag,
        cur.paid_cumulative                               as paid_from,
        nxt.paid_cumulative                               as paid_to,
        nxt.paid_cumulative / cur.paid_cumulative         as link_ratio
    from cells as cur
    inner join cells as nxt
      on cur.triangle_id   = nxt.triangle_id
     and cur.accident_year = nxt.accident_year
     and nxt.dev_lag       = cur.dev_lag + 1
),

factors as (
    select
        triangle_id,
        from_lag,
        sum(paid_to) / sum(paid_from) as dev_factor,
        sum(paid_from)                as weight_sum,   -- Mack's S_k
        count(*)                      as n_links
    from link_ratios
    group by triangle_id, from_lag
),

sigmas as (
    select
        f.triangle_id, f.from_lag, f.dev_factor, f.weight_sum, f.n_links,
        case when f.n_links > 1
             then sum(l.paid_from * (l.link_ratio - f.dev_factor) ^ 2) / (f.n_links - 1)
        end as sigma2_raw
    from factors as f
    inner join link_ratios as l using (triangle_id, from_lag)
    group by f.triangle_id, f.from_lag, f.dev_factor, f.weight_sum, f.n_links
),

development as (
    select
        triangle_id, from_lag, dev_factor, weight_sum,
        -- the last factor rests on one link, so Mack extrapolates its sigma^2:
        -- min(sigma2_{I-2}^2 / sigma2_{I-3}, sigma2_{I-3}, sigma2_{I-2}); LEAST skips NULLs
        coalesce(
            sigma2_raw,
            least(
                lag(sigma2_raw, 1) over w ^ 2 / nullif(lag(sigma2_raw, 2) over w, 0),
                lag(sigma2_raw, 2) over w,
                lag(sigma2_raw, 1) over w
            ),
            0
        ) as sigma2,
        exp(sum(ln(dev_factor)) over (
            partition by triangle_id order by from_lag desc
            rows between unbounded preceding and current row
        )) as cdf_to_ultimate
    from sigmas
    window w as (partition by triangle_id order by from_lag)
),

latest as (  -- the latest known diagonal
    select
        c.triangle_id,
        c.accident_year,
        max(c.dev_lag)                          as latest_lag,
        arg_max(c.paid_cumulative, c.dev_lag)   as paid_to_date
    from cells as c
    group by c.triangle_id, c.accident_year
),

with_cdf as (
    select l.*, coalesce(d.cdf_to_ultimate, 1) as cdf_to_ultimate  -- fully developed: 1
    from latest as l
    left join development as d
      on l.triangle_id = d.triangle_id and l.latest_lag = d.from_lag
),

step_sums as (  -- one term per remaining development step, Mack (1993) theorem 3
    select
        c.triangle_id,
        c.accident_year,
        sum(d.sigma2 / d.dev_factor ^ 2
            * (1 / (c.paid_to_date * c.cdf_to_ultimate / d.cdf_to_ultimate)
               + 1 / d.weight_sum))                           as mse_multiplier,
        sum(2 * d.sigma2 / d.dev_factor ^ 2 / d.weight_sum)   as covariance_weight
    from with_cdf as c
    inner join development as d
      on c.triangle_id = d.triangle_id and c.latest_lag <= d.from_lag
    group by c.triangle_id, c.accident_year
),

by_year as (
    select
        c.triangle_id,
        c.accident_year,
        c.paid_to_date,
        c.paid_to_date * c.cdf_to_ultimate                                     as ultimate,
        (c.paid_to_date * c.cdf_to_ultimate) ^ 2 * coalesce(s.mse_multiplier, 0) as mack_mse,
        coalesce(s.covariance_weight, 0)                                       as covariance_weight
    from with_cdf as c
    left join step_sums as s using (triangle_id, accident_year)
),

with_younger as (
    select
        *,
        coalesce(sum(ultimate) over (
            partition by triangle_id order by accident_year desc
            rows between unbounded preceding and 1 preceding
        ), 0) as younger_ultimate
    from by_year
)

select
    triangle_id,
    sum(paid_to_date)                 as paid_to_date,
    sum(ultimate)                     as ultimate,
    sum(ultimate - paid_to_date)      as reserve,
    sqrt(sum(mack_mse) + sum(ultimate * younger_ultimate * covariance_weight)) as mack_se,
    sqrt(sum(mack_mse) + sum(ultimate * younger_ultimate * covariance_weight))
        / nullif(sum(ultimate - paid_to_date), 0)                             as mack_cv
from with_younger
group by triangle_id
order by triangle_id
