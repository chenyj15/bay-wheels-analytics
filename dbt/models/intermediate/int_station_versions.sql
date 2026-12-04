-- Station versions derived from the trip records themselves: one version per
-- (station_id, station_name) pair. Lyft renames and moves stations without publishing a
-- history, so the names that appear in trips are the only record of it.
with events as (
    select start_station_id as station_id, start_station_name as station_name,
           started_at as ts, start_lat as lat, start_lng as lng
    from {{ ref('int_trips_checked') }}
    where reject_reasons is null and start_station_id is not null
    union all
    select end_station_id, end_station_name, ended_at, end_lat, end_lng
    from {{ ref('int_trips_checked') }}
    where reject_reasons is null and end_station_id is not null
),

versions as (
    select
        station_id,
        coalesce(station_name, '(unnamed)') as station_name,
        min(ts)      as first_seen_at,
        max(ts)      as last_seen_at,
        count(*)     as n_events,
        median(lat)  as latitude,
        median(lng)  as longitude
    from events
    group by 1, 2
)

select
    *,
    row_number() over w as version_number,
    lead(first_seen_at) over w as next_first_seen_at
from versions
window w as (partition by station_id order by first_seen_at, station_name)
