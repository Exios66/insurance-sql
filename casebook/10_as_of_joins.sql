-- Chapter 10. What did we believe about each claim on a given date?
-- Reads: ledger_claims, ledger_status, ledger_transactions
-- For every quarter end from March 2005 to December 2009 (a generate_series spine) and
-- every claim reported by then, two AS-OF JOINS read the latest status version of the
-- type-2 history and the latest running balances on or before that date. DuckDB's
-- ASOF JOIN does in one join what a LATERAL subquery with ORDER BY ... LIMIT 1 does on
-- Postgres. Summed by quarter end here; the warehouse keeps the claim-level rows.
-- The ledger is SYNTHETIC: the pattern is the point, not the numbers.

with valuation_dates as (
    select last_day(month_start)::date as valuation_date
    from generate_series(date '2005-03-01', date '2009-12-01', interval 3 month)
        as t(month_start)
),

running as (
    -- each claim's paid to date and case reserve after every transaction
    select
        claim_id,
        transaction_date,
        sequence_no,
        sum(amount) filter (where transaction_type = 'payment')
            over (partition by claim_id order by transaction_date, sequence_no) as paid_to_date,
        sum(amount) filter (where transaction_type = 'reserve')
            over (partition by claim_id order by transaction_date, sequence_no) as case_reserve
    from ledger_transactions
),

daily_balances as (
    -- the balances at the end of each day a claim had a transaction
    select
        claim_id,
        transaction_date                                as balance_date,
        coalesce(arg_max(paid_to_date, sequence_no), 0) as paid_to_date,
        coalesce(arg_max(case_reserve, sequence_no), 0) as case_reserve
    from running
    group by claim_id, transaction_date
),

claim_dates as (
    select c.claim_id, v.valuation_date
    from ledger_claims as c
    inner join valuation_dates as v on c.report_date <= v.valuation_date
),

as_of as (
    select
        d.valuation_date,
        d.claim_id,
        s.status,
        coalesce(b.paid_to_date, 0) as paid_to_date,
        coalesce(b.case_reserve, 0) as case_reserve
    from claim_dates as d
    asof join ledger_status as s
      on d.claim_id = s.claim_id and d.valuation_date >= s.valid_from
    asof left join daily_balances as b
      on d.claim_id = b.claim_id and d.valuation_date >= b.balance_date
)

select
    valuation_date,
    count(*)                                 as claims_reported,
    count(*) filter (where status = 'open')  as claims_open,
    sum(paid_to_date)                        as paid_to_date,
    sum(case_reserve)                        as case_reserve,
    sum(paid_to_date + case_reserve)         as incurred
from as_of
group by valuation_date
order by valuation_date
