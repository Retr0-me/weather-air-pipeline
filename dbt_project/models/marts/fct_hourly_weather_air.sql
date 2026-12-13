-- Grain : une ville x une heure UTC. Réunit météo et pollution pour l'analyse croisée.
with weather as (
    select * from {{ ref('stg_openmeteo__weather_hourly') }}
),

air as (
    select * from {{ ref('stg_openmeteo__air_quality_hourly') }}
),

bands as (
    select * from {{ ref('european_aqi_bands') }}
)

select
    weather.location_id,
    weather.observed_at_utc,
    weather.observed_date_utc,
    hour(weather.observed_at_utc) as hour_utc,
    weather.temperature_c,
    weather.relative_humidity_pct,
    weather.precipitation_mm,
    weather.wind_speed_kmh,
    weather.cloud_cover_pct,
    air.pm2_5_ugm3,
    air.pm10_ugm3,
    air.no2_ugm3,
    air.o3_ugm3,
    air.european_aqi,
    bands.aqi_category
from weather
left join air
    on weather.location_id = air.location_id
    and weather.observed_at_utc = air.observed_at_utc
left join bands
    on air.european_aqi >= bands.aqi_min
    and air.european_aqi < bands.aqi_max
