-- Référentiel des villes suivies, déduit des réponses (coordonnées de la dernière ingestion).
select
    location_id,
    latitude,
    longitude
from {{ source('raw', 'openmeteo_responses') }}
qualify row_number() over (partition by location_id order by ingested_at desc) = 1
