-- Quality gate: a file whose hard-error rate (unreadable ids or timestamps) exceeds
-- var('max_hard_error_rate') fails the build. Rule-based rejects such as sub-minute trips
-- are expected noise and do not count toward the gate.
select source_file, raw_rows, hard_error_rows, hard_error_rate
from {{ ref('quality_batch_summary') }}
where hard_error_rate > {{ var('max_hard_error_rate') }}
