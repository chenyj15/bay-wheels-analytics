"""End-to-end checks on the built sample warehouse against what the generator injected."""

import shutil
from datetime import date

import duckdb
from conftest import dbt_build

from bwa import sample


def scalar(con, sql, params=()):
    return con.execute(sql, list(params)).fetchone()[0]


def test_every_injected_defect_is_quarantined_with_its_reason(warehouse):
    con = warehouse.con()
    got = dict(
        con.execute(
            "select primary_reason, count(*) from quality.trip_quarantine group by 1"
        ).fetchall()
    )
    assert got == warehouse.injected["dirty"]


def test_valid_trips_are_kept_exactly_once(warehouse):
    con = warehouse.con()
    assert scalar(con, "select count(*) from core.fact_trip") == warehouse.injected["valid_trips"]
    assert (
        scalar(con, "select count(distinct ride_id) from core.fact_trip")
        == warehouse.injected["valid_trips"]
    )


def test_redelivered_duplicate_keeps_the_original_file(warehouse):
    con = warehouse.con()
    rows = con.execute(
        """select q.source_file, f.source_file
           from quality.trip_quarantine q join core.fact_trip f using (ride_id)
           where q.primary_reason = 'duplicate_ride_id'"""
    ).fetchall()
    assert len(rows) == warehouse.injected["dirty"]["duplicate_ride_id"]
    assert all(dup >= kept for dup, kept in rows)
    assert any(dup > kept for dup, kept in rows)  # at least one crossed a file boundary


def test_rename_creates_a_second_version_and_facts_keep_history(warehouse):
    con = warehouse.con()
    versions = con.execute(
        """select station_name, is_current from core.dim_station
           where station_id = ? order by version_number""",
        [sample.RENAME_STATION],
    ).fetchall()
    assert versions == [
        (next(s.name for s in sample.STATIONS if s.station_id == sample.RENAME_STATION), False),
        (sample.RENAMED_TO, True),
    ]
    late_on_old_name = scalar(
        con,
        """select count(*) from core.fact_trip f
           join core.dim_station s on s.station_key = f.start_station_key
           where s.station_id = ? and not s.is_current and f.started_at >= ?""",
        [sample.RENAME_STATION, sample.RENAME_AT],
    )
    assert late_on_old_name == 0


def test_gbfs_matching(warehouse):
    con = warehouse.con()
    match = dict(
        con.execute(
            "select station_id, gbfs_match from core.dim_station where is_current"
        ).fetchall()
    )
    assert match[sample.NAME_ONLY_STATION] == "name"
    assert match[sample.NOT_IN_GBFS_STATION] is None
    assert sum(v == "short_name" for v in match.values()) == len(sample.STATIONS) - 2


def test_dim_date_calendar(warehouse):
    con = warehouse.con()
    row = con.execute(
        "select iso_day_of_week, day_type, is_holiday from core.dim_date where date_day = ?",
        [date(2026, 1, 19)],
    ).fetchone()
    assert row == (1, "weekend_holiday", True)  # MLK Day, a Monday
    # Jan-Mar are loaded; 1 April only holds the ends of overnight trips.
    assert scalar(con, "select count(*) from core.dim_date where in_trip_range") == 90
    assert scalar(con, "select max(date_day) from core.dim_date") == date(2026, 4, 1)
    assert (
        scalar(con, "select iso_day_of_week from core.dim_date where date_day = date '2026-01-04'")
        == 7
    )


def test_rain_effect_recovers_the_injected_factor(warehouse):
    con = warehouse.con()
    effect = scalar(
        con,
        """select sum(rain_hours * avg_trips_rain) / sum(rain_hours * avg_trips_dry) - 1
           from analytics.agg_weather_effect where rain_hours > 0 and dry_hours > 0""",
    )
    assert abs(effect - (sample.RAIN_FACTOR - 1)) < 0.08


def test_drain_station_is_the_worst_weekday_morning(warehouse):
    con = warehouse.con()
    worst = scalar(
        con,
        """select h.station_id from ops.fct_station_hour h join core.dim_date d using (date_key)
           where d.day_type = 'weekday' and h.hour between 6 and 10
           group by 1 order by sum(h.net_flow) limit 1""",
    )
    assert worst == sample.DRAIN_STATION
    feasible = scalar(
        con,
        """select feasible_without_midday_visit from ops.rebalancing_targets
           where station_id = ? and day_type = 'weekday'""",
        [sample.DRAIN_STATION],
    )
    assert feasible is False


def test_fitted_policy_beats_half_full_out_of_sample(warehouse):
    con = warehouse.con()
    bt = {
        r[0]: r[1:]
        for r in con.execute(
            "select policy, failure_rate, shortfall_bikes from ops.rebalancing_backtest"
        ).fetchall()
    }
    assert bt["oracle"][1] <= bt["fitted"][1] < bt["half_full"][1]
    assert bt["fitted"][0] < bt["half_full"][0]


def test_rebuild_is_deterministic(warehouse, tmp_path):
    copy = tmp_path / "copy.duckdb"
    shutil.copy(warehouse.db, copy)
    assert dbt_build(copy, tmp_path).returncode == 0
    a, b = warehouse.con(), duckdb.connect(str(copy), read_only=True)
    for table in ("core.fact_trip", "core.dim_station", "ops.rebalancing_targets"):
        sql = f"select md5(string_agg(t::varchar, '|' order by t::varchar)) from {table} t"
        assert a.execute(sql).fetchone() == b.execute(sql).fetchone(), table
