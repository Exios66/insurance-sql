{#
  A uniform on (0, 1) for the synthetic claims ledger (M5): field k (0, 1 or 2) of the
  md5 of '<ledger_seed>|<stream>|<key>...', through the same rng_uniform as the ODP
  bootstrap. Each stream names one simulated quantity, so changing how one is drawn
  leaves every other draw as it was. tests/test_ledger.py recomputes some in Python.
#}
{% macro ledger_uniform(stream, keys, k=0) -%}
rng_uniform(md5_number(concat_ws('|', {{ var('ledger_seed') }}, '{{ stream }}', {{ keys | join(', ') }})), {{ k }})
{%- endmacro %}
