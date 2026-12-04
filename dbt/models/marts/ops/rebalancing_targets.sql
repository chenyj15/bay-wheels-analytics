-- Published plan: start-of-day bike targets per station and day type, fit on the last
-- `profile_weeks` of history (see the fit_start_targets macro). need_bikes / need_docks
-- are the `target_quantile` drawdown and runup, i.e. how hard a typical bad day pulls.
{% set q = var('target_quantile') %}
{% set thr = var('flow_class_threshold') %}

with days as (
    select d.*, s.capacity
    from {{ ref('rebalancing_station_day') }} as d
    left join {{ ref('dim_station') }} as s on s.station_id = d.station_id and s.is_current
),

bounds as (
    select max(date_day) as profile_end_date from days
),

recent as (
    select d.*
    from days as d
    cross join bounds as b
    where d.date_day > b.profile_end_date - {{ var('profile_weeks') * 7 }}
),

stats as (
    select
        station_id,
        day_type,
        count(*)                                                   as n_days,
        cast(ceil(quantile_cont(drawdown, {{ q }})) as integer)    as need_bikes,
        cast(ceil(quantile_cont(runup, {{ q }})) as integer)       as need_docks,
        median(day_net)                                            as median_day_net,
        avg(abs(day_net))                                          as avg_abs_day_net,
        avg(departures)                                            as avg_departures,
        avg(arrivals)                                              as avg_arrivals
    from recent
    group by 1, 2
),

fitted as (
    {{ fit_start_targets('recent') }}
),

current_station as (
    select station_id, station_name, region, capacity, latitude, longitude
    from {{ ref('dim_station') }}
    where is_current
)

select
    z.station_id,
    c.station_name,
    c.region,
    z.day_type,
    z.n_days,
    c.capacity,
    z.need_bikes,
    z.need_docks,
    f.start_bikes                                                      as recommended_start_bikes,
    round(f.expected_shortfall, 2)                                     as expected_shortfall_bikes,
    round(f.expected_failure_rate, 3)                                  as expected_failure_rate,
    case when c.capacity is null then null
         else z.need_bikes + z.need_docks <= c.capacity end           as feasible_without_midday_visit,
    case when z.median_day_net <= -{{ thr }} then 'drains'
         when z.median_day_net >= {{ thr }} then 'fills'
         else 'balanced' end                                           as flow_class,
    round(z.median_day_net, 1)                                         as median_day_net,
    round(z.avg_abs_day_net, 1)                                        as avg_abs_day_net,
    round(z.avg_departures, 1)                                         as avg_departures,
    round(z.avg_arrivals, 1)                                           as avg_arrivals,
    c.latitude,
    c.longitude,
    b.profile_end_date,
    {{ var('profile_weeks') }}                                         as profile_weeks,
    {{ q }}                                                            as target_quantile
from stats as z
cross join bounds as b
left join fitted as f using (station_id, day_type)
left join current_station as c using (station_id)
