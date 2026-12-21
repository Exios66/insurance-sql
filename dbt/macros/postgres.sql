{# After-build statistics for Postgres (dbt_project.yml); DuckDB needs none. #}
{% macro analyze_on_postgres() %}
  {%- if target.type == 'postgres' and config.get('materialized') in ('table', 'incremental') -%}
    analyze {{ this }}
  {%- endif -%}
{% endmacro %}
