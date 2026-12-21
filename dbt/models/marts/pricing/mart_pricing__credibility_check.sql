-- Chapter 4's check: does credibility predict the hold-out better than either
-- extreme? Each region's hold-out claims are predicted from its hold-out exposure at
-- three training frequencies: the region's own, the collective one (every region
-- alike), and the credibility blend. Scored by Poisson deviance summed over regions
-- (lower is better); a Poisson model's natural loss for claim counts.

with regions as (
    select * from {{ ref('mart_pricing__region_credibility') }}
),

holdout as (
    select region, sum(exposure) as exposure, sum(claim_count) as claims
    from {{ ref('int_pricing__policies') }}
    where sample = 'holdout'
    group by region
),

predictions as (
    unpivot (
        select
            h.region, h.exposure, h.claims,
            r.own_frequency        as own_region,
            r.collective_frequency as collective,
            r.credibility_frequency as credibility
        from holdout as h
        inner join regions as r using (region)
    )
    on own_region, collective, credibility
    into name predictor value frequency
)

select
    predictor,
    count(*)                         as regions,
    sum(claims)                      as holdout_claims,
    sum(exposure * frequency)        as predicted_claims,
    2 * sum(
        case when claims > 0 then claims * ln(claims / (exposure * frequency)) else 0 end
        - (claims - exposure * frequency)
    )                                as poisson_deviance
from predictions
group by predictor
