-- Reported-incurred chain-ladder totals per book, with Mack's total standard error.
-- The same SQL as paid (macros/chain_ladder.sql).

{{ chain_ladder_reserve_totals(ref('fct_incurred_reserve_by_accident_year'), 'incurred') }}
