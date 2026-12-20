-- Chapter 10, summed: the SYNTHETIC ledger as it stood at each quarter end.
select
    valuation_date,
    count(*)                                         as claims_reported,
    count(*) filter (where status = 'open')          as claims_open,
    sum(paid_to_date)                                as paid_to_date,
    sum(case_reserve)                                as case_reserve,
    sum(incurred)                                    as incurred
from {{ ref('mart_ledger__claim_status_as_of') }}
group by valuation_date
order by valuation_date
