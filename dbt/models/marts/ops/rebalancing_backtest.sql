-- Out-of-sample check of the targeting rule. Targets are fit on `backtest_train_weeks` and
-- scored on the following `backtest_test_weeks` (the most recent data). Policies:
--   half_full   every station starts at floor(capacity / 2)
--   fitted      fit_start_targets on the training weeks, per station and day type
--   oracle      perfect foresight; its failures are days no start level could survive
-- A station-day fails if it would run empty (drawdown > start) or fill up
-- (runup > capacity - start). shortfall_bikes is what a mid-day visit would have to move.
{% set test_days = var('backtest_test_weeks') * 7 %}
{% set train_days = var('backtest_train_weeks') * 7 %}

with days as (
    select d.*, s.capacity
    from {{ ref('rebalancing_station_day') }} as d
    join {{ ref('dim_station') }} as s on s.station_id = d.station_id and s.is_current
    where s.capacity is not null
),

bounds as (
    select
        max(date_day) - {{ test_days + train_days - 1 }} as train_start,
        max(date_day) - {{ test_days - 1 }}              as test_start,
        max(date_day)                                    as test_end
    from days
),

train as (
    select d.*
    from days as d
    cross join bounds as b
    where d.date_day >= b.train_start and d.date_day < b.test_start
),

holdout as (
    select d.*
    from days as d
    cross join bounds as b
    where d.date_day >= b.test_start
),

fitted as (
    {{ fit_start_targets('train') }}
),

starts as (
    select
        h.station_id, h.date_day, h.day_type, h.capacity, h.drawdown, h.runup,
        cast(floor(h.capacity / 2) as integer)                     as half_full,
        coalesce(f.start_bikes, cast(floor(h.capacity / 2) as integer)) as fitted,
        case when h.drawdown + h.runup <= h.capacity then h.drawdown
             else least(h.capacity, h.drawdown) end                as oracle
    from holdout as h
    left join fitted as f using (station_id, day_type)
),

policies as (
    select 'half_full' as policy, *, half_full as start_bikes from starts
    union all
    select 'fitted', *, fitted from starts
    union all
    select 'oracle', *, oracle from starts
),

outcomes as (
    select
        policy,
        drawdown > start_bikes                                     as empty_event,
        runup > capacity - start_bikes                             as full_event,
        greatest(0, drawdown - start_bikes)
          + greatest(0, runup - (capacity - start_bikes))          as shortfall_bikes
    from policies
)

select
    o.policy,
    count(*)                                                                 as station_days,
    round(avg(case when o.empty_event or o.full_event then 1.0 else 0.0 end), 4) as failure_rate,
    round(avg(case when o.empty_event then 1.0 else 0.0 end), 4)             as empty_rate,
    round(avg(case when o.full_event then 1.0 else 0.0 end), 4)              as full_rate,
    cast(sum(o.shortfall_bikes) as integer)                                  as shortfall_bikes,
    round(avg(o.shortfall_bikes), 3)                                         as shortfall_per_station_day,
    any_value(b.train_start)                                                 as train_start,
    any_value(b.test_start)                                                  as test_start,
    any_value(b.test_end)                                                    as test_end
from outcomes as o
cross join bounds as b
group by o.policy
