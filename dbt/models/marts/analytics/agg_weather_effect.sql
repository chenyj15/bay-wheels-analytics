-- Rain vs dry trip starts, compared within the same region, day type and hour of day, so the
-- comparison is not confounded by rain falling more often at night or on weekends.
with region_hours as (
    select w.region, w.hour_ts, w.hour, w.is_rain_hour, d.day_type
    from {{ ref('dim_weather_hour') }} as w
    join {{ ref('dim_date') }} as d using (date_key)
    where d.in_trip_range
),

starts as (
    select start_region as region, date_trunc('hour', started_at) as hour_ts, count(*) as trips
    from {{ ref('fact_trip') }}
    group by 1, 2
),

joined as (
    select r.*, coalesce(s.trips, 0) as trips
    from region_hours as r
    left join starts as s using (region, hour_ts)
)

select
    region,
    day_type,
    hour,
    count(*) filter (where not is_rain_hour)                  as dry_hours,
    count(*) filter (where is_rain_hour)                      as rain_hours,
    round(avg(trips) filter (where not is_rain_hour), 3)      as avg_trips_dry,
    round(avg(trips) filter (where is_rain_hour), 3)          as avg_trips_rain
from joined
group by all
