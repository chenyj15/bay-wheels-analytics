-- Each station has exactly one current version, and its versions tile time without gaps
-- or overlaps: every version ends exactly where the next one starts.
with ordered as (
    select
        station_id,
        is_current,
        valid_to,
        lead(valid_from) over (partition by station_id order by version_number) as next_valid_from
    from {{ ref('dim_station') }}
)
select station_id, 'current_count' as problem
from ordered
group by station_id
having count(*) filter (where is_current) != 1
union all
select station_id, 'gap_or_overlap'
from ordered
where next_valid_from is not null and valid_to != next_valid_from
