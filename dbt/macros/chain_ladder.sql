{#
  Chain-ladder with Mack (1993) standard errors, written once and run on two measures:
  paid losses (the headline, checked against Mack's paper and the chainladder package)
  and reported incurred losses (a separate scoreboard). `measure` names the columns:
  the cells relation holds <measure>_cumulative, and the outputs carry <measure>_from,
  <measure>_to and <measure>_to_date, so the paid models keep their column names.
#}

{# Each known cell paired with the next development lag of the same accident year. #}
{% macro chain_ladder_link_ratios(cells, measure) %}
select
    cur.triangle_id,
    cur.accident_year,
    cur.dev_lag                                                     as from_lag,
    cur.{{ measure }}_cumulative                                    as {{ measure }}_from,
    nxt.{{ measure }}_cumulative                                    as {{ measure }}_to,
    nxt.{{ measure }}_cumulative / cur.{{ measure }}_cumulative     as link_ratio
from {{ cells }} as cur
inner join {{ cells }} as nxt
    on  nxt.triangle_id   = cur.triangle_id
    and nxt.accident_year = cur.accident_year
    and nxt.dev_lag       = cur.dev_lag + 1
{% endmacro %}


{# Volume-weighted development factors f_k and Mack's variance parameters sigma^2_k,
   one row per triangle x development lag k (k -> k+1). #}
{% macro chain_ladder_development_factors(link_ratios, measure) %}
with factors as (
    select
        triangle_id,
        from_lag,
        sum({{ measure }}_to) / sum({{ measure }}_from)   as dev_factor,
        sum({{ measure }}_from)                         as weight_sum,   -- Mack's S_k
        count(*)                                        as n_links
    from {{ link_ratios }}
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
                then sum(l.{{ measure }}_from * (l.link_ratio - f.dev_factor) ^ 2) / (f.n_links - 1)
        end as sigma2_raw
    from factors as f
    inner join {{ link_ratios }} as l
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
{% endmacro %}


{# Ultimate, reserve and Mack (1993) standard error per triangle and accident year. #}
{% macro chain_ladder_reserve_by_accident_year(cells, factors, measure) %}
with factors as (
    select * from {{ factors }}
),

latest as (  -- the latest known diagonal
    select
        triangle_id,
        any_value(triangle_source)                          as triangle_source,
        accident_year,
        max(dev_lag)                                        as latest_lag,
        arg_max({{ measure }}_cumulative, dev_lag)          as {{ measure }}_to_date
    from {{ cells }}
    group by triangle_id, accident_year
),

with_cdf as (
    select
        l.*,
        coalesce(f.cdf_to_ultimate, 1)          as cdf_to_ultimate   -- fully developed: 1
    from latest as l
    left join factors as f
        on f.triangle_id = l.triangle_id and f.from_lag = l.latest_lag
),

future_steps as (  -- one row per accident year per remaining development step
    select
        c.triangle_id,
        c.accident_year,
        c.{{ measure }}_to_date * c.cdf_to_ultimate / f.cdf_to_ultimate  as projected,  -- C-hat at step k
        f.dev_factor,
        f.weight_sum,
        f.sigma2
    from with_cdf as c
    inner join factors as f
        on f.triangle_id = c.triangle_id and f.from_lag >= c.latest_lag
),

step_sums as (
    select
        triangle_id,
        accident_year,
        -- process variance + parameter (estimation) variance, Mack (1993) theorem 3
        sum(sigma2 / dev_factor ^ 2 * (1 / projected + 1 / weight_sum))     as mse_multiplier,
        -- this year's share of the covariance between years that use the same factors
        sum(2 * sigma2 / dev_factor ^ 2 / weight_sum)                        as covariance_weight
    from future_steps
    group by triangle_id, accident_year
)

select
    c.triangle_id,
    c.triangle_source,
    c.accident_year,
    c.latest_lag,
    c.{{ measure }}_to_date,
    c.cdf_to_ultimate,
    c.{{ measure }}_to_date * c.cdf_to_ultimate                                       as ultimate,
    c.{{ measure }}_to_date * c.cdf_to_ultimate - c.{{ measure }}_to_date             as reserve,
    (c.{{ measure }}_to_date * c.cdf_to_ultimate) ^ 2 * coalesce(s.mse_multiplier, 0) as mack_mse,
    sqrt((c.{{ measure }}_to_date * c.cdf_to_ultimate) ^ 2 * coalesce(s.mse_multiplier, 0)) as mack_se,
    coalesce(s.covariance_weight, 0)                                                  as covariance_weight
from with_cdf as c
left join step_sums as s
    on s.triangle_id = c.triangle_id and s.accident_year = c.accident_year
{% endmacro %}


{# Triangle totals. Accident years share estimated factors, so their errors are
   correlated; Mack's total MSE adds, for each year i,
     ultimate_i * (sum of ultimates of younger years) * covariance_weight_i. #}
{% macro chain_ladder_reserve_totals(by_year, measure) %}
with by_year as (
    select
        *,
        coalesce(sum(ultimate) over (
            partition by triangle_id order by accident_year desc
            rows between unbounded preceding and 1 preceding
        ), 0) as younger_ultimate
    from {{ by_year }}
),

totals as (
    select
        triangle_id,
        any_value(triangle_source)                                   as triangle_source,
        count(*)                                                     as n_accident_years,
        sum({{ measure }}_to_date)                                   as {{ measure }}_to_date,
        sum(ultimate)                                                as ultimate,
        sum(reserve)                                                 as reserve,
        sqrt(sum(mack_mse) + sum(ultimate * younger_ultimate * covariance_weight)) as mack_se
    from by_year
    group by triangle_id
)

select
    *,
    mack_se / nullif(reserve, 0) as mack_cv
from totals
{% endmacro %}
