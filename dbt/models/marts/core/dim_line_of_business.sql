select
    l.lob,
    l.lob_name,
    count(distinct c.triangle_id) as triangles_in_database
from {{ ref('lines_of_business') }} as l
left join {{ ref('stg_cas__triangle_cells') }} as c on l.lob = c.lob
group by l.lob, l.lob_name
