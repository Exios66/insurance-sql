-- Chapter 3. What are claim frequency and severity by rating factor, with subtotals?
-- Reads: pricing_policies, pricing_claims
-- One GROUPING SETS query gives every level of all eight factors plus the all-policy
-- total, and grouping() names the factor each row belongs to. Frequency is claims per
-- year of exposure; severity is over the claim amounts that match a policy. A zero
-- denominator gives NULL, not an error. Amounts are whole cents, summed as decimals,
-- and exposures are summed in policy order, so no total depends on thread order.

with policies as (
    select * from pricing_policies
),

claims as (
    select c.claim_amount, c.claim_amount::decimal(18, 2) as amount_exact, p.*
    from pricing_claims as c
    inner join policies as p using (policy_id)
),

frequency as (
    select
        case
            when grouping(area) = 0          then 'area'
            when grouping(vehicle_power) = 0 then 'vehicle_power'
            when grouping(vehicle_age) = 0   then 'vehicle_age'
            when grouping(driver_age) = 0    then 'driver_age'
            when grouping(bonus_malus) = 0   then 'bonus_malus'
            when grouping(vehicle_brand) = 0 then 'vehicle_brand'
            when grouping(fuel) = 0          then 'fuel'
            when grouping(region) = 0        then 'region'
            else 'all'
        end                                                             as factor,
        coalesce(area, vehicle_power, vehicle_age, driver_age, bonus_malus,
                 vehicle_brand, fuel, region, 'All policies')           as level,
        count(*)                                                        as policies,
        sum(exposure order by policy_id)                                as exposure,
        sum(claim_count)                                                as claims,
        count(*) filter (where claim_count > 0)                         as policies_with_claims,
        sum(claim_count) / nullif(sum(exposure order by policy_id), 0)  as frequency
    from policies
    group by grouping sets ((area), (vehicle_power), (vehicle_age), (driver_age),  -- noqa: PRS
                            (bonus_malus), (vehicle_brand), (fuel), (region), ())
),

severity as (
    select
        case
            when grouping(area) = 0          then 'area'
            when grouping(vehicle_power) = 0 then 'vehicle_power'
            when grouping(vehicle_age) = 0   then 'vehicle_age'
            when grouping(driver_age) = 0    then 'driver_age'
            when grouping(bonus_malus) = 0   then 'bonus_malus'
            when grouping(vehicle_brand) = 0 then 'vehicle_brand'
            when grouping(fuel) = 0          then 'fuel'
            when grouping(region) = 0        then 'region'
            else 'all'
        end                                                             as factor,
        coalesce(area, vehicle_power, vehicle_age, driver_age, bonus_malus,
                 vehicle_brand, fuel, region, 'All policies')           as level,
        count(*)                                                        as claim_amounts,
        avg(amount_exact)                                               as mean_severity,
        median(claim_amount)                                            as median_severity,
        -- a large claim is 100,000 euros or more
        (coalesce(sum(amount_exact) filter (where claim_amount >= 100000), 0)
            / nullif(sum(amount_exact), 0))::double                    as large_claim_share
    from claims
    group by grouping sets ((area), (vehicle_power), (vehicle_age), (driver_age),  -- noqa: PRS
                            (bonus_malus), (vehicle_brand), (fuel), (region), ())
),

overall as (
    select frequency as overall_frequency from frequency where factor = 'all'
)

select
    f.factor,
    f.level,
    f.policies,
    f.exposure,
    f.exposure / sum(f.exposure) over (partition by f.factor) as exposure_share,
    f.claims,
    f.policies_with_claims,
    f.frequency,
    f.frequency / nullif(o.overall_frequency, 0)             as frequency_index,
    coalesce(s.claim_amounts, 0)                             as claim_amounts,
    s.mean_severity,
    s.median_severity,
    s.large_claim_share
from frequency as f
cross join overall as o
left join severity as s using (factor, level)
order by f.factor, f.level
