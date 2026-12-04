-- Every raw trip line with its validation result. reject_reasons is NULL for a valid trip,
-- otherwise a comma-separated list of reason codes; primary_reason is the first of them.
-- Downstream, fact_trip takes the valid rows and trip_quarantine takes the rest, so every
-- raw line ends up in exactly one of the two (tests/assert_trip_accounting.sql).
{% set a = var('service_area') %}

with typed as (
    select
        *,
        date_diff('second', started_at, ended_at) as duration_s,
        -- Deterministic winner among rows sharing a ride_id: earliest load, then file name,
        -- then content, so a re-delivered trip never replaces the original.
        row_number() over (
            partition by ride_id
            order by _loaded_at, _source_file, started_at_raw, ended_at_raw,
                     start_station_id, end_station_id, rideable_type, member_casual
        ) as ride_id_rank
    from {{ ref('stg_trips') }}
),

checked as (
    select
        *,
        nullif(concat_ws(',',
            case when ride_id is null then 'missing_ride_id' end,
            case when started_at is null or ended_at is null then 'unparseable_timestamp' end,
            case when ride_id is not null and ride_id_rank > 1 then 'duplicate_ride_id' end,
            case when duration_s <= 0 then 'non_positive_duration' end,
            case when duration_s > 86400 then 'duration_over_24h' end,
            case when duration_s between 1 and 59 then 'duration_under_60s' end,
            case when rideable_type is null
                   or rideable_type not in ({{ sql_list(var('accepted_rideable_types')) }})
                 then 'unknown_rideable_type' end,
            case when member_casual is null or member_casual not in ('member', 'casual')
                 then 'unknown_member_type' end,
            case when start_lat is null or start_lng is null
                   or start_lat not between {{ a.min_lat }} and {{ a.max_lat }}
                   or start_lng not between {{ a.min_lng }} and {{ a.max_lng }}
                 then 'invalid_start_location' end,
            case when end_lat is not null and end_lng is not null
                  and (end_lat not between {{ a.min_lat }} and {{ a.max_lat }}
                       or end_lng not between {{ a.min_lng }} and {{ a.max_lng }})
                 then 'invalid_end_location' end
        ), '') as reject_reasons
    from typed
)

select
    *,
    split_part(reject_reasons, ',', 1) as primary_reason,
    coalesce(split_part(reject_reasons, ',', 1) in ({{ sql_list(var('hard_error_reasons')) }}), false)
        as is_hard_error,
    -- Month the file covers, from Lyft's YYYYMM-... file name (NULL if the name differs).
    cast(try_strptime(left(_source_file, 6), '%Y%m') as date) as source_month
from checked
