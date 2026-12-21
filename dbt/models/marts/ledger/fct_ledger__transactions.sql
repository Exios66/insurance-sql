-- Claim transactions (SYNTHETIC ledger, M5). Grain: one money movement, either a
-- payment or a change in the case reserve, in euros. Within a day, a payment comes
-- before the reserve change it triggers (sequence_no). The adjuster is the one handling
-- the claim that day, read from the status history with an as-of join.
-- Payments add up to each claim's real amount, and the case reserve ends at zero:
-- dbt tests check both.

with payments as (
    select p.*, c.report_date, c.first_reserve_cents, c.is_reopened, c.close_after,
           c.reopen_gap_days, c.policy_id, c.claim_seq
    from {{ ref('int_ledger__payments') }} as p
    inner join {{ ref('int_ledger__claims') }} as c using (claim_id)
),

-- the reserve held just before each payment: the first reserve, the reserve set at a
-- reopening, or what the previous payment left
reserve_levels as (
    select
        *,
        case
            when payment_no = 1 then first_reserve_cents
            when is_reopened and payment_no = close_after + 1 then reopen_reserve_cents
            else lag(reserve_after_cents) over (partition by claim_id order by payment_no)
        end as reserve_before_cents
    from (
        select
            *,
            round(lag(remaining_cents) over (partition by claim_id order by payment_no)
                  * (0.7 + 0.6 * {{ ledger_uniform('reopen_reserve', ['policy_id', 'claim_seq']) }}))::bigint
                as reopen_reserve_cents
        from payments
    )
),

movements as (
    select claim_id, report_date as transaction_date, 0 as sequence_no,
           'reserve' as transaction_type, first_reserve_cents as amount_cents
    from {{ ref('int_ledger__claims') }}
    union all
    select claim_id, payment_date, 10 * payment_no + 1, 'payment', payment_cents
    from reserve_levels
    union all
    select claim_id, payment_date, 10 * payment_no + 2, 'reserve', reserve_after_cents - reserve_before_cents
    from reserve_levels
    where reserve_after_cents <> reserve_before_cents
    union all
    -- the reserve set when a claim reopens, on the reopen date
    select claim_id, reopen_date, 10 * close_after + 5, 'reserve',
           reopen_reserve_cents
    from (
        select l.*, e.event_date as reopen_date
        from reserve_levels as l
        inner join {{ ref('int_ledger__status_events') }} as e
          on l.claim_id = e.claim_id and e.change_reason = 'reopened'
        where l.is_reopened and l.payment_no = l.close_after + 1
    ) as r
)

select
    m.claim_id * 1000 + m.sequence_no                 as transaction_id,
    m.claim_id,
    m.transaction_date,
    m.sequence_no,
    m.transaction_type,
    (m.amount_cents::decimal(18, 0) / 100)::decimal(14, 2) as amount,
    s.adjuster_id
from movements as m
asof join {{ ref('dim_ledger__claim_status_scd2') }} as s
  on m.claim_id = s.claim_id and m.transaction_date >= s.valid_from
