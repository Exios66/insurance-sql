-- The Taylor-Ashe triangle used as the worked example in Mack (1993). It is fed
-- through the same reserving models as the CAS data, so the test that reproduces the
-- paper's published figures checks the production code path, not a copy of it.

select
    'reference:genins'                       as triangle_id,
    origin_year                              as accident_year,
    development_year - origin_year + 1       as dev_lag,
    paid_cumulative
from {{ ref('reference_genins') }}
