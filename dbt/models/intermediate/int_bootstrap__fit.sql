-- The over-dispersed Poisson (ODP) model behind the bootstrap, one row per known cell
-- of every estimable book and of the Mack (1993) reference triangle. Its expected
-- increments are chain-ladder's: each accident year's latest known value is
-- back-filled with the volume-weighted factors. England & Verrall (2002).

with cells as (
    select
        triangle_id,
        accident_year,
        dev_lag,
        paid_cumulative,
        paid_cumulative - coalesce(lag(paid_cumulative) over (
            partition by triangle_id, accident_year order by dev_lag
        ), 0)                                                         as paid_incremental,
        max(dev_lag) over (partition by triangle_id, accident_year)   as latest_lag,
        last_value(paid_cumulative) over (
            partition by triangle_id, accident_year order by dev_lag
            rows between unbounded preceding and unbounded following
        )                                                             as latest_paid
    from {{ ref('int_reserving__known_cells') }}
),

-- cumulative factor from each lag to the last; 1 at the last lag
cdf as (
    select triangle_id, from_lag as dev_lag, cdf_to_ultimate
    from {{ ref('int_reserving__development_factors') }}
),

fitted as (
    select
        c.*,
        c.latest_paid * coalesce(dl.cdf_to_ultimate, 1)
            / coalesce(dj.cdf_to_ultimate, 1)                         as fitted_cumulative
    from cells as c
    left join cdf as dl on c.triangle_id = dl.triangle_id and c.latest_lag = dl.dev_lag
    left join cdf as dj on c.triangle_id = dj.triangle_id and c.dev_lag = dj.dev_lag
),

increments as (
    select
        *,
        fitted_cumulative - coalesce(lag(fitted_cumulative) over (
            partition by triangle_id, accident_year order by dev_lag
        ), 0)                                                         as fitted_incremental
    from fitted
),

-- A factor of exactly 1 makes a whole column's expected increments zero. Anything
-- within 1e-9 of the book's largest expected increment counts as zero, so rounding
-- cannot turn 1e-13 into a residual.
flagged as (
    select
        *,
        abs(fitted_incremental) > 1e-9 * max(abs(fitted_incremental)) over (partition by triangle_id)
            as has_residual
    from increments
)

select
    triangle_id,
    accident_year,
    dev_lag,
    latest_lag,
    dev_lag = latest_lag                                              as is_latest,
    paid_cumulative,
    paid_incremental,
    fitted_incremental,
    has_residual,
    -- Unscaled Pearson residual. A cell expected to pay nothing has none, and its
    -- pseudo-value is 0 in every draw.
    case when has_residual
         then (paid_incremental - fitted_incremental) / sqrt(abs(fitted_incremental))
    end                                                               as residual
from flagged
