-- Volume-weighted chain-ladder development factors f_k, and Mack's variance
-- parameters sigma^2_k, one row per triangle x development lag k (k -> k+1).

with factors as (
    select
        triangle_id,
        from_lag,
        sum(paid_to) / sum(paid_from)   as dev_factor,
        sum(paid_from)                  as weight_sum,   -- Mack's S_k
        count(*)                        as n_links
    from {{ ref('int_reserving__link_ratios') }}
    group by triangle_id, from_lag
),

sigmas as (
    select
        f.triangle_id,
        f.from_lag,
        f.dev_factor,
        f.weight_sum,
        f.n_links,
        case
            when f.n_links > 1
                then sum(l.paid_from * (l.link_ratio - f.dev_factor) ^ 2) / (f.n_links - 1)
        end as sigma2_raw
    from factors as f
    inner join {{ ref('int_reserving__link_ratios') }} as l
        on l.triangle_id = f.triangle_id and l.from_lag = f.from_lag
    group by f.triangle_id, f.from_lag, f.dev_factor, f.weight_sum, f.n_links
),

-- The last factor rests on a single link, so sigma^2 cannot be estimated from data.
-- Mack (1993) extrapolates: sigma2_{I-1} = min(sigma2_{I-2}^2 / sigma2_{I-3},
-- sigma2_{I-3}, sigma2_{I-2}). LEAST skips nulls, as the rule intends.
filled as (
    select
        *,
        coalesce(
            sigma2_raw,
            least(
                lag(sigma2_raw, 1) over w ^ 2 / nullif(lag(sigma2_raw, 2) over w, 0),
                lag(sigma2_raw, 2) over w,
                lag(sigma2_raw, 1) over w
            ),
            0
        ) as sigma2
    from sigmas
    window w as (partition by triangle_id order by from_lag)
)

select
    triangle_id,
    from_lag,
    dev_factor,
    weight_sum,
    n_links,
    sigma2,
    sigma2_raw is null as is_sigma2_extrapolated,
    -- Cumulative development factor to ultimate: the product of f_j for j >= k,
    -- written as exp(sum(ln)) so it also runs on engines without a PRODUCT aggregate.
    exp(sum(ln(dev_factor)) over (
        partition by triangle_id order by from_lag desc
        rows between unbounded preceding and current row
    )) as cdf_to_ultimate
from filled
