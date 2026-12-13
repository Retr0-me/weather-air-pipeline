-- Une ligne par ville et par heure UTC : JSON déplié, colonnes typées et renommées avec leur unité.
with responses as (
    select location_id, day, ingested_at, payload
    from {{ source('raw', 'openmeteo_responses') }}
    where source = 'weather'
),

unnested as (
    -- DuckDB déplie les listes de même longueur en parallèle : la i-ème heure reste alignée
    -- avec la i-ème valeur de chaque variable.
    select
        location_id,
        day,
        ingested_at,
        unnest(json_extract_string(payload, '$.hourly.time[*]')) as time_utc,
        unnest(json_extract(payload, '$.hourly.temperature_2m[*]')) as temperature_2m,
        unnest(json_extract(payload, '$.hourly.relative_humidity_2m[*]')) as relative_humidity_2m,
        unnest(json_extract(payload, '$.hourly.precipitation[*]')) as precipitation,
        unnest(json_extract(payload, '$.hourly.wind_speed_10m[*]')) as wind_speed_10m,
        unnest(json_extract(payload, '$.hourly.cloud_cover[*]')) as cloud_cover
    from responses
)

select
    location_id,
    strptime(time_utc, '%Y-%m-%dT%H:%M') as observed_at_utc,
    day as observed_date_utc,
    try_cast(temperature_2m as double) as temperature_c,
    try_cast(relative_humidity_2m as double) as relative_humidity_pct,
    try_cast(precipitation as double) as precipitation_mm,
    try_cast(wind_speed_10m as double) as wind_speed_kmh,
    try_cast(cloud_cover as double) as cloud_cover_pct,
    ingested_at
from unnested
