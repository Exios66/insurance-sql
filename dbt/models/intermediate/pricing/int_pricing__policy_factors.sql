-- One row per policy x rating factor: the policy's level of that factor. Numeric
-- factors are banded by a range join to the seed `pricing_factor_levels`, so the
-- bands are data, not CASE expressions; the categorical ones join to it by name.
-- An inner join would silently drop a value no band covers, so the test
-- assert_every_policy_has_every_factor checks that every policy keeps all seven rows.

with policies as (
    select * from {{ ref('stg_fremtpl__policies') }}
),

levels as (
    select * from {{ ref('pricing_factor_levels') }}
),

numeric_factors as (
    unpivot (select policy_id, vehicle_power, vehicle_age, driver_age, bonus_malus from policies)
    on vehicle_power, vehicle_age, driver_age, bonus_malus
    into name factor value raw_value
),

categorical_factors as (
    unpivot (select policy_id, area, vehicle_brand, fuel from policies)
    on area, vehicle_brand, fuel
    into name factor value level
)

select n.policy_id, n.factor, l.level, l.level_order
from numeric_factors as n
inner join levels as l
  on n.factor = l.factor
 and n.raw_value between l.lower_bound and l.upper_bound

union all

select c.policy_id, c.factor, l.level, l.level_order
from categorical_factors as c
inner join levels as l
  on c.factor = l.factor
 and c.level = l.level
