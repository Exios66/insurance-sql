-- Chapter 11. When do claims reopen, and for how long?
-- Reads: ledger_status
-- Gaps and islands: a claim's status versions, in order, fall into runs of one status.
-- A row's number among all its claim's versions, less its number among the versions
-- with the same status, is constant within a run, so it names the run (the ROW_NUMBER
-- difference trick). A reassignment starts a new version but not a new episode.
-- Then duration percentiles by kind of episode.
-- The ledger is SYNTHETIC: how often and how long claims reopen describes the
-- generator, not real claims handling.

with numbered as (
    select
        *,
        row_number() over (partition by claim_id order by valid_from)
          - row_number() over (partition by claim_id, status order by valid_from) as island
    from ledger_status
),

islands as (
    select
        claim_id,
        status,
        min(valid_from)                                                       as started,
        -- the end of the island's last version; null while it is current
        case when bool_or(valid_to is null) then null else max(valid_to) end  as ended
    from numbered
    group by claim_id, status, island
),

episodes as (
    select
        claim_id,
        status,
        row_number() over (partition by claim_id order by started)            as episode_no,
        ended - started                                                       as duration_days,
        ended,
        count(*) filter (where status = 'open') over (partition by claim_id)  as open_episodes
    from islands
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
    count(*)                                          as episodes,
    quantile_cont(duration_days, 0.5)                 as median_days,
    quantile_cont(duration_days, 0.9)                 as p90_days,
    (select count(distinct e.claim_id) from episodes as e)   as claims,
    (select count(distinct e.claim_id) from episodes as e where e.open_episodes > 1) as claims_reopened
from kinds
group by episode_kind
order by episode_kind
