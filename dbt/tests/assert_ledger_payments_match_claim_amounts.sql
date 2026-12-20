-- The synthetic ledger keeps the real money: each claim's payments add up to its real
-- freMTPL2 claim amount to the cent, and its case reserve ends at zero.
with sums as (
    select
        claim_id,
        sum(amount) filter (where transaction_type = 'payment') as paid,
        sum(amount) filter (where transaction_type = 'reserve') as final_reserve
    from {{ ref('fct_ledger__transactions') }}
    group by claim_id
)
select c.claim_id, c.claim_amount, s.paid, s.final_reserve
from {{ ref('fct_ledger__claims') }} as c
left join sums as s using (claim_id)
where s.paid is distinct from c.claim_amount
   or s.final_reserve is distinct from 0
