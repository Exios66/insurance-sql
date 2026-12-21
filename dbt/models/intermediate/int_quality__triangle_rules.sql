-- Data-quality rules, one row per book (one company's triangle in one line). Each rule is a named boolean column, so
-- the funnel that removes triangles is auditable rather than a silent WHERE clause.
-- Every rule here reads known cells only: which books get estimated must not depend
-- on the future they are scored against (tested by rebuilding with the future changed).
-- Whether a book has an outcome to score against is decided later, in the backtest.

with cells as (
    select
        *,
        lag(paid_cumulative) over (
            partition by triangle_id, accident_year order by dev_lag
        ) as prev_paid_cumulative
    from {{ ref('stg_cas__triangle_cells') }}
    where is_known
),

per_triangle as (
    select
        triangle_id,
        any_value(company_code)                                   as company_code,
        any_value(company_name)                                   as company_name,
        any_value(lob)                                            as lob,
        count(*)                                                  as n_known_cells,
        -- distinct cells, so a duplicated cell cannot stand in for a missing one
        count(distinct (accident_year, dev_lag))                  as n_distinct_known_cells,  -- noqa: ST08, LT06
        count(distinct accident_year)                             as n_accident_years,
        -- MIN skips NULLs, so missing values are counted separately
        count(*) filter (where premium_net is null)               as n_null_premium,
        count(*) filter (where paid_cumulative is null)           as n_null_known_paid,
        min(premium_net)                                          as min_premium_net,
        min(paid_cumulative)                                      as min_known_paid,
        count(*) filter (
            where paid_cumulative < prev_paid_cumulative
        )                                                         as n_paid_decreases,
        -- reported incurred = incurred less bulk and IBNR reserves (Schedule P Part 2
        -- less Part 4); used only by the reported-incurred scoreboard
        count(*) filter (
            where incurred_cumulative is null or bulk_ibnr_reserve is null
        )                                                         as n_null_known_reported_incurred,
        min(incurred_cumulative - bulk_ibnr_reserve)              as min_known_reported_incurred,
        count(*) filter (where bulk_ibnr_reserve < 0)             as n_negative_known_bulk
    from cells
    group by triangle_id
),

rules as (
    select
        *,
        -- every accident year, each with every lag up to the valuation date
        n_known_cells = {{ var('development_lags') }} * ({{ var('development_lags') }} + 1) / 2
            and n_distinct_known_cells = n_known_cells
            and n_accident_years = {{ var('development_lags') }}  as rule_complete_triangle,
        n_null_premium = 0 and min_premium_net > 0                as rule_positive_premium,
        n_null_known_paid = 0 and min_known_paid > 0              as rule_positive_known_paid,
        -- Diagnostic only. Cumulative paid can legitimately fall (salvage, subrogation),
        -- so this flag drives a sensitivity check, not a filter.
        n_paid_decreases <= 2                                     as flag_mostly_monotone_paid,
        -- Chain-ladder on reported incurred needs it positive in every known cell. This
        -- rule decides only the reported-incurred scoreboard, never the paid books.
        n_null_known_reported_incurred = 0
            and min_known_reported_incurred > 0                   as rule_positive_known_reported_incurred
    from per_triangle
)

select
    *,
    -- What chain-ladder needs to run. Premium is needed only as the denominator for
    -- error as a share of premium, so books that fail that rule alone are still
    -- estimated and appear in a sensitivity check.
    rule_complete_triangle and rule_positive_known_paid                          as is_estimable,
    rule_complete_triangle and rule_positive_premium and rule_positive_known_paid as passes_quality
from rules
