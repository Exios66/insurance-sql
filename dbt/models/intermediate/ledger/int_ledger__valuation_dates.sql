-- The dates chapter 10 reads the SYNTHETIC ledger at: every quarter end from
-- `ledger_first_valuation` to `ledger_last_valuation`, from a generate_series spine.
select
    last_day(month_start)::date as valuation_date
from generate_series(
    date_trunc('month', date '{{ var("ledger_first_valuation") }}'),
    date_trunc('month', date '{{ var("ledger_last_valuation") }}'),
    interval 3 month
) as t(month_start)
