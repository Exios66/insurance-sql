-- Every policy must have exactly one level of each of the seven rating factors. The
-- banding is an inner range join, so a value no band covers would otherwise vanish.
{{ config(tags=['pricing']) }}

with per_policy as (
    select policy_id, count(*) as n_factors, count(distinct factor) as n_distinct
    from {{ ref('int_pricing__policy_factors') }}
    group by policy_id
)

select p.policy_id, coalesce(f.n_factors, 0) as n_factors
from {{ ref('stg_fremtpl__policies') }} as p
left join per_policy as f using (policy_id)
where coalesce(f.n_factors, 0) <> 7 or coalesce(f.n_distinct, 0) <> 7
