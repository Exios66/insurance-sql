-- Chapter 11. When do claims reopen, and for how long?
-- Gaps and islands: a claim's status versions, in order, fall into runs of one status.
-- The difference between a row's number among all its claim's versions and its number
-- among the versions with the same status is constant within a run, so it names the
-- run. A reassignment starts a new version but not a new episode.
-- The ledger is SYNTHETIC: how often and how long claims reopen describes the
-- generator, not real claims handling.

with numbered as (
    select
        *,
        row_number() over (partition by claim_id order by valid_from)
          - row_number() over (partition by claim_id, status order by valid_from) as island
    from {{ ref('dim_ledger__claim_status_scd2') }}
),

episodes as (
    select
        claim_id,
        status,
        min(valid_from)                                as started,
        -- the end of the island's last version; null while it is current
        case when bool_or(valid_to is null) then null else max(valid_to) end as ended,
        count(*)                                       as versions
    from numbered
    group by claim_id, status, island
)

select
    claim_id,
    row_number() over (partition by claim_id order by started) as episode_no,
    status,
    started,
    ended,
    ended - started                                            as duration_days,
    versions
from episodes
