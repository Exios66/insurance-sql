-- Chapter 10. What did we believe about each claim on a given date?
-- For every quarter end and every claim reported by then, two as-of joins read the
-- latest status version (type-2 history) and the latest balances on or before that
-- date: status, adjuster, paid to date and case reserve. DuckDB's ASOF JOIN does in
-- one join what a LATERAL subquery with ORDER BY ... LIMIT 1 does on Postgres.
-- The ledger is SYNTHETIC; the pattern is the point.

with claim_dates as (
    select c.claim_id, v.valuation_date
    from {{ ref('fct_ledger__claims') }} as c
    inner join {{ ref('int_ledger__valuation_dates') }} as v
      on c.report_date <= v.valuation_date
)

select
    d.valuation_date,
    d.claim_id,
    s.status,
    s.adjuster_id,
    s.version,
    coalesce(b.paid_to_date, 0)  as paid_to_date,
    coalesce(b.case_reserve, 0)  as case_reserve,
    coalesce(b.paid_to_date, 0) + coalesce(b.case_reserve, 0) as incurred
from claim_dates as d
asof join {{ ref('dim_ledger__claim_status_scd2') }} as s
  on d.claim_id = s.claim_id and d.valuation_date >= s.valid_from
asof left join {{ ref('int_ledger__daily_balances') }} as b
  on d.claim_id = b.claim_id and d.valuation_date >= b.balance_date
