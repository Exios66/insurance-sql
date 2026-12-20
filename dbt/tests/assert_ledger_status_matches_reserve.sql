-- Chapter 10's two as-of joins agree: on every valuation date a claim the status history
-- calls closed holds no case reserve, and one it calls open holds some.
select *
from {{ ref('mart_ledger__claim_status_as_of') }}
where (status = 'closed' and case_reserve <> 0)
   or (status = 'open' and case_reserve <= 0)
