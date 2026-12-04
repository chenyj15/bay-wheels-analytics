select
    {{ hour_key('region', 'hour_ts') }}                           as weather_hour_key,
    region,
    hour_ts,
    cast(strftime(hour_ts, '%Y%m%d') as integer)                  as date_key,
    hour(hour_ts)                                                 as hour,
    round(temperature_c, 1)                                       as temperature_c,
    round(precipitation_mm, 2)                                    as precipitation_mm,
    round(wind_speed_kmh, 1)                                      as wind_speed_kmh,
    weather_code,
    coalesce(precipitation_mm >= {{ var('rain_threshold_mm') }}, false) as is_rain_hour
from {{ ref('stg_weather_hourly') }}
