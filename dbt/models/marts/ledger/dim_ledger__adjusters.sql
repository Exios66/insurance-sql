-- SYNTHETIC adjusters for the claims ledger (M5): `ledger_adjusters` of them, numbered.
select
    adjuster_id,
    'Adjuster ' || lpad(adjuster_id::varchar, 2, '0') as adjuster_name
from range(1, {{ var('ledger_adjusters') }} + 1) as t(adjuster_id)  -- noqa: AL05
