-- How many books (one company's triangle in one line) survive each successive quality rule.

with r as (select * from {{ ref('int_quality__triangle_rules') }})

select 1 as step, 'All books in the database' as rule, count(*) as triangles from r
union all
select 2, 'Complete 10 x 10 square', count(*) from r
where rule_complete_square
union all
select 3, 'and positive net earned premium every year', count(*) from r
where rule_complete_square and rule_positive_premium
union all
select 4, 'and positive paid in every known cell', count(*) from r
where passes_quality
union all
select 5, 'and a positive reserve and standard error (scored set)', count(*)
from {{ ref('fct_reserve_backtest') }}
where is_scored
