-- Each method's point reserve on the original data (no bootstrap), one row per book that
-- passes the quality rules. Estimation only: no outcome is read.
--   cl          paid chain-ladder: sum of ultimate - paid to date
--   bf          Bornhuetter-Ferguson: sum of P_i * ELR_i * (1 - 1 / CDF_i), with the
--               a priori of other companies' books and no a-priori uncertainty
--   bf_line_lr  the same with a single line loss ratio for every accident year
--   cc          Cape Cod, decay 0.75; cc_decay1 with decay 1
--   carried     the reserve the insurer carried (incurred less paid)

with years as (
    select * from {{ ref('fct_reserve_apriori') }}
),

totals as (
    select
        triangle_id,
        any_value(company_code)                                                   as company_code,
        any_value(lob)                                                            as lob,
        sum(premium)                                                              as premium_total,
        sum(cl_ultimate - paid_to_date)                                           as cl_reserve,
        sum(premium * apriori_loss_ratio * (1 - 1 / cdf_to_ultimate))             as bf_reserve,
        sum(premium * line_loss_ratio * (1 - 1 / cdf_to_ultimate))                as bf_line_lr_reserve,
        sum(premium * cc_loss_ratio * (1 - 1 / cdf_to_ultimate))                  as cc_reserve,
        sum(premium * cc_loss_ratio_decay1 * (1 - 1 / cdf_to_ultimate))           as cc_decay1_reserve,
        count(*)                                                                  as n_accident_years
    from years
    group by triangle_id
)

select
    t.*,
    c.carried_reserve
from totals as t
left join {{ ref('fct_carried_reserve') }} as c on t.triangle_id = c.triangle_id
