-- Long form: one row per file and reason code. A row with two defects counts under both.
select
    _source_file as source_file,
    reason,
    count(*)     as n_rows
from {{ ref('int_trips_checked') }},
     unnest(string_split(reject_reasons, ',')) as r(reason)
where reject_reasons is not null
group by 1, 2
