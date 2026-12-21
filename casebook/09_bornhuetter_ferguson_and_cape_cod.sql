-- Chapter 9. Does a premium-anchored method give a different reserve?
-- Reads: reserve_by_accident_year, cas_cells
-- Bornhuetter-Ferguson and Cape Cod beside chain-ladder, on every book that passes
-- the quality rules, from what was known at 31 December 2007. Both keep chain-ladder's
-- development pattern but anchor the unpaid part to premium:
--   reserve_i = premium_i * ELR_i * (1 - 1 / CDF_i)
--   BF         ELR_i is the median loss ratio of the other companies' books in the
--              line, same accident year (leave the company out)
--   BF, line   the same with each book's all-years ratio, one per book
--   Cape Cod   ELR_i is the book's own: sum_j w_ij C_j / sum_j w_ij P_j / CDF_j, with
--              Gluck's decay weights w_ij = 0.75^|i - j| (and 1, unweighted)
-- The warehouse scores all of them on the same outcomes, with bootstrap intervals.

with books as (
    -- complete triangle, positive premium and positive paid in every known cell
    select triangle_id, any_value(company_code) as company_code, any_value(lob) as lob
    from cas_cells
    where is_known
    group by triangle_id
    having count(*) = 55
       and count(distinct (accident_year, dev_lag)) = 55  -- noqa: ST08, LT06
       and count(distinct accident_year) = 10
       and count(*) filter (where premium_net is null) = 0
       and min(premium_net) > 0
       and count(*) filter (where paid_cumulative is null) = 0
       and min(paid_cumulative) > 0
),

years as (
    select
        b.triangle_id,
        b.company_code,
        b.lob,
        a.accident_year,
        a.paid_to_date,
        a.cdf_to_ultimate,
        a.ultimate                    as cl_ultimate,
        c.premium_net                 as premium,   -- each year's premium, from its lag-1 cell
        a.ultimate / c.premium_net    as loss_ratio
    from books as b
    inner join reserve_by_accident_year as a using (triangle_id)
    inner join cas_cells as c
      on a.triangle_id = c.triangle_id and a.accident_year = c.accident_year
     and c.dev_lag = 1
),

book_ratios as (
    select triangle_id, any_value(company_code) as company_code, any_value(lob) as lob,
           sum(cl_ultimate) / sum(premium) as book_loss_ratio
    from years
    group by triangle_id
),

apriori as (
    select y.triangle_id, y.accident_year, median(o.loss_ratio) as apriori_loss_ratio
    from years as y
    inner join years as o
      on y.lob = o.lob and y.accident_year = o.accident_year
     and y.company_code <> o.company_code
    group by y.triangle_id, y.accident_year
),

line_apriori as (
    select b.triangle_id, median(o.book_loss_ratio) as line_loss_ratio
    from book_ratios as b
    inner join book_ratios as o on b.lob = o.lob and b.company_code <> o.company_code
    group by b.triangle_id
),

cape_cod as (
    select
        i.triangle_id,
        i.accident_year,
        sum(0.75 ^ abs(i.accident_year - j.accident_year) * j.paid_to_date)
            / sum(0.75 ^ abs(i.accident_year - j.accident_year) * j.premium / j.cdf_to_ultimate)
                                                                        as cc_loss_ratio,
        sum(j.paid_to_date) / sum(j.premium / j.cdf_to_ultimate)       as cc_loss_ratio_decay1
    from years as i
    inner join years as j on i.triangle_id = j.triangle_id
    group by i.triangle_id, i.accident_year
)

select
    y.triangle_id,
    any_value(y.lob)                                                         as lob,
    sum(y.premium)                                                           as premium_total,
    sum(y.cl_ultimate - y.paid_to_date)                                      as cl_reserve,
    sum(y.premium * a.apriori_loss_ratio * (1 - 1 / y.cdf_to_ultimate))      as bf_reserve,
    sum(y.premium * la.line_loss_ratio * (1 - 1 / y.cdf_to_ultimate))       as bf_line_lr_reserve,
    sum(y.premium * cc.cc_loss_ratio * (1 - 1 / y.cdf_to_ultimate))         as cc_reserve,
    sum(y.premium * cc.cc_loss_ratio_decay1 * (1 - 1 / y.cdf_to_ultimate))  as cc_decay1_reserve
from years as y
inner join apriori as a using (triangle_id, accident_year)
inner join line_apriori as la using (triangle_id)
inner join cape_cod as cc using (triangle_id, accident_year)
group by y.triangle_id
order by y.triangle_id
