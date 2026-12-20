-- Each claim's running totals at the end of every day it had a transaction (SYNTHETIC
-- ledger, M5): paid to date and the case reserve then held. The input to chapter 10's
-- as-of join, which reads the latest row on or before a date.

with running as (
    select
        claim_id,
        transaction_date,
        sequence_no,
        sum(amount) filter (where transaction_type = 'payment')
            over (partition by claim_id order by transaction_date, sequence_no) as paid_to_date,
        sum(amount) filter (where transaction_type = 'reserve')
            over (partition by claim_id order by transaction_date, sequence_no) as case_reserve
    from {{ ref('fct_ledger__transactions') }}
)

select
    claim_id,
    transaction_date as balance_date,
    coalesce(arg_max(paid_to_date, sequence_no), 0) as paid_to_date,
    coalesce(arg_max(case_reserve, sequence_no), 0) as case_reserve
from running
group by claim_id, transaction_date
