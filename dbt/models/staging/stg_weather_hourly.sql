select
    region,
    date_trunc('hour', ts_local) as hour_ts,
    avg(temperature_c)           as temperature_c,
    avg(precipitation_mm)        as precipitation_mm,
    avg(wind_speed_kmh)          as wind_speed_kmh,
    max(weather_code)            as weather_code
from {{ source('raw', 'weather_hourly') }}
group by 1, 2
