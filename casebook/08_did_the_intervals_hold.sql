-- Chapter 8. Did the reserve intervals mean what they said?
-- Reads: reserve_estimate, cas_cells
-- Chapter 7's estimates, made at 31 December 2007, joined to what was actually paid by
-- the tenth year of development. Each estimate and its Mack standard error become a
-- lognormal predictive distribution (method of moments), and the probability integral
-- transform (PIT) says where the outcome landed in it: calibrated intervals give PIT
-- values spread evenly over 0 to 1. The normal CDF has no built-in in DuckDB, so it is
-- written as SQL macros. Coverage by line, with an all-lines row from ROLLUP.

-- erf by Abramowitz & Stegun 7.1.26 (absolute error under 1.5e-7)
create or replace temp macro erf_approx(x) as (
    sign(x) * (1 - (
        (((((1.061405429 * (1 / (1 + 0.3275911 * abs(x)))
            - 1.453152027) * (1 / (1 + 0.3275911 * abs(x)))
            + 1.421413741) * (1 / (1 + 0.3275911 * abs(x)))
            - 0.284496736) * (1 / (1 + 0.3275911 * abs(x)))
            + 0.254829592) * (1 / (1 + 0.3275911 * abs(x))))
        * exp(-x * x)))
);

create or replace temp macro norm_cdf(z) as 0.5 * (1 + erf_approx(z / sqrt(2)));

-- P(X <= x) for a lognormal with this mean and standard deviation
create or replace temp macro lognorm_cdf(x, mean, sd) as
    case when x <= 0 then 0.0
         else norm_cdf(
             (ln(x) - (ln(mean) - 0.5 * ln(1 + (sd / mean) ^ 2)))
             / sqrt(ln(1 + (sd / mean) ^ 2)))
    end;

with outcomes as (
    select
        triangle_id,
        any_value(lob)                                                  as lob,
        sum(paid_cumulative) filter (where dev_lag = 10)                as actual_ultimate,
        -- SUM skips NULLs, so a missing outcome would silently shrink the actual
        count(paid_cumulative) filter (where dev_lag = 10) = 10         as has_complete_outcome,
        sum(premium_net) filter (where dev_lag = 1)                     as premium_net_total,
        -- the premium rule, on the cells known at the valuation date
        count(*) filter (where is_known and premium_net is null) = 0
            and min(premium_net) filter (where is_known) > 0            as rule_positive_premium
    from cas_cells
    group by triangle_id
),

scored as (
    select
        o.lob,
        e.reserve                                                       as estimated_reserve,
        o.actual_ultimate - e.paid_to_date                              as actual_reserve,
        e.mack_se,
        e.mack_cv,
        (e.reserve - (o.actual_ultimate - e.paid_to_date)) / o.premium_net_total
                                                                        as error_pct_of_premium,
        (e.reserve - (o.actual_ultimate - e.paid_to_date)) / e.reserve  as error_pct_of_reserve,
        lognorm_cdf(o.actual_ultimate - e.paid_to_date, e.reserve, e.mack_se) as pit
    from reserve_estimate as e
    inner join outcomes as o using (triangle_id)
    where o.rule_positive_premium
      and o.has_complete_outcome
      and e.reserve > 0
      and e.mack_se > 0
)

select
    coalesce(lob, 'all')                                            as lob,
    count(*)                                                        as triangles,
    avg(case when pit between 0.025 and 0.975 then 1.0 else 0 end)  as coverage_95,
    avg(case when pit between 0.25  and 0.75  then 1.0 else 0 end)  as coverage_50,
    avg(case when pit > 0.975 then 1.0 else 0 end)                  as share_above_95,
    avg(case when pit < 0.025 then 1.0 else 0 end)                  as share_below_95,
    median(error_pct_of_premium)                                    as median_error_pct_of_premium,
    median(error_pct_of_reserve)                                    as median_error_pct_of_reserve,
    median(mack_cv)                                                 as median_mack_cv
from scored
group by rollup(lob)
order by grouping(lob), lob
