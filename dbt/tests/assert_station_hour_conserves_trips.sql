-- The station-hour grid must account for every docked departure and arrival exactly once.
with grid as (
    select sum(departures) as departures, sum(arrivals) as arrivals
    from {{ ref('fct_station_hour') }}
),
facts as (
    select
        count(*) filter (where start_station_id is not null) as departures,
        count(*) filter (where end_station_id is not null)   as arrivals
    from {{ ref('fact_trip') }}
)
select *
from grid, facts
where grid.departures != facts.departures or grid.arrivals != facts.arrivals
