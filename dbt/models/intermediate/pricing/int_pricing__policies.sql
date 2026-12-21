-- One row per policy, ready to price: the two known data errors capped, the banded
-- rating factors pivoted back to columns, the matched claim amounts attached, and a
-- fixed train / hold-out split.
--
-- Caps (as in Noll, Salzmann & Wuthrich 2018, "Case Study: French Motor Third-Party
-- Liability Claims"): exposure above one year is set to one year, and claim counts
-- above `pricing_max_claim_count` are set to it; both are data errors in the source.
--
-- The split is a pure function of the policy id: md5 of 'fremtpl-holdout|<id>', read
-- as an integer, modulo `pricing_holdout_modulus`; remainder 0 is the hold-out. The
-- models are fitted on `train` and ranked on `holdout`, which they never see.

with policies as (
    select * from {{ ref('stg_fremtpl__policies') }}
),

factors as (
    pivot (select policy_id, factor, level from {{ ref('int_pricing__policy_factors') }})
    on factor in ('area', 'vehicle_power', 'vehicle_age', 'driver_age',
                  'bonus_malus', 'vehicle_brand', 'fuel')
    using any_value(level)
    group by policy_id
),

amounts as (
    select policy_id, count(*) as n_claim_amounts, sum(claim_amount::decimal(18, 2))::double as claim_amount_total
    from {{ ref('stg_fremtpl__claim_amounts') }}
    group by policy_id
)

select
    p.policy_id,
    least(p.exposure_reported, 1.0)                                           as exposure,
    least(p.claim_count_reported, {{ var('pricing_max_claim_count') }})       as claim_count,
    p.exposure_reported > 1.0                                                 as is_exposure_capped,
    p.claim_count_reported > {{ var('pricing_max_claim_count') }}             as is_claim_count_capped,
    f.area,
    f.vehicle_power,
    f.vehicle_age,
    f.driver_age,
    f.bonus_malus,
    f.vehicle_brand,
    f.fuel,
    p.region,
    p.population_density,
    coalesce(a.n_claim_amounts, 0)                                            as n_claim_amounts,
    coalesce(a.claim_amount_total, 0.0)                                       as claim_amount_total,
    case when md5_number(concat_ws('|', 'fremtpl-holdout', p.policy_id))
              % {{ var('pricing_holdout_modulus') }} = 0
         then 'holdout' else 'train' end                                      as sample
from policies as p
inner join factors as f using (policy_id)
left join amounts as a using (policy_id)
