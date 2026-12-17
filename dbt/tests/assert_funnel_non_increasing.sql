-- Each quality rule can only remove triangles.

select *
from (
    select step, triangles, lag(triangles) over (order by step) as previous
    from {{ ref('mart_quality__funnel') }}
)
where triangles > previous
