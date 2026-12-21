-- SYNTHETIC claim headers for the claims ledger (M5). One row per real freMTPL2 claim
-- amount whose policy is in the data (the 195 amounts without a policy are left out).
-- The amount is real, to the cent; everything else is drawn from hash-based uniforms,
-- one stream per quantity (macros/ledger.sql):
--   accident date   uniform over the policy's term
--   report lag      exponential, mean `ledger_report_lag_days`
--   payments        1 to `ledger_max_payments`, uniformly (never more than the cents)
--   reopening       with chance `ledger_reopen_rate` if there are two or more payments:
--                   the claim closes after payment `close_after` and reopens
--                   30 + exponential(mean `ledger_reopen_gap_days`) days later
--   adjuster        uniform over `ledger_adjusters`; with chance `ledger_reassign_rate`
--                   handed to a different one, uniform over the rest, while first open
--   first reserve   the true amount x a factor uniform on [0.5, 1.5)

with amounts as (
    select
        a.policy_id,
        a.claim_seq,
        round(a.claim_amount * 100)::bigint as amount_cents,
        p.start_date,
        p.term_days
    from {{ ref('stg_fremtpl__claim_amounts') }} as a
    inner join {{ ref('int_ledger__policies') }} as p using (policy_id)
),

drawn as (
    select
        policy_id * 100 + claim_seq                                                   as claim_id,
        policy_id,
        claim_seq,
        amount_cents,
        start_date + floor({{ ledger_uniform('accident', ['policy_id', 'claim_seq'], 0) }} * term_days)::integer
                                                                                      as accident_date,
        floor(-ln({{ ledger_uniform('accident', ['policy_id', 'claim_seq'], 1) }})
              * {{ var('ledger_report_lag_days') }})::integer                         as report_lag_days,
        least(1 + floor({{ ledger_uniform('accident', ['policy_id', 'claim_seq'], 2) }}
                        * {{ var('ledger_max_payments') }})::integer, amount_cents)::integer
                                                                                      as n_payments,
        {{ ledger_uniform('reopen', ['policy_id', 'claim_seq'], 0) }}                 as u_reopen,
        {{ ledger_uniform('reopen', ['policy_id', 'claim_seq'], 1) }}                 as u_close_after,
        30 + floor(-ln({{ ledger_uniform('reopen', ['policy_id', 'claim_seq'], 2) }})
                   * {{ var('ledger_reopen_gap_days') }})::integer                    as reopen_gap_days,
        1 + floor({{ ledger_uniform('adjuster', ['policy_id', 'claim_seq'], 0) }}
                  * {{ var('ledger_adjusters') }})::integer                           as first_adjuster_id,
        {{ ledger_uniform('adjuster', ['policy_id', 'claim_seq'], 1) }}
            < {{ var('ledger_reassign_rate') }}                                       as is_reassigned,
        floor({{ ledger_uniform('adjuster', ['policy_id', 'claim_seq'], 2) }}
              * ({{ var('ledger_adjusters') }} - 1))::integer                         as reassign_offset,
        {{ ledger_uniform('reserve', ['policy_id', 'claim_seq'], 0) }}                as u_first_reserve
    from amounts
)

select
    claim_id,
    policy_id,
    claim_seq,
    amount_cents,
    accident_date,
    accident_date + report_lag_days                                                   as report_date,
    n_payments,
    n_payments >= 2 and u_reopen < {{ var('ledger_reopen_rate') }}                    as is_reopened,
    -- the payment after which a reopened claim first closes: 1 .. n_payments - 1
    case when n_payments >= 2 and u_reopen < {{ var('ledger_reopen_rate') }}
         then 1 + floor(u_close_after * (n_payments - 1))::integer end                as close_after,
    reopen_gap_days,
    first_adjuster_id,
    is_reassigned,
    -- any adjuster but the first: step 1 .. adjusters - 1 places round the circle
    case when is_reassigned
         then 1 + (first_adjuster_id - 1 + 1 + reassign_offset) % {{ var('ledger_adjusters') }}
    end                                                                               as second_adjuster_id,
    round(amount_cents * (0.5 + u_first_reserve))::bigint                             as first_reserve_cents
from drawn
