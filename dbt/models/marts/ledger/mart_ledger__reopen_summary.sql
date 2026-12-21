-- Chapter 11, summed: how many claims reopened, how long they stayed closed first, and
-- how long open episodes lasted, first against reopened. SYNTHETIC ledger.

with episodes as (
    select
        *,
        count(*) filter (where status = 'open') over (partition by claim_id) as open_episodes
    from {{ ref('mart_ledger__status_episodes') }}
),

kinds as (
    select 'first open' as episode_kind, duration_days from episodes
    where status = 'open' and episode_no = 1
    union all
    select 'reopened', duration_days from episodes
    where status = 'open' and episode_no > 1
    union all
    -- a closed episode with an open one after it: the gap before a reopening
    select 'closed before reopening', duration_days from episodes
    where status = 'closed' and ended is not null
)

select
    episode_kind,
    count(*)                                         as episodes,
    quantile_cont(duration_days, 0.5)                as median_days,
    quantile_cont(duration_days, 0.9)                as p90_days,
    (select count(distinct e.claim_id) from episodes as e)  as claims,
    (select count(distinct e.claim_id) from episodes as e where e.open_episodes > 1) as claims_reopened
from kinds
group by episode_kind
order by episode_kind
