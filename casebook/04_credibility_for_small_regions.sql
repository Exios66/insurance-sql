-- Chapter 4. How much should a small region trust its own experience?
-- Reads: pricing_policies
-- Buhlmann-Straub credibility, every variance component estimated in SQL from the
-- training sample. Each region i is a risk class; each policy j in it is one
-- observation X_ij = claims / exposure, with weight w_ij = exposure.
--
--   s2   expected process variance (within regions):
--        sum_ij w_ij (X_ij - Xbar_i)^2 / sum_i (n_i - 1)
--   tau2 variance of the regions' true frequencies (between regions):
--        (sum_i w_i (Xbar_i - Xbar)^2 - (I - 1) s2) / (w - sum_i w_i^2 / w)
--   Z_i  = w_i / (w_i + s2 / tau2), the weight on the region's own experience
--
-- The estimate is Z_i Xbar_i + (1 - Z_i) Xz, where Xz is the credibility-weighted
-- mean of the regions (Buhlmann & Gisler 2005).

with policies as (
    select region, exposure as w, claim_count / exposure as x
    from pricing_policies
    where sample = 'train'
),

regions as (
    select
        region,
        count(*)            as policies,
        sum(w)              as exposure,
        sum(w * x)          as claims,
        sum(w * x) / sum(w) as own_frequency
    from policies
    group by region
),

process_variance as (
    select
        sum(p.w * power(p.x - r.own_frequency, 2))
            / (count(*) - count(distinct p.region))  as s2
    from policies as p
    inner join regions as r using (region)
),

collective as (
    select
        count(*)                                      as n_regions,
        sum(exposure)                                 as w,
        sum(exposure * own_frequency) / sum(exposure) as exposure_weighted_mean,
        sum(exposure * exposure)                      as sum_w_squared
    from regions
),

between_variance as (
    select
        (sum(r.exposure * power(r.own_frequency - c.exposure_weighted_mean, 2))
            - (any_value(c.n_regions) - 1) * any_value(v.s2))
        / (any_value(c.w) - any_value(c.sum_w_squared) / any_value(c.w)) as tau2
    from regions as r
    cross join collective as c
    cross join process_variance as v
),

parameters as (
    select
        v.s2,
        b.tau2,
        case when b.tau2 > 0 then v.s2 / b.tau2 end as k,  -- exposure at which Z = 1/2
        c.exposure_weighted_mean
    from process_variance as v
    cross join between_variance as b
    cross join collective as c
),

weighted as (
    select
        r.*,
        p.s2, p.tau2, p.k, p.exposure_weighted_mean,
        -- if tau2 <= 0 the regions are indistinguishable, and every Z is zero
        coalesce(r.exposure / (r.exposure + p.k), 0.0) as credibility
    from regions as r
    cross join parameters as p
),

credibility_mean as (
    select
        case when sum(credibility) > 0
             then sum(credibility * own_frequency) / sum(credibility)
             else any_value(exposure_weighted_mean) end as collective_frequency
    from weighted
)

select
    w.region,
    w.policies,
    w.exposure,
    w.claims,
    w.own_frequency,
    w.credibility,
    m.collective_frequency,
    w.credibility * w.own_frequency
        + (1 - w.credibility) * m.collective_frequency as credibility_frequency,
    w.s2,
    w.tau2,
    w.k
from weighted as w
cross join credibility_mean as m
order by w.exposure
