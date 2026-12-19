-- Volume-weighted development factors and Mack's sigma^2 on reported incurred losses.
-- The same SQL as paid (macros/chain_ladder.sql).

{{ chain_ladder_development_factors(ref('int_incurred__link_ratios'), 'incurred') }}
