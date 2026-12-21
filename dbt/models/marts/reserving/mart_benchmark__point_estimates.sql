-- Each method's point estimate on the scored books, against the paid outcome (paid at
-- lag 10 less paid to date), by line and for all lines (ROLLUP). The carried reserve
-- targets the ultimate, not lag 10, so it is a benchmark rather than a fair contest:
-- reserves still unpaid after lag 10 count against it.
--   median_error_pct_of_estimate  median of (estimate - actual) / estimate
--   share_over                    share of books where the estimate exceeded the actual
--   median_error_pct_of_premium   median of (estimate - actual) / net earned premium

with scored as (
    select b.triangle_id, b.lob, b.premium_net_total, b.actual_reserve,
           m.cl_reserve, m.bf_reserve, m.cc_reserve, m.carried_reserve
    from {{ ref('fct_reserve_backtest') }} as b
    inner join {{ ref('fct_reserve_methods') }} as m on b.triangle_id = m.triangle_id
    where b.is_scored
),

-- one row per book and method; a method with no estimate for a book has no row
long as (
    select triangle_id, lob, premium_net_total, actual_reserve, 'paid_cl' as method, cl_reserve as estimate
    from scored where cl_reserve is not null
    union all
    select triangle_id, lob, premium_net_total, actual_reserve, 'paid_bf', bf_reserve
    from scored where bf_reserve is not null
    union all
    select triangle_id, lob, premium_net_total, actual_reserve, 'paid_cc', cc_reserve
    from scored where cc_reserve is not null
    union all
    select triangle_id, lob, premium_net_total, actual_reserve, 'carried', carried_reserve
    from scored where carried_reserve is not null
)

select
    method,
    coalesce(lob, 'all')                                                       as lob,
    grouping(lob) = 1                                                          as is_total,
    count(*)                                                                   as triangles,
    -- an estimate of zero or less has no share to report it as
    median((estimate - actual_reserve) / estimate) filter (where estimate > 0) as median_error_pct_of_estimate,
    count(*) filter (where estimate <= 0)                                      as nonpositive_estimates,
    avg((estimate > actual_reserve)::int)                                      as share_over,
    median((estimate - actual_reserve) / premium_net_total)                    as median_error_pct_of_premium
from long
group by grouping sets ((method, lob), (method))  -- noqa: PRS
