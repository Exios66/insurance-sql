-- Estimation input for the reported-incurred scoreboard: reported incurred (incurred
-- losses less bulk and IBNR reserves, Schedule P Part 2 less Part 4) in every cell known
-- at the valuation date, for estimable books where it is positive in every known cell.
-- Nothing after the valuation year may appear here (tested: assert_no_lookahead).

select
    c.triangle_id,
    'cas'                                              as triangle_source,
    c.accident_year,
    c.dev_lag,
    c.incurred_cumulative - c.bulk_ibnr_reserve        as incurred_cumulative
from {{ ref('stg_cas__triangle_cells') }} as c
inner join {{ ref('int_quality__triangle_rules') }} as q
    on c.triangle_id = q.triangle_id
where q.is_estimable
  and q.rule_positive_known_reported_incurred
  and c.is_known
