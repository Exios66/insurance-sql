{#- Fails unless the model has exactly `expected` rows (one row, holding the count). -#}
{% test row_count(model, expected) %}
select count(*) as n_rows
from {{ model }}
having count(*) <> {{ expected }}
{% endtest %}
