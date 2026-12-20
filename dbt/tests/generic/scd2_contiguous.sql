{#-
  Type-2 history checks: for each key, versions in valid_from order must not overlap
  and must leave no gap (each valid_to is the next valid_from), every valid_to is after
  its valid_from, and exactly the last version is open (valid_to null). Fails for every
  version that breaks one of these.
-#}
{% test scd2_contiguous(model, key, valid_from='valid_from', valid_to='valid_to') %}
with ordered as (
    select
        {{ key }} as k,
        {{ valid_from }} as vf,
        {{ valid_to }} as vt,
        lead({{ valid_from }}) over (partition by {{ key }} order by {{ valid_from }}) as next_vf
    from {{ model }}
)
select *
from ordered
where (next_vf is not null and (vt is null or vt <> next_vf))
   or (next_vf is null and vt is not null)
   or (vt is not null and vt <= vf)
{% endtest %}
