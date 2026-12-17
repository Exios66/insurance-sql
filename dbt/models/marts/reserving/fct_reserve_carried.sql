-- The insurer's own carried reserve at the valuation date, a point-only benchmark:
-- IncurredLosses - CumPaidLoss summed over the 2007 diagonal, which includes case
-- reserves and bulk IBNR. It targets the ultimate, including payments after lag 10.
-- PostedReserves2007 is not used. Estimation only: it reads the diagonal alone.

select
    triangle_id,
    sum(incurred_cumulative - paid_cumulative)                       as carried_reserve,
    sum(bulk_ibnr_reserve)                                           as carried_bulk_ibnr,
    sum(incurred_cumulative)                                         as incurred_to_date,
    sum(paid_cumulative)                                             as paid_to_date,
    count(*)                                                         as n_diagonal_cells,
    count(incurred_cumulative - paid_cumulative)                     as n_diagonal_values
from {{ ref('stg_cas__triangle_cells') }}
where is_known
  and calendar_year = {{ var('valuation_year') }}
group by triangle_id
