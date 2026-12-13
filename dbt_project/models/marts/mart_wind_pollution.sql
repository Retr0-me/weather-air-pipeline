-- Question métier : le vent disperse-t-il les particules fines ? PM2.5 moyen par tranche de vent.
with hourly as (
    select *
    from {{ ref('fct_hourly_weather_air') }}
    where wind_speed_kmh is not null and pm2_5_ugm3 is not null
),

banded as (
    select
        location_id,
        case
            when wind_speed_kmh < 10 then 1
            when wind_speed_kmh < 20 then 2
            when wind_speed_kmh < 30 then 3
            else 4
        end as wind_band_order,
        pm2_5_ugm3
    from hourly
)

select
    location_id,
    wind_band_order,
    case wind_band_order
        when 1 then '0-10 km/h'
        when 2 then '10-20 km/h'
        when 3 then '20-30 km/h'
        else '30+ km/h'
    end as wind_band,
    count(*) as hours,
    round(avg(pm2_5_ugm3), 1) as pm2_5_avg_ugm3
from banded
group by location_id, wind_band_order
