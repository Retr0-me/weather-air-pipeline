{{ config(severity='warn') }}
-- Règle 3 (avertissement) : chaque jour ingéré doit couvrir 24 heures de météo et au moins
-- 90 % d'heures avec qualité de l'air. Un trou dégrade l'analyse sans la rendre fausse :
-- on signale sans bloquer.
select location_id, day, hours_observed, hours_with_air_quality
from {{ ref('mart_daily_city') }}
where hours_observed < 24
   or hours_with_air_quality < 0.9 * 24
