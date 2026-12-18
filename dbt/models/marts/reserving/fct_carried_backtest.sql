-- The carried reserve, a point-only benchmark, on the scored books. It is scored
-- first against the insurer's own lag-10 incurred, which includes case reserves and
-- bulk IBNR beyond lag 10, and also against the paid outcome beside chain-ladder.
-- Errors are per unit of premium, because a carried reserve can be zero or negative.

with incurred_at_10 as (
    select
        triangle_id,
        sum(incurred_cumulative) as incurred_at_10
    from {{ ref('stg_cas__triangle_cells') }}
    where dev_lag = {{ var('development_lags') }}
    group by triangle_id
)

select
    s.triangle_id,
    s.company_code,
    s.premium_net_total,
    c.carried_reserve,
    c.carried_bulk_ibnr,
    s.estimated_reserve                                                as chain_ladder_reserve,
    s.actual_reserve                                                   as paid_outcome,
    i.incurred_at_10 - s.paid_to_date                                  as incurred_outcome,
    (c.carried_reserve - (i.incurred_at_10 - s.paid_to_date)) / s.premium_net_total as carried_error_vs_incurred,
    (c.carried_reserve - s.actual_reserve) / s.premium_net_total       as carried_error_vs_paid,
    (s.estimated_reserve - s.actual_reserve) / s.premium_net_total     as chain_ladder_error_vs_paid
from {{ ref('fct_reserve_backtest') }} as s
inner join {{ ref('fct_reserve_carried') }} as c on c.triangle_id = s.triangle_id
inner join incurred_at_10 as i on i.triangle_id = s.triangle_id
where s.is_scored
