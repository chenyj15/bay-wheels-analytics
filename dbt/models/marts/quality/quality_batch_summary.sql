with per_file as (
    select
        _source_file                                         as source_file,
        count(*)                                             as raw_rows,
        count(*) filter (where reject_reasons is null)       as accepted_rows,
        count(*) filter (where reject_reasons is not null)   as rejected_rows,
        count(*) filter (where is_hard_error)                as hard_error_rows,
        min(started_at)                                      as first_trip_at,
        max(started_at)                                      as last_trip_at
    from {{ ref('int_trips_checked') }}
    group by 1
),

manifest as (
    select file_name as source_file, rows_rejected_by_parser, loaded_at
    from {{ source('raw', 'load_manifest') }}
    where kind = 'trips' and status in ('loaded', 'replaced')
    qualify row_number() over (partition by file_name order by loaded_at desc) = 1
)

select
    p.source_file,
    p.raw_rows,
    p.accepted_rows,
    p.rejected_rows,
    p.hard_error_rows,
    round(p.rejected_rows / p.raw_rows, 6)    as reject_rate,
    round(p.hard_error_rows / p.raw_rows, 6)  as hard_error_rate,
    coalesce(m.rows_rejected_by_parser, 0)    as rows_rejected_by_parser,
    p.first_trip_at,
    p.last_trip_at,
    m.loaded_at
from per_file as p
left join manifest as m using (source_file)
