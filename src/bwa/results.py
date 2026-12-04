"""Regenerate the result tables quoted in the README from the built warehouse.

    bwa results --out docs/results

Every number in docs/results/RESULTS.md comes from a query in this file.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from bwa.db import open_readonly

QUERIES: dict[str, str] = {
    "coverage": """
        select
            (select count(*) from raw.trips)                         as raw_rows,
            (select count(*) from core.fact_trip)                    as valid_trips,
            (select count(*) from quality.trip_quarantine)           as quarantined_rows,
            (select count(distinct source_file) from core.fact_trip) as trip_files,
            (select cast(min(started_at) as date) from core.fact_trip) as first_day,
            (select cast(max(started_at) as date) from core.fact_trip) as last_day,
            (select count(*) from core.dim_station where is_current) as stations,
            (select count(*) from core.dim_station where version_number > 1) as station_renames,
            (select count(*) from core.dim_station where is_current and capacity is not null)
                                                                     as stations_with_capacity,
            (select count(*) from core.dim_date where in_trip_range) as complete_days,
            (select string_agg(distinct strftime(date_day, '%Y-%m'), ', ' order by strftime(date_day, '%Y-%m'))
             from core.dim_date where in_trip_range)                 as months_covered
    """,
    "quality_reasons": """
        select reason, sum(n_rows) as n_rows,
               round(100.0 * sum(n_rows) / (select count(*) from raw.trips), 3) as pct_of_raw
        from quality.quality_reason_counts group by 1 order by 2 desc
    """,
    "quality_files": """
        select source_file, raw_rows, rejected_rows, round(100 * reject_rate, 2) as reject_pct,
               hard_error_rows, rows_rejected_by_parser
        from quality.quality_batch_summary order by source_file
    """,
    "negative_duration_days": """
        select cast(try_cast(started_at_raw as timestamp) as date) as day, count(*) as n_rows
        from quality.trip_quarantine where primary_reason = 'non_positive_duration'
        group by 1 order by 2 desc limit 5
    """,
    "riders": """
        select
            round(100.0 * avg(case when member_casual = 'member' then 1 else 0 end), 1) as member_pct,
            round(100.0 * avg(case when rideable_type = 'electric_bike' then 1 else 0 end), 1) as ebike_pct,
            round(median(duration_min), 1) as median_duration_min,
            round(100.0 * avg(case when is_round_trip then 1 else 0 end), 1) as round_trip_pct,
            round(100.0 * avg(case when is_dockless_start or is_dockless_end then 1 else 0 end), 1)
                as dockless_pct
        from core.fact_trip
    """,
    "monthly": """
        select strftime(f.started_at, '%Y-%m') as month, count(*) as trips,
               count(distinct f.start_date_key) as days,
               round(count(*) / count(distinct f.start_date_key)) as trips_per_day,
               round(100.0 * avg(case when f.member_casual = 'member' then 1 else 0 end), 1) as member_pct,
               round(100.0 * avg(case when f.rideable_type = 'electric_bike' then 1 else 0 end), 1) as ebike_pct
        from core.fact_trip f join core.dim_date d on d.date_key = f.start_date_key
        where d.in_trip_range
        group by 1 order by 1
    """,
    "regions": """
        select start_region as region, count(*) as trips,
               round(100.0 * count(*) / sum(count(*)) over (), 1) as share_pct
        from core.fact_trip group by 1 order by 2 desc
    """,
    "peak_hours": """
        with t as (
            select d.day_type, f.start_hour, count(*) as trips
            from core.fact_trip f join core.dim_date d on d.date_key = f.start_date_key
            group by 1, 2
        )
        select day_type, start_hour as peak_hour, trips
        from t qualify row_number() over (partition by day_type order by trips desc) = 1
        order by day_type
    """,
    "rain_effect": """
        select coalesce(region, 'All regions') as region,
               round(100 * (sum(rain_hours * avg_trips_rain) / sum(rain_hours * avg_trips_dry) - 1), 1)
                   as change_in_rain_pct,
               sum(rain_hours) as rain_hours
        from analytics.agg_weather_effect
        where rain_hours > 0 and dry_hours > 0
        group by rollup (region) order by region nulls first
    """,
    "flow_classes": """
        select day_type, flow_class, count(*) as stations
        from ops.rebalancing_targets group by 1, 2 order by 1, 2
    """,
    "midday_visits": """
        select day_type,
               count(*) filter (where capacity is not null) as stations_with_capacity,
               count(*) filter (where feasible_without_midday_visit = false) as need_midday_visit,
               round(sum(avg_abs_day_net), 0) as bikes_to_move_per_day
        from ops.rebalancing_targets group by 1 order by 1
    """,
    "top_midday_stations": """
        select station_id, station_name, capacity, need_bikes, need_docks,
               recommended_start_bikes, expected_failure_rate
        from ops.rebalancing_targets
        where day_type = 'weekday' and feasible_without_midday_visit = false
        order by need_bikes + need_docks - capacity desc limit 10
    """,
    "backtest": """
        select policy, station_days, round(100 * failure_rate, 1) as failure_pct,
               round(100 * empty_rate, 1) as empty_pct, round(100 * full_rate, 1) as full_pct,
               shortfall_bikes, train_start, test_start, test_end
        from ops.rebalancing_backtest
        order by case policy when 'half_full' then 1 when 'fitted' then 2 else 3 end
    """,
    "dst_check": """
        -- US clock changes: second Sunday of March (02:00 does not exist) and first Sunday
        -- of November (01:00 happens twice). Compared with the same hours a week later.
        with years as (select unnest(range(2018, 2031)) as y),
        changes as (
            select 'spring_forward' as kind,
                   make_date(y, 3, 1) + cast((7 - isodow(make_date(y, 3, 1))) % 7 + 7 as integer) as day
            from years
            union all
            select 'fall_back',
                   make_date(y, 11, 1) + cast((7 - isodow(make_date(y, 11, 1))) % 7 as integer)
            from years
        ),
        covered as (
            select c.* from changes c join core.dim_date d on d.date_day = c.day where d.in_trip_range
        ),
        hours as (select unnest([1, 2]) as hour)
        select c.kind, c.day, h.hour,
               count(f.ride_id) filter (where cast(f.started_at as date) = c.day) as starts_that_day,
               count(f.ride_id) filter (where cast(f.started_at as date) = c.day + 7) as starts_week_later
        from covered c cross join hours h
        left join core.fact_trip f
          on cast(f.started_at as date) in (c.day, c.day + 7) and hour(f.started_at) = h.hour
        group by all order by c.day, h.hour
    """,
    "duplicates_by_file": """
        select q.source_file as duplicate_in, f.source_file as kept_from, count(*) as n_rows
        from quality.trip_quarantine q join core.fact_trip f using (ride_id)
        where q.primary_reason = 'duplicate_ride_id'
        group by all order by n_rows desc
    """,
    "station_matching": """
        select coalesce(gbfs_match, 'unmatched') as gbfs_match, count(*) as stations,
               count(*) filter (where station_name ilike 'VIRTUAL STATION%') as virtual_stations
        from core.dim_station where is_current group by 1 order by 2 desc
    """,
    "station_history": """
        select
            (select count(distinct station_id) from core.dim_station where version_number > 1)
                as stations_renamed,
            (select count(*) from core.fact_trip f join core.dim_station s
                 on s.station_key = f.start_station_key where not s.is_current)
                as trips_under_an_old_name
    """,
    "rider_types": """
        select member_casual, count(*) as trips,
               round(100.0 * count(*) / sum(count(*)) over (), 1) as share_pct,
               round(median(duration_min), 1) as median_duration_min,
               round(100.0 * avg(case when rideable_type = 'electric_bike' then 1 else 0 end), 1)
                   as ebike_pct
        from core.fact_trip group by 1 order by 2 desc
    """,
    "day_types": """
        select day_type, count(*) as days, round(avg(trips)) as avg_trips_per_day,
               round(corr(trips, sf_max_temp_c), 2) as corr_with_sf_max_temp
        from analytics.agg_daily_demand group by 1 order by 1
    """,
    "flow_extremes": """
        (select 'drains' as side, station_id, station_name, region, capacity, median_day_net,
                need_bikes, need_docks
         from ops.rebalancing_targets where day_type = 'weekday'
         order by median_day_net limit 5)
        union all
        (select 'fills', station_id, station_name, region, capacity, median_day_net,
                need_bikes, need_docks
         from ops.rebalancing_targets where day_type = 'weekday'
         order by median_day_net desc limit 5)
    """,
    "midday_by_region": """
        select region, count(*) as stations,
               count(*) filter (where feasible_without_midday_visit = false) as need_midday_visit,
               count(*) filter (where flow_class = 'drains') as drains,
               count(*) filter (where flow_class = 'fills') as fills
        from ops.rebalancing_targets where day_type = 'weekday'
        group by 1 order by 2 desc
    """,
}


def _fmt(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    if isinstance(v, float):
        return f"{v:,.3f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.0f}"
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, (pd.Timestamp, datetime, date)):
        return str(v)[:10]
    return str(v)


def to_markdown(df: pd.DataFrame) -> str:
    header = "| " + " | ".join(df.columns) + " |"
    sep = "|" + "|".join("---" for _ in df.columns) + "|"
    body = [
        "| " + " | ".join(_fmt(v) for v in row) + " |"
        for row in df.astype(object).itertuples(index=False)
    ]
    return "\n".join([header, sep, *body])


def run(db: Path, out_dir: Path) -> dict[str, pd.DataFrame]:
    con = open_readonly(db)
    try:
        frames = {name: con.execute(sql).df() for name, sql in QUERIES.items()}
    finally:
        con.close()

    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in frames.items():
        df.to_csv(out_dir / f"{name}.csv", index=False)

    cov = frames["coverage"].iloc[0]
    bt = frames["backtest"].set_index("policy")
    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "raw_rows": int(cov.raw_rows),
        "valid_trips": int(cov.valid_trips),
        "quarantined_rows": int(cov.quarantined_rows),
        "first_day": str(cov.first_day)[:10],
        "last_day": str(cov.last_day)[:10],
        "stations": int(cov.stations),
    }
    if {"half_full", "fitted"} <= set(bt.index) and bt.loc["half_full", "shortfall_bikes"]:
        summary["backtest_shortfall_reduction_pct"] = round(
            100
            * (1 - bt.loc["fitted", "shortfall_bikes"] / bt.loc["half_full", "shortfall_bikes"]),
            1,
        )
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    sections = [
        ("Coverage", "coverage", ""),
        (
            "Rejected rows by reason",
            "quality_reasons",
            "A row with two defects counts under both reasons.",
        ),
        ("Per-file quality", "quality_files", ""),
        (
            "Days with the most non-positive durations",
            "negative_duration_days",
            "Clusters on a single date point at a clock change rather than at random bad rows.",
        ),
        (
            "Clock changes",
            "dst_check",
            "Trip starts in the 01:00 and 02:00 hours on DST days vs the same hours a week later.",
        ),
        ("Duplicate ride_ids by file", "duplicates_by_file", ""),
        ("GBFS station matching", "station_matching", ""),
        ("Station history", "station_history", ""),
        ("Riders and trips", "riders", ""),
        ("Members vs casual riders", "rider_types", ""),
        ("Weekday vs weekend", "day_types", ""),
        ("Monthly trips", "monthly", ""),
        ("Trips by region", "regions", ""),
        ("Peak start hour", "peak_hours", ""),
        (
            "Rain effect",
            "rain_effect",
            "Trip starts in rain hours vs dry hours at the same region, day type and hour of day.",
        ),
        ("Station flow classes", "flow_classes", ""),
        (
            "Stations that need a mid-day visit",
            "midday_visits",
            "need_midday_visit: no start level covers an 80th-percentile day. "
            "bikes_to_move_per_day sums each station's average |daily net flow|.",
        ),
        ("Mid-day visits by region (weekdays)", "midday_by_region", ""),
        ("Strongest weekday drains and fills", "flow_extremes", ""),
        ("Worst weekday stations", "top_midday_stations", ""),
        (
            "Backtest: start-of-day policies on held-out weeks",
            "backtest",
            "fitted = targets fit on the training weeks; oracle = perfect foresight (lower bound).",
        ),
    ]
    lines = ["# Results", "", f"Generated by `bwa results` at {summary['generated_at']}.", ""]
    for title, key, note in sections:
        lines += [f"## {title}", ""]
        if note:
            lines += [note, ""]
        lines += [to_markdown(frames[key]), ""]
    (out_dir / "RESULTS.md").write_text("\n".join(lines))
    return frames
