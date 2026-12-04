# Design notes

## 1. Questions

1. **Demand:** when, where and by whom are bikes used, and how much does rain change that?
2. **Operations:** which stations run empty or full without intervention, how many bikes should
   each start the day with, and which ones cannot be fixed by a start level alone?
3. **Access:** can someone who does not write SQL get correct answers from the warehouse, and
   how often is the answer actually correct?

Each answer has to be reproducible from public data with one command, and each number has to
come from a query that is in the repository.

## 2. Sources

| Source | Grain | Caveats handled |
|---|---|---|
| Lyft monthly trip files | one trip | duplicates across months, negative and multi-day durations, sub-minute false starts, dockless e-bike trips, unparseable timestamps, station renames, layout changes between years |
| GBFS `station_information` | one station, now | the GBFS `station_id` is a hash; trip files use `short_name`; some stations only match by name; history is not published |
| Open-Meteo archive | one region × hour | reanalysis, not observations; local time with DST |

Lyft timestamps carry no time zone. The real data shows they are local wall-clock time: no trip
starts in the skipped 02:00 hour on 8 March 2026, the repeated 01:00 hour on 2 November 2025 has
about twice the usual starts, and all 41 non-positive durations fall on that night. Durations
are therefore computed on wall-clock values, and trips across the November change come out an
hour short or negative. `bwa results` reports this check (the "Clock changes" table) on every run.

A monthly file is not a calendar month: it also holds a few trips that started a day or two
earlier. `dim_date.in_trip_range` marks a day complete only if its month's file is loaded, so
edge days and missing months do not distort per-day averages or the rebalancing profiles.

## 3. Layers

```
landed files ──bwa load──> raw.*            text columns + lineage, load_manifest
                            │
                 dbt        ▼
                 staging.stg_*              typed views, nothing dropped
                 staging.int_trips_checked  every line + reject_reasons
                 staging.int_station_versions
                            │
            ┌───────────────┼──────────────────────────┐
            ▼               ▼                          ▼
   core.fact_trip   quality.trip_quarantine     core.dim_station / dim_date / dim_weather_hour
            │
            ├──> ops.fct_station_hour ──> ops.rebalancing_station_day ──> rebalancing_targets
            │                                                        └──> rebalancing_backtest
            └──> analytics.agg_daily_demand, analytics.agg_weather_effect
```

Raw columns are stored as text on purpose. A value that does not parse becomes NULL in staging
and a reason code in `int_trips_checked`, so one bad row never fails a load and is never lost.

## 4. Keys and grain

| Table | Grain | Key |
|---|---|---|
| `fact_trip` | trip | `ride_id` |
| `dim_station` | station version | `station_key = md5(station_id, station_name)` |
| `dim_date` | day | `date_key` (yyyymmdd) |
| `dim_weather_hour` | region × hour | `weather_hour_key = md5(region, hour)` |
| `fct_station_hour` | station × hour | (`station_id`, `hour_ts`) |
| `rebalancing_station_day` | station × day | (`station_id`, `date_key`) |
| `rebalancing_targets` | station × day type | (`station_id`, `day_type`) |

Dockless starts and ends have NULL station keys rather than an "unknown" member. That keeps the
station-hour grid honest (dockless trips do not use a dock) and is explicit in the flags
`is_dockless_start` / `is_dockless_end`.

## 5. Stations as a type 2 dimension

Lyft renames and moves stations and does not publish the history. The only record of it is the
names that appear in the trips, so a version is a `(station_id, station_name)` pair. Versions are
ordered by first appearance; `valid_from` / `valid_to` tile time with no gaps (tested), and
exactly one version per station is current (tested).

A trip points at the version whose name it carries, not at the version whose interval contains
its timestamp. The two agree for a clean rename. They differ when Lyft's data briefly uses two
names for the same dock, and in that case matching on the name is the correct choice. Physical
station analyses (`fct_station_hour`, rebalancing) use `station_id` and the current version.

Capacity is matched from GBFS by `short_name`, then by an exact case-insensitive name match if
that is unique. `gbfs_match` records which rule applied, and unmatched stations keep NULL
capacity instead of a guessed one.

## 6. Data quality

`int_trips_checked` attaches every failed check to the row, in this order (the first is the
`primary_reason`):

`missing_ride_id`, `unparseable_timestamp`, `duplicate_ride_id`, `non_positive_duration`,
`duration_over_24h`, `duration_under_60s`, `unknown_rideable_type`, `unknown_member_type`,
`invalid_start_location`, `invalid_end_location`.

- **Duplicates:** the winner is the earliest load, then the earliest file, then a content
  ordering, so a trip re-delivered in a later month never replaces the original and the choice
  is deterministic.
- **Hard errors vs rules:** `missing_ride_id` and `unparseable_timestamp` mean the file is
  damaged; the others are expected noise. Only hard errors count toward the gate
  (`assert_batch_quality_gate`, default 5% per file), which fails `dbt build`.
- **Accounting:** `assert_trip_accounting` checks raw = facts + quarantine, and
  `assert_station_hour_conserves_trips` checks that the station-hour grid holds every docked
  departure and arrival exactly once.
- **Parser rejects:** lines the CSV reader cannot split at all are captured by DuckDB's
  `store_rejects` and recorded in the load manifest, so they are counted, not silently dropped.

## 7. Idempotency and why the models are not incremental

