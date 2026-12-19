-- Volume-weighted chain-ladder development factors f_k, and Mack's variance
-- parameters sigma^2_k, one row per triangle x development lag k (k -> k+1), on paid
-- losses. The SQL is in macros/chain_ladder.sql, shared with reported incurred losses.

{{ chain_ladder_development_factors(ref('int_reserving__link_ratios'), 'paid') }}
