{#- Tests génériques maison (évite une dépendance à dbt_utils, donc pas de `dbt deps` réseau). -#}

{% test value_between(model, column_name, min_value, max_value) %}
-- Plage physiquement plausible : renvoie les lignes hors bornes (les NULL sont ignorés).
select {{ column_name }}
from {{ model }}
where {{ column_name }} is not null
  and ({{ column_name }} < {{ min_value }} or {{ column_name }} > {{ max_value }})
{% endtest %}

{% test unique_combination(model, combination_of_columns) %}
-- Clé composite unique : renvoie les combinaisons présentes plus d'une fois.
select {{ combination_of_columns | join(', ') }}, count(*) as n
from {{ model }}
group by {{ combination_of_columns | join(', ') }}
having count(*) > 1
{% endtest %}
