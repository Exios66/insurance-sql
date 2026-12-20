-- Claim status history as a type-2 slowly changing dimension (SYNTHETIC ledger, M5).
-- Each row is one version of a claim's status and adjuster, valid from valid_from up
-- to, but not including, valid_to; the current version has valid_to null. A new row
-- starts at every change, so a reassignment opens a new version with the same status.
-- dbt tests check that a claim's versions never overlap or leave a gap.

select
    claim_id,
    row_number() over (partition by claim_id order by event_date)  as version,
    status,
    adjuster_id,
    change_reason,
    event_date                                                    as valid_from,
    lead(event_date) over (partition by claim_id order by event_date) as valid_to,
    lead(event_date) over (partition by claim_id order by event_date) is null as is_current
from {{ ref('int_ledger__status_events') }}
