select
    ride_id,
    primary_reason,
    reject_reasons,
    is_hard_error,
    started_at_raw,
    ended_at_raw,
    rideable_type,
    member_casual,
    start_station_id,
    end_station_id,
    start_lat,
    start_lng,
    end_lat,
    end_lng,
    _source_file as source_file,
    _batch_id    as batch_id,
    _loaded_at   as loaded_at
from {{ ref('int_trips_checked') }}
where reject_reasons is not null
