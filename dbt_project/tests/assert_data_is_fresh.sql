{{ config(severity='warn') }}
-- Règle 4 (avertissement) : la donnée la plus récente ne doit pas dater de plus de
-- `freshness_max_days` jours. Sinon, l'ingestion quotidienne ne tourne probablement plus.
select max(day) as latest_day
from {{ ref('mart_daily_city') }}
having max(day) < cast(now() at time zone 'UTC' as date) - {{ var('freshness_max_days') }}
    or max(day) is null
