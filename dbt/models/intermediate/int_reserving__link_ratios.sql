-- Each known paid cell paired with the next development lag of the same accident year.
-- The SQL is in macros/chain_ladder.sql, shared with reported incurred losses.

{{ chain_ladder_link_ratios(ref('int_reserving__known_cells'), 'paid') }}
