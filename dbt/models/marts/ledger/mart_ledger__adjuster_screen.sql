-- Chapter 12. Does any adjuster's typical payment stand out from the others?
-- A robust z-score: each adjuster's median payment against the median of all
-- adjusters' medians, scaled by their median absolute deviation (MAD). 0.6745 makes it
-- comparable to a normal z-score; 3.5 is the usual flag (Iglewicz & Hoaglin 1993).
-- SYNTHETIC ledger, where adjusters are assigned at random: a pattern demonstration
-- only, and any flag here would measure the generator, so none is reported as a
-- finding.

with per_adjuster as (
    select
        t.adjuster_id,
        count(*)                       as payments,
        median(t.amount::double)       as median_payment
    from {{ ref('fct_ledger__transactions') }} as t
    where t.transaction_type = 'payment'
    group by t.adjuster_id
),

centre as (
    select median(median_payment) as centre from per_adjuster
),

spread as (
    select median(abs(p.median_payment - c.centre)) as mad
    from per_adjuster as p cross join centre as c
)

select
    p.adjuster_id,
    a.adjuster_name,
    p.payments,
    p.median_payment,
    c.centre                                              as median_of_medians,
    s.mad,
    round(0.6745 * (p.median_payment - c.centre) / nullif(s.mad, 0), 12) as robust_z
from per_adjuster as p
inner join {{ ref('dim_ledger__adjusters') }} as a using (adjuster_id)
cross join centre as c
cross join spread as s
order by p.adjuster_id
