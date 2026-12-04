-- One row per calendar day from the first trip start to the last trip end.
-- in_trip_range marks complete days: the day's month has a trip file loaded, and the day is
-- not after the last trip start. A monthly file also carries a few trips that started a day
-- or two earlier, and some months may be missing, so the edges and gaps are partial days.
with valid as (
    select started_at, ended_at from {{ ref('int_trips_checked') }} where reject_reasons is null
),

loaded_months as (
    select distinct source_month
    from {{ ref('int_trips_checked') }}
    where reject_reasons is null and source_month is not null
),

bounds as (
    select
        cast(min(started_at) as date) as first_day,
        cast(max(started_at) as date) as last_start_day,
        cast(max(ended_at) as date)   as last_day
    from valid
),

days as (
    select cast(unnest(generate_series(first_day, last_day, interval 1 day)) as date) as date_day
    from bounds
)

select
    cast(strftime(d.date_day, '%Y%m%d') as integer)        as date_key,
    d.date_day,
    year(d.date_day)                                       as year,
    quarter(d.date_day)                                    as quarter,
    month(d.date_day)                                      as month,
    monthname(d.date_day)                                  as month_name,
    day(d.date_day)                                        as day_of_month,
    isodow(d.date_day)                                     as iso_day_of_week,
    dayname(d.date_day)                                    as day_name,
    cast(date_trunc('week', d.date_day) as date)           as week_start,
    cast(date_trunc('month', d.date_day) as date)          as month_start,
    isodow(d.date_day) in (6, 7)                           as is_weekend,
    h.holiday_name is not null                             as is_holiday,
    h.holiday_name,
    case when isodow(d.date_day) in (6, 7) or h.holiday_name is not null
         then 'weekend_holiday' else 'weekday' end         as day_type,
    d.date_day <= b.last_start_day
      and (
          (select count(*) from loaded_months) = 0
          or cast(date_trunc('month', d.date_day) as date) in (select source_month from loaded_months)
      )                                                    as in_trip_range
from days as d
cross join bounds as b
left join {{ ref('us_federal_holidays') }} as h on h.holiday_date = d.date_day
