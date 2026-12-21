-- One row per claim amount. The file has no claim key, so claim_seq numbers a
-- policy's amounts (largest first) to give the grain a key.

with source as (
    select * from {{ source('fremtpl', 'freMTPL2sev') }}
)

select
    -- the file's own column names, quoted as they are spelled there
    cast("IDpol" as bigint)                                                         as policy_id,
    row_number() over (partition by cast("IDpol" as bigint) order by "ClaimAmount" desc) as claim_seq,
    cast("ClaimAmount" as double)                                                   as claim_amount
from source
