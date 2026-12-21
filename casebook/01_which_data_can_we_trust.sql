-- Chapter 1. Which data can we trust?
-- Reads: cas_cells
-- A data-quality funnel: every rule is a named boolean column, counted step by step,
-- so the books that drop out are auditable rather than lost in a silent WHERE clause.
-- The estimation rules read only the cells known at 31 December 2007; the square
-- rule reads the later cells too, because a book needs them to be scored.
-- The warehouse adds a fifth step, the books chapter 8 can score.

with known as (
    select
        *,
        lag(paid_cumulative) over (
            partition by triangle_id, accident_year order by dev_lag
        ) as prev_paid_cumulative
    from cas_cells
    where is_known
),

rules as (
    select
        triangle_id,
        -- 55 known cells: ten accident years, each with every lag up to 2007
        count(*) = 55
            and count(distinct (accident_year, dev_lag)) = count(*)  -- noqa: ST08, LT06
            and count(distinct accident_year) = 10               as rule_complete_triangle,
        -- MIN skips NULLs, so missing values are counted separately
        count(*) filter (where premium_net is null) = 0
            and min(premium_net) > 0                            as rule_positive_premium,
        count(*) filter (where paid_cumulative is null) = 0
            and min(paid_cumulative) > 0                        as rule_positive_known_paid,
        -- diagnostic only: cumulative paid can legitimately fall (salvage, subrogation)
        count(*) filter (where paid_cumulative < prev_paid_cumulative) <= 2
                                                                as flag_mostly_monotone_paid
    from known
    group by triangle_id
),

square as (
    select
        triangle_id,
        count(*) = 100
            and count(distinct (accident_year, dev_lag)) = count(*)  -- noqa: ST08, LT06
            and count(distinct accident_year) = 10               as rule_complete_square
    from cas_cells
    group by triangle_id
),

books as (
    select r.*, s.rule_complete_square
    from rules as r
    inner join square as s using (triangle_id)
)

select 1 as step, 'All books in the database' as rule, count(*) as triangles from books
union all
select 2, 'Complete 10 x 10 square', count(*) from books
where rule_complete_square
union all
select 3, 'and positive net earned premium every year', count(*) from books
where rule_complete_square and rule_positive_premium
union all
select 4, 'and positive paid in every known cell', count(*) from books
where rule_complete_square and rule_complete_triangle
  and rule_positive_premium and rule_positive_known_paid
order by step
