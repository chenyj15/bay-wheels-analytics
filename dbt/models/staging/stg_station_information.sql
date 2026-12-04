-- Latest GBFS snapshot only. GBFS describes stations as they are now, so capacity is a
-- current attribute and is applied to history as an approximation (see docs/DESIGN.md).
with latest as (
    select max(snapshot_at) as snapshot_at from {{ source('raw', 'station_information') }}
)

select
    s.gbfs_station_id,
    nullif(trim(s.short_name), '') as short_name,
    trim(s.name)                   as name,
    s.lat,
    s.lon,
    s.capacity,
    s.region_id,
    s.snapshot_at
from {{ source('raw', 'station_information') }} as s
join latest using (snapshot_at)
