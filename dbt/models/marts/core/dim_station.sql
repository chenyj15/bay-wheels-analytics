-- Type 2 station dimension: one row per (station_id, station_name) version.
-- Capacity comes from the latest GBFS snapshot, matched on short_name first and on an exact
-- (case-insensitive) name match second; gbfs_match records which rule matched, if any.
with versions as (
    select * from {{ ref('int_station_versions') }}
),

gbfs as (
    select * from {{ ref('stg_station_information') }}
),

latest as (
    select station_id, station_name from versions where next_first_seen_at is null
),

by_short_name as (
    select l.station_id, g.gbfs_station_id, g.capacity, 'short_name' as gbfs_match
    from latest as l
    join gbfs as g on g.short_name = l.station_id
    qualify row_number() over (partition by l.station_id order by g.gbfs_station_id) = 1
),

by_name as (
    select l.station_id, g.gbfs_station_id, g.capacity, 'name' as gbfs_match
    from latest as l
    join gbfs as g on lower(g.name) = lower(l.station_name)
    where l.station_id not in (select station_id from by_short_name)
      and g.gbfs_station_id not in (select gbfs_station_id from by_short_name)
    qualify count(*) over (partition by l.station_id) = 1
),

matched as (
    select * from by_short_name
    union all
    select * from by_name
)

select
    md5(v.station_id || '|' || v.station_name)                    as station_key,
    v.station_id,
    v.station_name,
    v.version_number,
    case when v.version_number = 1 then timestamp '1900-01-01'
         else v.first_seen_at end                                 as valid_from,
    coalesce(v.next_first_seen_at, timestamp '9999-12-31')        as valid_to,
    v.next_first_seen_at is null                                  as is_current,
    v.first_seen_at,
    v.last_seen_at,
    v.n_events                                                    as n_trip_events,
    round(v.latitude, 6)                                          as latitude,
    round(v.longitude, 6)                                         as longitude,
    {{ region_from_coords('v.latitude', 'v.longitude') }}         as region,
    m.capacity,
    m.gbfs_station_id,
    m.gbfs_match
from versions as v
left join matched as m using (station_id)
