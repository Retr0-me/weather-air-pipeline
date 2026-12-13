-- Une ligne par ville et par heure UTC pour les polluants (modèle CAMS via Open-Meteo).
with responses as (
    select location_id, day, ingested_at, payload
    from {{ source('raw', 'openmeteo_responses') }}
    where source = 'air_quality'
),

unnested as (
    select
        location_id,
        day,
        ingested_at,
        unnest(json_extract_string(payload, '$.hourly.time[*]')) as time_utc,
        unnest(json_extract(payload, '$.hourly.pm2_5[*]')) as pm2_5,
        unnest(json_extract(payload, '$.hourly.pm10[*]')) as pm10,
        unnest(json_extract(payload, '$.hourly.nitrogen_dioxide[*]')) as nitrogen_dioxide,
        unnest(json_extract(payload, '$.hourly.ozone[*]')) as ozone,
        unnest(json_extract(payload, '$.hourly.european_aqi[*]')) as european_aqi
    from responses
)

select
    location_id,
    strptime(time_utc, '%Y-%m-%dT%H:%M') as observed_at_utc,
    day as observed_date_utc,
    try_cast(pm2_5 as double) as pm2_5_ugm3,
    try_cast(pm10 as double) as pm10_ugm3,
    try_cast(nitrogen_dioxide as double) as no2_ugm3,
    try_cast(ozone as double) as o3_ugm3,
    try_cast(european_aqi as integer) as european_aqi,
    ingested_at
from unnested
