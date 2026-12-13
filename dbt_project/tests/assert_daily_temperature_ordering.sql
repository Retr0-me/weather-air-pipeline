-- Règle 2 (critique) : cohérence interne des agrégats, min <= moyenne <= max.
-- Une violation signifie une erreur de calcul dans le modèle, pas une donnée bizarre.
select location_id, day, temperature_min_c, temperature_avg_c, temperature_max_c
from {{ ref('mart_daily_city') }}
where temperature_min_c > temperature_avg_c
   or temperature_avg_c > temperature_max_c
