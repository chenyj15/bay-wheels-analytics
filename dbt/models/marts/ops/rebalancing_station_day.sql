-- Per station and day, how far the bike count swings if nobody rebalances.
-- With cum(h) = net flow from midnight through hour h:
--   drawdown = max(0, -min cum)  bikes needed at midnight to never run empty
--   runup    = max(0,  max cum)  free docks needed at midnight to never fill up
-- A start of s bikes on a dock of capacity C works that day iff
--   drawdown <= s <= C - runup.
with hourly as (
    select
        station_id,
        date_key,
        hour,
        departures,
        arrivals,
        net_flow,
        sum(net_flow) over (
            partition by station_id, date_key
            order by hour
            rows between unbounded preceding and current row
        ) as cum_net
    from {{ ref('fct_station_hour') }}
)

select
    h.station_id,
    h.date_key,
    d.date_day,
    d.day_type,
    cast(sum(h.departures) as integer)               as departures,
    cast(sum(h.arrivals) as integer)                 as arrivals,
    cast(sum(h.net_flow) as integer)                 as day_net,
    cast(greatest(0, -min(h.cum_net)) as integer)    as drawdown,
    cast(greatest(0, max(h.cum_net)) as integer)     as runup
from hourly as h
join {{ ref('dim_date') }} as d using (date_key)
where d.in_trip_range
group by all
