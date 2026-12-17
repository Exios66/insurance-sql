-- 40_backtest.sql
-- Score the 2007 reserve estimates against what was actually paid by 2016.
-- Requires stg_cells, dq_triangle, and cl_by_triangle (built on the clean triangles).

create or replace table bt_triangle as
with actual as (
    select tri_id,
           sum(paid_cum) filter (where lag = 10)                              as actual_ultimate,
           sum(paid_cum) filter (where is_known and cal_year = 2007)         as paid_2007,
           sum(premium_net) filter (where lag = 1)                          as premium_10y
    from stg_cells group by tri_id
)
select d.tri_id, d.company, d.lob,
       a.premium_10y, c.paid_to_date, c.ultimate as cl_ultimate, a.actual_ultimate,
       c.reserve                                   as cl_reserve,
       a.actual_ultimate - c.paid_to_date          as actual_reserve,
       c.mack_se,
       c.mack_se / nullif(c.reserve, 0)            as mack_cv,
       (c.reserve - (a.actual_ultimate - c.paid_to_date)) / a.premium_10y as error_pct_premium,
       -- Probability integral transform: where the actual outcome falls in the predicted
       -- distribution. If the intervals are calibrated, these are uniform on [0, 1].
       lognorm_cdf(a.actual_ultimate - c.paid_to_date, c.reserve, c.mack_se) as pit
from dq_triangle d
join actual a using (tri_id)
join cl_by_triangle c using (tri_id)
where d.passes_all and c.reserve > 0 and c.mack_se > 0;

-- Headline by line of business.
create or replace view bt_by_lob as
select lob,
       count(*)                                                        as triangles,
       round(median(error_pct_premium) * 100, 1)                       as median_error_pct_of_premium,
       round(avg((pit between 0.025 and 0.975)::int) * 100, 0)         as pct_in_95_interval,
       round(avg((pit between 0.25 and 0.75)::int) * 100, 0)           as pct_in_50_interval,
       round(avg((pit > 0.975)::int) * 100, 0)                         as pct_above_interval,
       round(avg((pit < 0.025)::int) * 100, 0)                         as pct_below_interval
from bt_triangle
group by rollup (lob)
order by lob nulls last;

-- PIT histogram in deciles: the calibration picture (flat = calibrated).
create or replace view bt_pit_deciles as
select least(floor(pit * 10), 9)::int as decile, count(*) as triangles
from bt_triangle group by 1 order by 1;
