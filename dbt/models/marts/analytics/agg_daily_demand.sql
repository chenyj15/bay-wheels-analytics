with daily as (
    select
        start_date_key                                           as date_key,
        count(*)                                                 as trips,
        count(*) filter (where member_casual = 'member')         as member_trips,
        count(*) filter (where member_casual = 'casual')         as casual_trips,
        count(*) filter (where rideable_type = 'electric_bike')  as electric_trips,
        round(avg(duration_min), 2)                              as avg_duration_min,
        round(median(duration_min), 2)                           as median_duration_min
    from {{ ref('fact_trip') }}
    group by 1
),

sf_weather as (
    select
        date_key,
        round(max(temperature_c), 1)                 as sf_max_temp_c,
        round(sum(precipitation_mm), 1)              as sf_precip_mm,
        count(*) filter (where is_rain_hour)         as sf_rain_hours
    from {{ ref('dim_weather_hour') }}
    where region = 'San Francisco'
    group by 1
)

select
    d.date_key,
    d.date_day,
    d.day_type,
    d.is_holiday,
    coalesce(t.trips, 0)           as trips,
    coalesce(t.member_trips, 0)    as member_trips,
    coalesce(t.casual_trips, 0)    as casual_trips,
    coalesce(t.electric_trips, 0)  as electric_trips,
    t.avg_duration_min,
    t.median_duration_min,
    w.sf_max_temp_c,
    w.sf_precip_mm,
    w.sf_rain_hours
from {{ ref('dim_date') }} as d
left join daily as t using (date_key)
left join sf_weather as w using (date_key)
where d.in_trip_range
