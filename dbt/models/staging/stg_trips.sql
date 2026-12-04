-- Typed view over raw.trips. Nothing is dropped here: a value that does not parse becomes
-- NULL and is caught by the checks in int_trips_checked.
select
    nullif(trim(ride_id), '')                              as ride_id,
    lower(nullif(trim(rideable_type), ''))                 as rideable_type,
    try_cast(nullif(trim(started_at), '') as timestamp)    as started_at,
    try_cast(nullif(trim(ended_at), '') as timestamp)      as ended_at,
    nullif(trim(start_station_name), '')                   as start_station_name,
    nullif(trim(start_station_id), '')                     as start_station_id,
    nullif(trim(end_station_name), '')                     as end_station_name,
    nullif(trim(end_station_id), '')                       as end_station_id,
    try_cast(start_lat as double)                          as start_lat,
    try_cast(start_lng as double)                          as start_lng,
    try_cast(end_lat as double)                            as end_lat,
    try_cast(end_lng as double)                            as end_lng,
    lower(nullif(trim(member_casual), ''))                 as member_casual,
    started_at                                             as started_at_raw,
    ended_at                                               as ended_at_raw,
    _source_file,
    _batch_id,
    _loaded_at
from {{ source('raw', 'trips') }}
