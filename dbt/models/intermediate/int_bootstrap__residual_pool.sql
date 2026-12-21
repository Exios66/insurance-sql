-- The residuals each book's draws are resampled from: scaled by sqrt(n / (n - p)), with
-- the cells that are zero by construction (the corners of the triangle) dropped, and
-- re-centred to mean zero. pool_index runs from 0 in a fixed order, so a uniform u
-- picks residual floor(u * pool_size).

with scaled as (
    select
        f.triangle_id,
        f.accident_year,
        f.dev_lag,
        f.residual * b.residual_scale as adjusted_residual
    from {{ ref('int_bootstrap__fit') }} as f
    inner join {{ ref('int_bootstrap__books') }} as b on f.triangle_id = b.triangle_id
    where f.residual is not null
      and abs(f.residual) >= 1e-9 * b.max_abs_residual
)

select
    triangle_id,
    accident_year,
    dev_lag,
    row_number() over (partition by triangle_id order by accident_year, dev_lag) - 1 as pool_index,
    count(*) over (partition by triangle_id)                                       as pool_size,
    adjusted_residual - avg(adjusted_residual) over (partition by triangle_id)     as residual
from scaled
