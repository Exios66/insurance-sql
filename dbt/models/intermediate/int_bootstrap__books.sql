-- Per book: the ODP scale parameter and the size of the residual pool.
--   phi = sum of squared residuals / (n - p), with n the cells that have a residual and
--   p = accident years + development columns with any expected payment - 1, the
--   model's parameters (a column expected to pay nothing estimates nothing).

with counts as (
    select
        triangle_id,
        count(residual)                                                    as n_residuals,
        count(distinct accident_year)
            + count(distinct dev_lag) filter (where has_residual) - 1      as n_parameters,
        sum(residual ^ 2)                                                  as sum_sq_residuals,
        max(abs(residual))                                                 as max_abs_residual,
        -- one accident year per latest lag: the draws carry pseudo-diagonals by latest lag
        count(*) filter (where is_latest)
            = count(distinct latest_lag) filter (where is_latest)          as has_one_year_per_latest_lag
    from {{ ref('int_bootstrap__fit') }}
    group by triangle_id
)

select
    triangle_id,
    n_residuals,
    n_parameters,
    sum_sq_residuals / (n_residuals - n_parameters)                        as phi,
    -- England & Verrall's bias adjustment, applied to the residuals before resampling
    -- the cast keeps the division real on Postgres, where integer / integer truncates
    sqrt(cast(n_residuals as double precision) / (n_residuals - n_parameters)) as residual_scale,
    max_abs_residual,
    has_one_year_per_latest_lag
from counts
