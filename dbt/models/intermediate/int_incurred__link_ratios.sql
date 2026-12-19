-- Each known reported-incurred cell paired with the next development lag of the same
-- accident year. The same SQL as paid (macros/chain_ladder.sql).

{{ chain_ladder_link_ratios(ref('int_incurred__known_cells'), 'incurred') }}
