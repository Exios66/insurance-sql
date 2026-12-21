-- One row per French motor policy, typed and renamed, values as published. The two
-- known data errors (exposure above one year, implausible claim counts) are kept here
-- and capped in int_pricing__policies, where the rule is visible.

with source as (
    select * from {{ source('fremtpl', 'freMTPL2freq') }}
)

select
    -- the file's own column names, quoted as they are spelled there
    cast("IDpol" as bigint)       as policy_id,          -- some ids are printed as 1e+05
    cast("ClaimNb" as integer)    as claim_count_reported,
    cast("Exposure" as double)    as exposure_reported,  -- years in force
    trim("Area")                  as area,               -- A (rural) .. F (urban)
    cast("VehPower" as integer)   as vehicle_power,
    cast("VehAge" as integer)     as vehicle_age,
    cast("DrivAge" as integer)    as driver_age,
    cast("BonusMalus" as integer) as bonus_malus,        -- 50 = maximum bonus; above 100 = malus
    trim("VehBrand")              as vehicle_brand,
    trim("VehGas")                as fuel,
    cast("Density" as integer)    as population_density, -- inhabitants per km2 where the driver lives
    trim("Region")                as region
from source
