-- No policy can beat perfect foresight; if one does, the scoring logic is wrong.
with o as (
    select failure_rate, shortfall_bikes from {{ ref('rebalancing_backtest') }} where policy = 'oracle'
)
select b.policy, b.failure_rate, b.shortfall_bikes
from {{ ref('rebalancing_backtest') }} as b
cross join o
where b.policy != 'oracle'
  and (b.failure_rate < o.failure_rate or b.shortfall_bikes < o.shortfall_bikes)
