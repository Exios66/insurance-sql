-- 20_quality.sql
-- Data-quality gates. Each rule is a named boolean so the funnel is auditable:
-- we report how many triangles each rule removes instead of silently dropping them.

create or replace table dq_triangle as
with per_tri as (
    select
        tri_id, any_value(company) company, any_value(lob) lob,
        count(*)                                                  as n_cells,
        count(distinct ay)                                        as n_ay,
        min(premium_net)                                          as min_premium,
        min(paid_cum) filter (where is_known)                     as min_known_paid,
        -- cumulative paid should rarely fall; count the cells where it does
        sum(case when paid_cum < prev_paid - 1e-9 then 1 else 0 end) as n_paid_decreases
    from (
        select *, lag(paid_cum) over (partition by tri_id, ay order by lag) as prev_paid
        from stg_cells
    )
    group by tri_id
)
select *,
    n_cells = 100 and n_ay = 10        as rule_complete_square,
    min_premium > 0                    as rule_positive_premium,
    min_known_paid > 0                 as rule_positive_known_paid,
    -- Diagnostic only: cumulative paid can legitimately fall (salvage, subrogation),
    -- so this flag is reported and used as a sensitivity check, not as a filter.
    n_paid_decreases <= 2              as flag_mostly_monotone_paid,
    (n_cells = 100 and n_ay = 10)
      and min_premium > 0
      and min_known_paid > 0           as passes_all
from per_tri;

-- The funnel: how many triangles survive each successive rule.
create or replace view dq_funnel as
select 1 step, 'All triangles in the 2025 database'         as rule, count(*) n from dq_triangle
union all select 2, 'Complete 10x10 square',                       count(*) from dq_triangle where rule_complete_square
union all select 3, '+ positive net earned premium every year',    count(*) from dq_triangle where rule_complete_square and rule_positive_premium
union all select 4, '+ positive paid in every known cell (backtest set)', count(*) from dq_triangle where passes_all
union all select 5, 'Sensitivity subset: <= 2 decreases in cumulative paid', count(*) from dq_triangle where passes_all and flag_mostly_monotone_paid
order by step;