`raw.load_manifest` stores a SHA-256 per file. Same name and same content: skipped. Same name and
new content (Lyft re-publishes a month): its rows are deleted and reloaded in one transaction.
The wrong layout: rejected before anything is written.

Every dbt model is a full rebuild. At this scale (a year is a few million trips) DuckDB rebuilds
everything in seconds, and a full rebuild is always correct: it cannot drift from the raw layer,
and the duplicate rule above needs to see all rows anyway. `test_rebuild_is_deterministic`
checks that two builds produce identical tables. Incremental models would be the next step if the
history grew to hundreds of millions of rows, with `ride_id` as the unique key and the dedup
window bounded to recent months.

## 8. Rebalancing method

For each station and day, with `cum(h)` the net flow (arrivals − departures) from midnight
through hour `h`:

- `drawdown = max(0, −min cum)` is how many bikes the station needs at midnight to never run empty;
- `runup = max(0, max cum)` is how many free docks it needs to never fill up.

A start of `s` bikes on capacity `C` survives the day if and only if `drawdown ≤ s ≤ C − runup`.
If `drawdown + runup > C`, no start level works and the day needs a mid-day visit; the bikes that
visit must move are `max(0, drawdown − s) + max(0, runup − (C − s))`.

**Targets.** For each station and day type, `fit_start_targets` tries every `s` from 0 to `C` and
keeps the one with the lowest average shortfall over the profile window (ties: lower failure
rate, then closest to half full). This optimises the quantity operations pays for, bikes moved,
rather than a proxy.

**Backtest.** Fit on 8 weeks, score on the following 4 (the most recent data):

| Policy | Start level |
|---|---|
| `half_full` | `floor(C / 2)` |
| `fitted` | `fit_start_targets` on the training weeks |
| `oracle` | the best level for that exact day (lower bound) |

`assert_backtest_oracle_is_lower_bound` guards the scoring logic.

**What this does not capture.** Observed departures are censored by availability, hourly
resolution hides within-hour swings, today's capacity is applied to history, and real operators
rebalance during the day. The numbers are best read as relative: which stations, and how much
better than a naive rule.

## 9. Rain effect

Rain falls more often at some hours and on some days, so a raw "rainy vs dry" average mixes
weather with timing. `agg_weather_effect` compares rain and dry hours within the same region, day
type and hour of day, and the summary weights each cell by its rain hours. On the sample, where
rain was planted to halve starts, this recovers −50.1%.

## 10. Text-to-SQL

- **Context:** tables and columns from `information_schema` for the allowed schemas, with the dbt
  descriptions and, for low-cardinality text columns, their values. About 3,500 tokens.
- **Prompt:** rules (DuckDB dialect, schema-qualified names, how to label stations and day types),
  then five worked examples as prior turns. The examples are disjoint from the evaluation set
  (tested).
- **Guard:** see `src/bwa/assistant/guard.py`. One statement; a query at the root; no DDL, DML or
  session statements anywhere in the tree; every table schema-qualified into an allowed schema or
  a CTE; no table functions, file paths or file-reading functions; a LIMIT added if missing.
  Execution uses a read-only connection with `enable_external_access = false` and a timeout.
- **Repair:** one retry with the full error message and the real column list of every allowed
  table the failed query referenced. A 3B model's typical failure is the right table with an
  invented column (`hour` on a daily table), which this fixes without widening the prompt. The
  grain rule ("tables ending in _day have no hour column") and this hint were added after a
  trial question failed during setup; they are generic, and the benchmark questions were not
  used for any other tuning.
- **Evaluation:** execution accuracy on 40 questions (15 easy, 16 medium, 9 hard). Gold and
  predicted SQL run on the same warehouse; results are compared as multisets of rows, ignoring
  column order and names, with integers exact and other numbers at 3 significant figures.
  Strict (the headline) needs the same columns; lenient also accepts an answer that adds
  columns, as long as the gold columns are among them with the same rows. Ablations remove the
  column documentation or the worked examples; `TEXT2SQL_RUNS.md` lists every run side by side.
- **Threats to validity:** the questions and gold SQL were written by the author of the schema,
  which favours the schema's vocabulary; real users phrase questions differently. The benchmark
  measures whether the SQL returns the right data, not whether a user would read it correctly.

## 11. DuckDB, and what would change on a cloud warehouse

DuckDB runs in-process and needs no account, so anyone can clone and reproduce the results, and
CI builds the whole warehouse on every push. The models are plain SQL with a few DuckDB-specific
functions (`list_contains`, `generate_series` with `unnest`, `quantile_cont`, `md5`,
`strftime`). Moving to Snowflake or BigQuery would mean a second dbt target and replacing those
with their equivalents; the modelling, tests and keys would not change.

## 12. Testing

- **pytest** builds the sample warehouse once per session and checks it against what the
  generator planted (`_injected.json`): defect counts by reason, duplicate winners, the rename,
  GBFS matching, the calendar, the rain effect, the draining station, and the backtest ordering.
  It also covers the loader (skip, replace, reject, parser rejects), the downloader (offline,
  with a fake HTTP session), the SQL guard (20 rejection cases), the assistant (repair round,
  scoring rules, gold answers score 100%), every gold query, and every dashboard page.
- **dbt tests** (66) cover keys, relationships, accepted values, ranges and the singular checks
  above.
- **CI** runs lint, pytest, the sample pipeline twice (the second run must skip every file), the
  broken-file demo (exit code 3) and the results export.
