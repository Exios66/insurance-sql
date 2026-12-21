-- How many books (one company's triangle in one line) survive each successive quality rule.
-- The square rule reads the cells after 2007 too: a book needs them to be scored. The
-- estimation rules (int_quality__triangle_rules) read known cells only.

with square as (
    select
        triangle_id,
        count(*) = {{ var('development_lags') }} * {{ var('development_lags') }}
            and count(distinct (accident_year, dev_lag)) = count(*)  -- noqa: ST08, LT06
            and count(distinct accident_year) = {{ var('development_lags') }} as rule_complete_square
    from {{ ref('stg_cas__triangle_cells') }}
    group by triangle_id
),

r as (
    select q.*, s.rule_complete_square
    from {{ ref('int_quality__triangle_rules') }} as q
    inner join square as s on q.triangle_id = s.triangle_id
)

select 1 as step, 'All books in the database' as rule, count(*) as triangles from r
union all
select 2, 'Complete 10 x 10 square', count(*) from r
where rule_complete_square
union all
select 3, 'and positive net earned premium every year', count(*) from r
where rule_complete_square and rule_positive_premium
union all
select 4, 'and positive paid in every known cell', count(*) from r
where rule_complete_square and passes_quality
union all
select 5, 'and a positive reserve and standard error (scored set)', count(*)
from {{ ref('fct_reserve_backtest') }}
where is_scored
