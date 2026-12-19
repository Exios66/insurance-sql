-- Reported-incurred chain-ladder ultimate, reserve and Mack standard error per accident
-- year. The same SQL as paid (macros/chain_ladder.sql). The reserve here is what will
-- still be reported (incurred but not yet reported, plus development on known claims),
-- not what will still be paid.

{{ chain_ladder_reserve_by_accident_year(
    ref('int_incurred__known_cells'), ref('int_incurred__development_factors'), 'incurred') }}
