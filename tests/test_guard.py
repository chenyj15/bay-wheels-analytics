import duckdb
import pytest

from bwa.assistant import guard

ALLOWED = [
    "select count(*) from core.fact_trip",
    "with a as (select * from core.fact_trip) select count(*) from a",
    "select s.station_name from core.dim_station s where s.is_current",
    "select 1 as x union all select 2",
    "select * from (select date_key from core.dim_date) d",
    "select f.ride_id from core.fact_trip f join ops.fct_station_hour h on h.station_id = f.start_station_id",
]

REJECTED = {
    "select 1; drop table core.fact_trip": "exactly one statement",
    "drop table core.fact_trip": "only SELECT",
    "delete from core.fact_trip": "only SELECT",
    "create table core.x as select 1": "only SELECT",
    "attach 'other.db'": "only SELECT",
    "pragma version": "only SELECT",
    "copy core.fact_trip to 'out.csv'": "only SELECT",
    "install httpfs": "only SELECT",
    "set enable_external_access = true": "only SELECT",
    "select * from raw.trips": "schema not allowed",
    "select * from staging.stg_trips": "schema not allowed",
    "select * from information_schema.tables": "schema not allowed",
    "select * from fact_trip": "schema-qualified",
    "select * from read_csv('/etc/passwd')": "not allowed",
    "select read_text('/etc/passwd')": "function not allowed",
    "select * from 'trips.csv'": "schema-qualified",
    "select * from range(10)": "table functions",
    "select * from duckdb_tables()": "table functions",
    "select * from bay_wheels.core.fact_trip": "catalog",
    "select * from core.fact_trip where": "could not parse",
}


@pytest.mark.parametrize("sql", ALLOWED)
def test_allowed_queries_pass(sql):
    assert guard.validate(sql)


@pytest.mark.parametrize("sql,reason", REJECTED.items())
def test_unsafe_queries_are_rejected(sql, reason):
    with pytest.raises(guard.UnsafeSQL, match=reason):
        guard.validate(sql)


def test_limit_is_added_only_when_missing():
    assert guard.validate("select * from core.fact_trip", max_rows=50).endswith("LIMIT 50")
    assert guard.validate("select * from core.fact_trip limit 5", max_rows=50).endswith("LIMIT 5")


def test_readonly_connection_cannot_write_or_read_files(warehouse):
    con = guard.open_readonly(warehouse.db)
    with pytest.raises(duckdb.Error):
        con.execute("create table core.x as select 1")
    with pytest.raises(duckdb.Error, match="(?i)permission|disabled"):
        con.execute("select * from read_csv('/etc/hosts')").fetchall()


def test_execute_times_out(warehouse):
    con = guard.open_readonly(warehouse.db)
    slow = "select count(*) from range(100000000000) a"
    with pytest.raises(TimeoutError):
        guard.execute(con, slow, timeout_s=0.5)
