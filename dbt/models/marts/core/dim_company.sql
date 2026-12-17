select
    company_code,
    any_value(company_name)          as company_name,
    count(distinct lob)              as lines_reported,
    bool_or(is_single_entity)        as is_single_entity
from {{ ref('stg_cas__triangle_cells') }}
group by company_code
