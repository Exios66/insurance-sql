-- Paid chain-ladder triangle totals, with Mack's total standard error including the
-- covariance between accident years that share estimated factors. The SQL is in
-- macros/chain_ladder.sql, shared with reported incurred losses.

{{ chain_ladder_reserve_totals(ref('fct_reserve_by_accident_year'), 'paid') }}
