-- SYNTHETIC status changes for the claims ledger (M5): one row per change, the input
-- to the type-2 status history. A claim opens when reported and closes at its last
-- payment. A reopened claim also closes at payment close_after and reopens
-- reopen_gap_days later. A reassigned claim changes adjuster on a day drawn uniformly
-- strictly between its report and its first close; with no such day (closed the day
-- after report) it keeps its adjuster.

with closes as (
    select
        claim_id,
        min(payment_date) filter (where closes_claim) as first_close_date,
        max(payment_date)                            as final_close_date
    from {{ ref('int_ledger__payments') }}
    group by claim_id
),

claims as (
    select
        c.*,
        x.first_close_date,
        x.final_close_date,
        c.is_reassigned and x.first_close_date - c.report_date >= 2 as has_reassignment,
        c.report_date + 1
            + floor({{ ledger_uniform('reassign_date', ['c.policy_id', 'c.claim_seq']) }}
                    * (x.first_close_date - c.report_date - 1))::integer as reassign_date
    from {{ ref('int_ledger__claims') }} as c
    inner join closes as x using (claim_id)
),

events as (
    select claim_id, report_date as event_date, 'reported' as change_reason, 'open' as status,
           first_adjuster_id as adjuster_id
    from claims
    union all
    select claim_id, reassign_date, 'reassigned', 'open', second_adjuster_id
    from claims where has_reassignment
    union all
    select claim_id, first_close_date, 'closed', 'closed',
           case when has_reassignment then second_adjuster_id else first_adjuster_id end
    from claims
    union all
    select claim_id, first_close_date + reopen_gap_days, 'reopened', 'open',
           case when has_reassignment then second_adjuster_id else first_adjuster_id end
    from claims where is_reopened
    union all
    select claim_id, final_close_date, 'closed', 'closed',
           case when has_reassignment then second_adjuster_id else first_adjuster_id end
    from claims where is_reopened
)

select * from events
