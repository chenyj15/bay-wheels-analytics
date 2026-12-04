-- Every raw line is either a fact or a quarantined row, never both and never neither.
with r as (select count(*) as n from {{ source('raw', 'trips') }}),
     f as (select count(*) as n from {{ ref('fact_trip') }}),
     q as (select count(*) as n from {{ ref('trip_quarantine') }})
select r.n as raw_rows, f.n as fact_rows, q.n as quarantined_rows
from r, f, q
where r.n != f.n + q.n
