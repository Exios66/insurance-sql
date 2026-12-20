-- SYNTHETIC policy terms for the claims ledger (M5). One row per freMTPL2 policy.
-- The exposure is the real one, capped at a year as in the pricing case; the dates are
-- simulated: each term starts on a day drawn uniformly from `ledger_start_window_days`
-- days after `ledger_first_start`, and runs for exposure x 365 days (at least one).
-- end_date is exclusive: the policy is in force on start_date up to end_date - 1.

with policies as (
    select
        policy_id,
        least(exposure_reported, 1.0) as exposure
    from {{ ref('stg_fremtpl__policies') }}
),

dated as (
    select
        policy_id,
        exposure,
        greatest(1, round(exposure * 365))::integer as term_days,
        date '{{ var("ledger_first_start") }}'
            + floor({{ ledger_uniform('policy_start', ['policy_id']) }}
                    * {{ var('ledger_start_window_days') }})::integer as start_date
    from policies
)

select
    policy_id,
    exposure,
    term_days,
    start_date,
    start_date + term_days as end_date
from dated
