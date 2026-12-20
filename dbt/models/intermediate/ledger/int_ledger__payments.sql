-- SYNTHETIC payments for the claims ledger (M5). One row per payment. Each claim's real
-- amount is split into n_payments parts that add up to it exactly, in cents: the
-- shares are exponential weights (so the split is uniform over all splits), the first
-- n - 1 cumulative totals are floored and every payment gets at least one cent.
-- Gaps between payments are 1 + exponential(mean `ledger_payment_gap_days`) days from
-- the report date; a reopened claim's later payments also wait out its reopen gap.
-- reserve_after is the case reserve held once the payment is made: nothing when the
-- claim closes (at its last payment, or at close_after if it reopens), otherwise the
-- amount still to pay x a factor uniform on [0.7, 1.3).

with slots as (
    select
        c.claim_id,
        c.policy_id,
        c.claim_seq,
        c.amount_cents,
        c.n_payments,
        c.report_date,
        c.is_reopened,
        c.close_after,
        c.reopen_gap_days,
        s.payment_no,
        -ln({{ ledger_uniform('payment', ['c.policy_id', 'c.claim_seq', 's.payment_no'], 0) }}) as weight,
        1 + floor(-ln({{ ledger_uniform('payment', ['c.policy_id', 'c.claim_seq', 's.payment_no'], 1) }})
                  * {{ var('ledger_payment_gap_days') }})::integer                                 as gap_days,
        {{ ledger_uniform('payment', ['c.policy_id', 'c.claim_seq', 's.payment_no'], 2) }}          as u_reserve
    from {{ ref('int_ledger__claims') }} as c
    cross join lateral (select unnest(range(1, c.n_payments + 1)) as payment_no) as s
),

cumulative as (
    select
        *,
        sum(weight) over (partition by claim_id order by payment_no)                as cum_weight,
        sum(weight) over (partition by claim_id)                                    as total_weight,
        (sum(gap_days) over (partition by claim_id order by payment_no))::integer  as cum_gap_days
    from slots
),

allocated as (
    select
        *,
        -- cents paid up to and including this payment
        case when payment_no = n_payments then amount_cents
             else floor((amount_cents - n_payments) * cum_weight / total_weight)::bigint + payment_no
        end as paid_through_cents
    from cumulative
)

select
    claim_id,
    payment_no,
    report_date
        + cum_gap_days
        + case when is_reopened and payment_no > close_after then reopen_gap_days else 0 end
                                                                                   as payment_date,
    paid_through_cents - coalesce(lag(paid_through_cents) over (partition by claim_id order by payment_no), 0)
                                                                                   as payment_cents,
    amount_cents - paid_through_cents                                              as remaining_cents,
    payment_no = n_payments or (is_reopened and payment_no = close_after)          as closes_claim,
    case when payment_no = n_payments or (is_reopened and payment_no = close_after) then 0
         else round((amount_cents - paid_through_cents) * (0.7 + 0.6 * u_reserve))::bigint
    end                                                                            as reserve_after_cents
from allocated
