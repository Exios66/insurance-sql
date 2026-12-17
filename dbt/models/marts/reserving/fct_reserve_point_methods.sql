-- Deterministic Bornhuetter-Ferguson and Cape Cod on the original fit, one row per
-- estimable CAS book and accident year: BF with the a priori ELR0 and the paid
-- chain-ladder CDFs, Cape Cod with the actual diagonal (decay cape_cod_decay). They
-- check the SQL against `chainladder` and give point errors; the contrasts use the
-- bootstrap versions (int_bootstrap__method_draws). Estimation only.

with years as (
    select
        r.triangle_id,
        r.accident_year,
        r.latest_lag,
        r.paid_to_date,
        r.cdf_to_ultimate,
        1 / r.cdf_to_ultimate                                            as share_paid,
        a.premium,
        a.elr0
    from {{ ref('fct_reserve_by_accident_year') }} as r
    inner join {{ ref('int_bf__apriori') }} as a
        on a.triangle_id = r.triangle_id and a.accident_year = r.accident_year
),

cape_cod as (
    select
        i.triangle_id,
        i.accident_year,
        sum({{ var('cape_cod_decay') }} ^ abs(i.accident_year - j.accident_year) * j.paid_to_date)
            / sum({{ var('cape_cod_decay') }} ^ abs(i.accident_year - j.accident_year) * j.premium * j.share_paid)
                                                                         as cc_elr
    from years as i
    inner join years as j on j.triangle_id = i.triangle_id
    group by i.triangle_id, i.accident_year
)

select
    y.triangle_id,
    y.accident_year,
    y.latest_lag,
    y.premium,
    y.paid_to_date,
    y.cdf_to_ultimate,
    y.elr0,
    y.paid_to_date + y.premium * y.elr0 * (1 - y.share_paid)             as bf_ultimate,
    y.premium * y.elr0 * (1 - y.share_paid)                              as bf_reserve,
    c.cc_elr,
    y.paid_to_date + y.premium * c.cc_elr * (1 - y.share_paid)           as cc_ultimate,
    y.premium * c.cc_elr * (1 - y.share_paid)                            as cc_reserve
from years as y
inner join cape_cod as c on c.triangle_id = y.triangle_id and c.accident_year = y.accident_year
