-- Point Bornhuetter-Ferguson and Cape Cod, summed to a book and scored against the
-- paid outcome. They check the deterministic formulas and are reported as point
-- errors. They do not enter the E1 or E2 interval-score contrasts.

with points as (
    select
        triangle_id,
        sum(bf_reserve) as bf_reserve,
        sum(cc_reserve) as cc_reserve
    from {{ ref('fct_reserve_point_methods') }}
    group by triangle_id
),

books as (
    select
        s.triangle_id,
        s.company_code,
        s.premium_net_total,
        s.estimated_reserve as chain_ladder_reserve,
        s.actual_reserve,
        p.bf_reserve,
        p.cc_reserve
    from {{ ref('fct_reserve_backtest') }} as s
    inner join points as p on p.triangle_id = s.triangle_id
    where s.is_scored
)

select
    triangle_id,
    company_code,
    premium_net_total,
    chain_ladder_reserve,
    actual_reserve,
    'bf_point' as method,
    bf_reserve as estimate,
    (bf_reserve - actual_reserve) / premium_net_total                  as error_per_premium,
    (bf_reserve - actual_reserve) / chain_ladder_reserve               as error_per_chain_ladder_reserve
from books
union all
select
    triangle_id,
    company_code,
    premium_net_total,
    chain_ladder_reserve,
    actual_reserve,
    'cc_point',
    cc_reserve,
    (cc_reserve - actual_reserve) / premium_net_total,
    (cc_reserve - actual_reserve) / chain_ladder_reserve
from books
