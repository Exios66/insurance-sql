-- Chapter 3: claim frequency and severity by rating factor, every factor at once.
-- One GROUPING SETS query gives each factor's levels plus the all-policy total; the
-- grouping() bits name which factor a row belongs to. Frequency is claims per year
-- of exposure over every policy; severity is over the claim amounts that match a
-- policy. Ratios are safe: a zero denominator gives NULL, not an error. Amounts are
-- whole cents and summed as decimals, and exposures in policy order, so that no total
-- depends on the order the threads add it up in.

{% set factors = ['area', 'vehicle_power', 'vehicle_age', 'driver_age',
                  'bonus_malus', 'vehicle_brand', 'fuel', 'region'] %}

{% set factor_name -%}
    case
    {%- for f in factors %}
        when grouping({{ f }}) = 0 then '{{ f }}'
    {%- endfor %}
        else 'all'
    end
{%- endset %}

{% set grouping_sets -%}
    grouping sets ({% for f in factors %}({{ f }}), {% endfor %}())
{%- endset %}

with policies as (
    select * from {{ ref('int_pricing__policies') }}
),

claims as (
    select c.claim_amount, c.claim_amount::decimal(18, 2) as amount_exact, p.*
    from {{ ref('stg_fremtpl__claim_amounts') }} as c
    inner join policies as p using (policy_id)
),

frequency as (
    select
        {{ factor_name }}                                             as factor,
        coalesce({{ factors | join(', ') }}, 'All policies')            as level,
        count(*)                                                        as policies,
        sum(exposure order by policy_id)                                as exposure,
        sum(claim_count)                                                as claims,
        count(*) filter (where claim_count > 0)                         as policies_with_claims,
        sum(claim_count) / nullif(sum(exposure order by policy_id), 0)  as frequency
    from policies
    group by {{ grouping_sets }}  -- noqa: PRS
),

severity as (
    select
        {{ factor_name }}                                             as factor,
        coalesce({{ factors | join(', ') }}, 'All policies')            as level,
        count(*)                                                        as claim_amounts,
        avg(amount_exact)                                               as mean_severity,
        median(claim_amount)                                            as median_severity,
        (coalesce(sum(amount_exact) filter (where claim_amount >= {{ var('pricing_large_claim') }}), 0)
            / nullif(sum(amount_exact), 0))::double                    as large_claim_share
    from claims
    group by {{ grouping_sets }}  -- noqa: PRS
),

overall as (
    select frequency as overall_frequency from frequency where factor = 'all'
)

select
    f.factor,
    f.level,
    coalesce(l.level_order,
             dense_rank() over (partition by f.factor order by f.level))  as level_order,
    f.policies,
    f.exposure,
    f.exposure / sum(f.exposure) over (partition by f.factor)              as exposure_share,
    f.claims,
    f.policies_with_claims,
    f.frequency,
    f.frequency / nullif(o.overall_frequency, 0)                          as frequency_index,
    coalesce(s.claim_amounts, 0)                                          as claim_amounts,
    s.mean_severity,
    s.median_severity,
    s.large_claim_share
from frequency as f
cross join overall as o
left join severity as s using (factor, level)
left join {{ ref('pricing_factor_levels') }} as l using (factor, level)
