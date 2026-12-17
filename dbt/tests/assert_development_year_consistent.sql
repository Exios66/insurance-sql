-- The source carries both DevelopmentYear and DevelopmentLag; they must agree.

select triangle_id, accident_year, dev_lag, development_year
from {{ ref('stg_cas__triangle_cells') }}
where development_year <> accident_year + dev_lag - 1
