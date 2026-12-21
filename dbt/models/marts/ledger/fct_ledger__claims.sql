-- Claims (SYNTHETIC ledger, M5). One row per claim: the real amount, to the cent, with
-- the simulated dates, payment count, reopening and adjusters.

with events as (
    select
        claim_id,
        max(event_date) filter (where status = 'closed')            as closed_date,
        bool_or(change_reason = 'reassigned')                       as is_reassigned,
        arg_max(adjuster_id, event_date)                            as last_adjuster_id
    from {{ ref('int_ledger__status_events') }}
    group by claim_id
)

select
    c.claim_id,
    c.policy_id,
    c.claim_seq,
    (c.amount_cents::decimal(18, 0) / 100)::decimal(14, 2)          as claim_amount,
    c.accident_date,
    c.report_date,
    e.closed_date,
    c.n_payments,
    c.is_reopened,
    e.is_reassigned,
    c.first_adjuster_id,
    e.last_adjuster_id
from {{ ref('int_ledger__claims') }} as c
inner join events as e using (claim_id)
