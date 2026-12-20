-- The settings this warehouse's SYNTHETIC ledger was built with, one row. The report
-- quotes these, so they are read from the build, not from dbt_project.yml's defaults,
-- which a `--vars` override would leave behind.
select
    {{ var("ledger_seed") }}::bigint                         as ledger_seed,
    date '{{ var("ledger_first_start") }}'                   as ledger_first_start,
    {{ var("ledger_start_window_days") }}::integer           as ledger_start_window_days,
    {{ var("ledger_adjusters") }}::integer                   as ledger_adjusters,
    {{ var("ledger_max_payments") }}::integer                as ledger_max_payments,
    {{ var("ledger_report_lag_days") }}::integer             as ledger_report_lag_days,
    {{ var("ledger_payment_gap_days") }}::integer            as ledger_payment_gap_days,
    {{ var("ledger_reopen_gap_days") }}::integer             as ledger_reopen_gap_days,
    {{ var("ledger_reopen_rate") }}::double                  as ledger_reopen_rate,
    {{ var("ledger_reassign_rate") }}::double                as ledger_reassign_rate,
    date '{{ var("ledger_first_valuation") }}'               as ledger_first_valuation,
    date '{{ var("ledger_last_valuation") }}'                as ledger_last_valuation,
    {{ var("ledger_recurring_amount_count") }}::integer      as ledger_recurring_amount_count
