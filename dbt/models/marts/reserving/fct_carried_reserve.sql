-- The reserve each insurer actually carried at the valuation date, per book: incurred
-- losses less cumulative paid on each accident year's latest known cell (case reserves
-- plus bulk and IBNR). A point-only benchmark: it targets the ultimate, not paid at
-- lag 10, and it has no interval. PostedReserves2007 is not used (it varies by line
-- within a company).

select
    c.triangle_id,
    sum(c.incurred_cumulative - c.paid_cumulative)                as carried_reserve,
    count(*)                                                      as n_accident_years,
    count(*) filter (where c.incurred_cumulative is null)         as n_missing_incurred
from {{ ref('stg_cas__triangle_cells') }} as c
inner join {{ ref('int_quality__triangle_rules') }} as q
    on c.triangle_id = q.triangle_id
where q.is_estimable
  and c.is_known
  and c.calendar_year = {{ var('valuation_year') }}
group by c.triangle_id
