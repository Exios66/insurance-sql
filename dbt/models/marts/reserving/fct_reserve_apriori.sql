-- The premium-anchored inputs of Bornhuetter-Ferguson and Cape Cod, one row per accident
-- year of every book that passes the quality rules (preregistration, M3b and
-- Amendment 1). Everything here is known at the valuation date: premium, paid to date
-- and the paid chain-ladder ultimates of other books.
--   apriori_loss_ratio  BF: median over the line's other quality books (another
--                       company) of chain-ladder ultimate / premium, same accident year
--   line_loss_ratio     BF sensitivity: the same median of each book's all-years ratio
--   apriori_sigma       spread of the a priori, 1.4826 x the median absolute deviation
--                       of log loss ratios from their line-and-year median; pooled over
--                       every line when a line has fewer than 10 other books
--   cc_loss_ratio       Cape Cod: the book's own loss ratio, Gluck's decay of 0.75
--   cc_loss_ratio_decay1  Cape Cod sensitivity: decay 1 (unweighted)

with books as (
    select triangle_id, company_code, lob
    from {{ ref('int_quality__triangle_rules') }}
    where passes_quality
),

premium as (  -- net earned premium of each accident year, read from its lag-1 cell
    select c.triangle_id, c.accident_year, c.premium_net as premium
    from {{ ref('stg_cas__triangle_cells') }} as c
    where exists (select 1 from books as b where b.triangle_id = c.triangle_id)
      and c.is_known and c.dev_lag = 1
),

years as (
    select
        b.triangle_id,
        b.company_code,
        b.lob,
        a.accident_year,
        a.latest_lag,
        a.paid_to_date,
        a.cdf_to_ultimate,
        a.ultimate                         as cl_ultimate,
        p.premium,
        a.ultimate / p.premium             as loss_ratio
    from books as b
    inner join {{ ref('fct_reserve_by_accident_year') }} as a on b.triangle_id = a.triangle_id
    inner join premium as p
        on a.triangle_id = p.triangle_id and a.accident_year = p.accident_year
),

book_ratios as (
    select triangle_id, any_value(company_code) as company_code, any_value(lob) as lob,
           sum(cl_ultimate) / sum(premium) as book_loss_ratio
    from years
    group by triangle_id
),

-- leave the company out: every other company's book in the line, same accident year
apriori as (
    select
        y.triangle_id,
        y.accident_year,
        median(o.loss_ratio)               as apriori_loss_ratio,
        count(*)                           as n_other_books
    from years as y
    inner join years as o
        on  y.lob = o.lob
        and y.accident_year = o.accident_year
        and y.company_code <> o.company_code
    group by y.triangle_id, y.accident_year
),

line_apriori as (
    select b.triangle_id, median(o.book_loss_ratio) as line_loss_ratio
    from book_ratios as b
    inner join book_ratios as o on b.lob = o.lob and b.company_code <> o.company_code
    group by b.triangle_id
),

deviations as (
    select
        lob,
        ln(loss_ratio) - median(ln(loss_ratio)) over (partition by lob, accident_year) as deviation
    from years
),

line_sigma as (
    select lob, 1.4826 * median(abs(deviation)) as sigma, count(*) as n_ratios
    from deviations
    group by lob
),

pooled_sigma as (
    select 1.4826 * median(abs(deviation)) as sigma from deviations
),

line_books as (
    select lob, count(*) as n_books from books group by lob
),

-- Cape Cod (Gluck 1997): ELR_i = sum_j w_ij C_j / sum_j w_ij P_j / CDF_j, w_ij = decay^|i-j|
cape_cod as (
    select
        i.triangle_id,
        i.accident_year,
        sum(0.75 ^ abs(i.accident_year - j.accident_year) * j.paid_to_date)
            / sum(0.75 ^ abs(i.accident_year - j.accident_year) * j.premium / j.cdf_to_ultimate)
                                                                         as cc_loss_ratio,
        sum(j.paid_to_date) / sum(j.premium / j.cdf_to_ultimate)          as cc_loss_ratio_decay1
    from years as i
    inner join years as j on i.triangle_id = j.triangle_id
    group by i.triangle_id, i.accident_year
)

select
    y.triangle_id,
    y.company_code,
    y.lob,
    y.accident_year,
    y.latest_lag,
    y.premium,
    y.paid_to_date,
    y.cdf_to_ultimate,
    y.cl_ultimate,
    a.apriori_loss_ratio,
    a.n_other_books,
    la.line_loss_ratio,
    lb.n_books - 1 < 10                                     as sigma_is_pooled,
    case when lb.n_books - 1 < 10 then ps.sigma else ls.sigma end as apriori_sigma,
    cc.cc_loss_ratio,
    cc.cc_loss_ratio_decay1
from years as y
inner join apriori as a on y.triangle_id = a.triangle_id and y.accident_year = a.accident_year
inner join line_apriori as la on y.triangle_id = la.triangle_id
inner join line_books as lb on y.lob = lb.lob
inner join line_sigma as ls on y.lob = ls.lob
cross join pooled_sigma as ps
inner join cape_cod as cc on y.triangle_id = cc.triangle_id and y.accident_year = cc.accident_year
