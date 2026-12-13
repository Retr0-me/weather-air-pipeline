-- Grain : une ville x un jour UTC. Indicateurs journaliers et dépassements des seuils OMS.
with hourly as (
    select * from {{ ref('fct_hourly_weather_air') }}
),

daily as (
    select
        location_id,
        observed_date_utc as day,
        count(*) as hours_observed,
        count(pm2_5_ugm3) as hours_with_air_quality,
        round(min(temperature_c), 1) as temperature_min_c,
        round(avg(temperature_c), 1) as temperature_avg_c,
        round(max(temperature_c), 1) as temperature_max_c,
        round(sum(precipitation_mm), 1) as precipitation_total_mm,
        round(avg(wind_speed_kmh), 1) as wind_speed_avg_kmh,
        round(avg(pm2_5_ugm3), 1) as pm2_5_avg_ugm3,
        round(avg(pm10_ugm3), 1) as pm10_avg_ugm3,
        round(avg(no2_ugm3), 1) as no2_avg_ugm3,
        round(max(o3_ugm3), 1) as o3_max_ugm3,
        max(european_aqi) as european_aqi_max
    from hourly
    group by location_id, observed_date_utc
)

select
    daily.*,
    bands.aqi_category as worst_aqi_category,
    daily.pm2_5_avg_ugm3 > {{ var('who_pm25_daily_ugm3') }} as exceeds_who_pm2_5,
    daily.pm10_avg_ugm3 > {{ var('who_pm10_daily_ugm3') }} as exceeds_who_pm10
from daily
left join {{ ref('european_aqi_bands') }} as bands
    on daily.european_aqi_max >= bands.aqi_min
    and daily.european_aqi_max < bands.aqi_max
