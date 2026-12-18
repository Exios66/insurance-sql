-- The estimation input for reported-incurred chain-ladder (M3b's separate scoreboard):
-- reported incurred = IncurredLosses - BulkLoss (Schedule P Part 2 less Part 4), on
-- cells known at the valuation date, for complete books whose reported incurred is
-- positive in every known cell. Like the paid input, it reads no cell after 2007; the
-- restriction to scored books happens only in scoring models.

with cells as (
    select
        c.triangle_id,
        c.accident_year,
        c.dev_lag,
        c.incurred_cumulative - c.bulk_ibnr_reserve        as reported_cumulative
    from {{ ref('stg_cas__triangle_cells') }} as c
    inner join {{ ref('int_quality__triangle_rules') }} as q
        on q.triangle_id = c.triangle_id
    where c.is_known
      and q.rule_complete_triangle
),

eligible as (
    select triangle_id
    from cells
    group by triangle_id
    -- MIN skips NULLs, so a missing value must fail the rule too
    having count(reported_cumulative) = count(*) and min(reported_cumulative) > 0
)

select
    c.triangle_id,
    'cas'                       as triangle_source,
    c.accident_year,
    c.dev_lag,
    c.reported_cumulative
from cells as c
semi join eligible as e on e.triangle_id = c.triangle_id
