-- Every method's interval for every scored book, scored against the same outcome: paid
-- at lag 10 minus paid to date. One row per book, method and bootstrap replicate.
-- The methods and the scoring rule are fixed in preregistration/m3-method-comparison.md.
--   paid_cl_mack         chain-ladder with Mack's standard error, lognormal interval
--   paid_cl_odp          chain-ladder with the ODP bootstrap's predictive distribution
--   paid_cl_odp_shifted  the same draws shifted so their mean is the chain-ladder
--                        reserve (a sensitivity: separates width from the drift in mean)
--   paid_bf_odp, paid_cc_odp  Bornhuetter-Ferguson and Cape Cod on the same draws (M3b),
--                        with their sensitivities paid_bf_odp_line_lr and paid_cc_odp_decay1

with scored as (
    select *
    from {{ ref('fct_reserve_backtest') }}
    where is_scored
),

mack as (
    select
        s.triangle_id,
        'paid_cl_mack'                                                    as method,
        1                                                                 as replicate,
        exp(ln(s.estimated_reserve) - 0.5 * ln(1 + s.mack_cv ^ 2)
            - 1.959963985 * sqrt(ln(1 + s.mack_cv ^ 2)))                  as lower_95,
        exp(ln(s.estimated_reserve) - 0.5 * ln(1 + s.mack_cv ^ 2)
            + 1.959963985 * sqrt(ln(1 + s.mack_cv ^ 2)))                  as upper_95,
        exp(ln(s.estimated_reserve) - 0.5 * ln(1 + s.mack_cv ^ 2)
            - 0.674489750 * sqrt(ln(1 + s.mack_cv ^ 2)))                  as lower_50,
        exp(ln(s.estimated_reserve) - 0.5 * ln(1 + s.mack_cv ^ 2)
            + 0.674489750 * sqrt(ln(1 + s.mack_cv ^ 2)))                  as upper_50,
        s.pit
    from scored as s
),

-- each kept draw, raw and shifted onto the chain-ladder reserve
draws as (
    select
        d.triangle_id, d.replicate, 'paid_cl_odp' as method, d.reserve
    from {{ ref('int_bootstrap__reserve_draws') }} as d
    where exists (select 1 from scored as s where s.triangle_id = d.triangle_id)
    union all
    select
        d.triangle_id, d.replicate, 'paid_cl_odp_shifted', d.reserve + s.estimated_reserve - o.mean_reserve
    from {{ ref('int_bootstrap__reserve_draws') }} as d
    inner join scored as s on d.triangle_id = s.triangle_id
    inner join {{ ref('fct_reserve_odp') }} as o
        on d.triangle_id = o.triangle_id and d.replicate = o.replicate
    where d.replicate = 1
    union all
    select
        d.triangle_id, d.replicate, d.method, d.reserve
    from {{ ref('fct_method_reserve_draws') }} as d
    where exists (select 1 from scored as s where s.triangle_id = d.triangle_id)
),

odp as (
    select
        d.triangle_id,
        d.method,
        d.replicate,
        quantile_cont(d.reserve, 0.025)                         as lower_95,
        quantile_cont(d.reserve, 0.975)                         as upper_95,
        quantile_cont(d.reserve, 0.25)                          as lower_50,
        quantile_cont(d.reserve, 0.75)                          as upper_50,
        -- share of the predictive distribution at or below the outcome
        avg(case when d.reserve <= s.actual_reserve then 1.0 else 0 end) as pit
    from draws as d
    inner join scored as s on d.triangle_id = s.triangle_id
    group by d.triangle_id, d.method, d.replicate
),

methods as (
    select * from mack
    union all
    select * from odp
)

select
    m.triangle_id,
    s.company_code,
    s.lob,
    m.method,
    m.replicate,
    s.premium_net_total,
    s.estimated_reserve,
    s.actual_reserve,
    m.lower_95,
    m.upper_95,
    m.lower_50,
    m.upper_50,
    m.pit,
    s.actual_reserve between m.lower_95 and m.upper_95                 as covered_95,
    s.actual_reserve between m.lower_50 and m.upper_50                 as covered_50,
    s.actual_reserve > m.upper_95                                      as above_95,
    s.actual_reserve < m.lower_95                                      as below_95,
    -- in money; divided by premium where methods are compared
    interval_score(m.lower_95, m.upper_95, s.actual_reserve, 0.05)     as interval_score_95,
    interval_score(m.lower_50, m.upper_50, s.actual_reserve, 0.5)      as interval_score_50
from methods as m
inner join scored as s on m.triangle_id = s.triangle_id
