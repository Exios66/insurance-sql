-- Chapter 12. Does any adjuster's typical payment stand out from the others?
-- Reads: ledger_transactions
-- A robust z-score: each adjuster's median payment against the median of all the
-- adjusters' medians, scaled by their median absolute deviation (MAD). The factor
-- 0.6745 makes it comparable to a normal z-score; 3.5 is the usual flag (Iglewicz &
-- Hoaglin 1993). The ledger is SYNTHETIC and assigns adjusters at random, so this is a
-- pattern demonstration only: any flag would measure the generator.

with per_adjuster as (
    select
        adjuster_id,
        count(*)                 as payments,
        median(amount::double)   as median_payment
    from ledger_transactions
    where transaction_type = 'payment'
    group by adjuster_id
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
    p.payments,
    p.median_payment,
    c.centre                                                              as median_of_medians,
    s.mad,
    round(0.6745 * (p.median_payment - c.centre) / nullif(s.mad, 0), 12)  as robust_z
from per_adjuster as p
cross join centre as c
cross join spread as s
order by p.adjuster_id
