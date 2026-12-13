-- Règle 1 (critique) : on n'ingère que des jours révolus, donc aucune observation ne peut être
-- dans le futur. Une ligne ici signale un bug de fuseau horaire ou de fenêtre de dates.
select location_id, observed_at_utc
from {{ ref('fct_hourly_weather_air') }}
where observed_at_utc >= cast(now() at time zone 'UTC' as date) + interval 1 day
