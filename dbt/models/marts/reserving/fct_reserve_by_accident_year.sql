-- Paid chain-ladder ultimate, reserve and Mack (1993) standard error per accident year.
-- The SQL is in macros/chain_ladder.sql, shared with reported incurred losses.

{{ chain_ladder_reserve_by_accident_year(
    ref('int_reserving__known_cells'), ref('int_reserving__development_factors'), 'paid') }}
