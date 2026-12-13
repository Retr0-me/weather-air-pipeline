-- Règle 5 (critique) : les tranches de l'indice européen se suivent sans trou ni chevauchement.
-- Sinon certaines heures n'auraient aucune catégorie, ou en auraient deux (doublons après jointure).
with ordered as (
    select
        aqi_category,
        aqi_min,
        aqi_max,
        lag(aqi_max) over (order by aqi_min) as previous_max
    from {{ ref('european_aqi_bands') }}
)

select *
from ordered
where aqi_min >= aqi_max
   or (previous_max is not null and aqi_min <> previous_max)
