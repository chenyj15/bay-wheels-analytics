-- Dense station x hour grid (zero-filled) over each station's active days.
-- net_flow = arrivals - departures: negative means the station is losing bikes.
with trips as (
    select * from {{ ref('fact_trip') }}
),

stations as (
    select station_id, min(first_seen_at) as first_seen_at, max(last_seen_at) as last_seen_at
    from {{ ref('dim_station') }}
    group by 1
),

grid as (
    select
        station_id,
        unnest(generate_series(
            date_trunc('day', first_seen_at),
            date_trunc('day', last_seen_at) + interval 23 hour,
            interval 1 hour
        )) as hour_ts
    from stations
),

departures as (
    select
        start_station_id as station_id,
        date_trunc('hour', started_at) as hour_ts,
        count(*) as departures,
        count(*) filter (where member_casual = 'member') as departures_member,
        count(*) filter (where rideable_type = 'electric_bike') as departures_electric
    from trips
    where start_station_id is not null
    group by 1, 2
),

arrivals as (
    select end_station_id as station_id, date_trunc('hour', ended_at) as hour_ts, count(*) as arrivals
    from trips
    where end_station_id is not null
    group by 1, 2
)

select
    g.station_id,
    g.hour_ts,
    cast(strftime(g.hour_ts, '%Y%m%d') as integer)            as date_key,
    hour(g.hour_ts)                                           as hour,
    coalesce(d.departures, 0)                                 as departures,
    coalesce(a.arrivals, 0)                                   as arrivals,
    coalesce(a.arrivals, 0) - coalesce(d.departures, 0)       as net_flow,
    coalesce(d.departures_member, 0)                          as departures_member,
    coalesce(d.departures_electric, 0)                        as departures_electric
from grid as g
left join departures as d using (station_id, hour_ts)
left join arrivals as a using (station_id, hour_ts)
