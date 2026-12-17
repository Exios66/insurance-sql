-- Data-quality rules, one row per book (one company's triangle in one line). Each rule is a named boolean column, so
-- the funnel that removes triangles is auditable rather than a silent WHERE clause.

with cells as (
    select
        *,
        lag(paid_cumulative) over (
            partition by triangle_id, accident_year order by dev_lag
        ) as prev_paid_cumulative
    from {{ ref('stg_cas__triangle_cells') }}
),

per_triangle as (
    select
        triangle_id,
        any_value(company_code)                                   as company_code,
        any_value(company_name)                                   as company_name,
        any_value(lob)                                            as lob,
        count(*)                                                  as n_cells,
        -- distinct cells, so a duplicated cell cannot stand in for a missing one
        count(distinct (accident_year, dev_lag))                  as n_distinct_cells,
        count(distinct accident_year)                             as n_accident_years,
        -- MIN skips NULLs, so missing values are counted separately
        count(*) filter (where premium_net is null)               as n_null_premium,
        count(*) filter (where is_known and paid_cumulative is null) as n_null_known_paid,
        min(premium_net)                                          as min_premium_net,
        min(paid_cumulative) filter (where is_known)              as min_known_paid,
        -- known cells only: a rule that defines a reported subset must not see the future
        count(*) filter (
            where is_known and paid_cumulative < prev_paid_cumulative
        )                                                         as n_paid_decreases
    from cells
    group by triangle_id
)

select
    *,
    n_cells = {{ var('development_lags') }} * {{ var('development_lags') }}
        and n_distinct_cells = n_cells
        and n_accident_years = {{ var('development_lags') }}      as rule_complete_square,
    n_null_premium = 0 and min_premium_net > 0                    as rule_positive_premium,
    n_null_known_paid = 0 and min_known_paid > 0                  as rule_positive_known_paid,
    -- Diagnostic only. Cumulative paid can legitimately fall (salvage, subrogation),
    -- so this flag drives a sensitivity check, not a filter.
    n_paid_decreases <= 2                                         as flag_mostly_monotone_paid,
    -- What chain-ladder needs to run. Premium is needed only as the denominator for
    -- error as a share of premium, so books that fail that rule alone are still
    -- estimated and appear in a sensitivity check.
    (n_cells = {{ var('development_lags') }} * {{ var('development_lags') }}
        and n_distinct_cells = n_cells
        and n_accident_years = {{ var('development_lags') }})
        and n_null_known_paid = 0 and min_known_paid > 0          as is_estimable,
    (n_cells = {{ var('development_lags') }} * {{ var('development_lags') }}
        and n_distinct_cells = n_cells
        and n_accident_years = {{ var('development_lags') }})
        and n_null_premium = 0 and min_premium_net > 0
        and n_null_known_paid = 0 and min_known_paid > 0          as passes_quality
from per_triangle
