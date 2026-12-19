-- The training sample collapsed to rating cells: one row per combination of the seven
-- rating factors that occurs, with its exposure and claim count. A Poisson model with
-- these factors depends on the data only through these sums, so fitting on the cells
-- gives exactly the policy-level answer, from about 45,000 rows instead of 540,000.

select
    row_number() over (order by area, vehicle_power, vehicle_age, driver_age,
                                bonus_malus, vehicle_brand, fuel) as cell_id,
    area, vehicle_power, vehicle_age, driver_age, bonus_malus, vehicle_brand, fuel,
    count(*)         as policies,
    sum(exposure)    as exposure,
    sum(claim_count) as claim_count
from {{ ref('int_pricing__policies') }}
where sample = 'train'
group by area, vehicle_power, vehicle_age, driver_age, bonus_malus, vehicle_brand, fuel
