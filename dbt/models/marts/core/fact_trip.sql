-- One row per valid trip. Station keys point at the station version whose name the trip
-- carries, so a rename never rewrites history.
with trips as (
    select
        *,
        {{ region_from_coords('start_lat', 'start_lng') }} as start_region
    from {{ ref('int_trips_checked') }}
    where reject_reasons is null
),

stations as (
    select station_key, station_id, station_name from {{ ref('dim_station') }}
)

select
    t.ride_id,
    s.station_key                                              as start_station_key,
    e.station_key                                              as end_station_key,
    t.start_station_id,
    t.end_station_id,
    cast(strftime(t.started_at, '%Y%m%d') as integer)          as start_date_key,
    hour(t.started_at)                                         as start_hour,
    {{ hour_key('t.start_region', 't.started_at') }}           as weather_hour_key,
    t.started_at,
    t.ended_at,
    round(t.duration_s / 60.0, 2)                              as duration_min,
    case when t.end_lat is not null and t.end_lng is not null
         then round({{ haversine_km('t.start_lat', 't.start_lng', 't.end_lat', 't.end_lng') }}, 3)
    end                                                        as distance_km,
    t.rideable_type,
    t.member_casual,
    t.start_region,
    t.start_station_id is null                                 as is_dockless_start,
    t.end_station_id is null                                   as is_dockless_end,
    coalesce(t.start_station_id = t.end_station_id, false)     as is_round_trip,
    t._source_file                                             as source_file
from trips as t
left join stations as s
    on s.station_id = t.start_station_id
   and s.station_name = coalesce(t.start_station_name, '(unnamed)')
left join stations as e
    on e.station_id = t.end_station_id
   and e.station_name = coalesce(t.end_station_name, '(unnamed)')
