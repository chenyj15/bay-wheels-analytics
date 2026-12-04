"""Idempotent loading of landed files into the DuckDB ``raw`` schema.

Every file is fingerprinted (SHA-256) and recorded in ``raw.load_manifest``:

* same name, same content  -> ``skipped`` (reruns never double count)
* same name, new content   -> ``replaced`` (old rows deleted in the same transaction)
* header not the expected layout -> ``rejected`` (nothing is written; exit code 3)

Rows are stored as text. Typing and validation happen in dbt, so a bad value becomes a
quarantined row with a reason code instead of a failed load.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from bwa.config import TRIP_COLUMNS, WEATHER_COLUMNS, db_path

log = logging.getLogger(__name__)

DDL = f"""
create schema if not exists raw;
create table if not exists raw.trips (
    {", ".join(f"{c} varchar" for c in TRIP_COLUMNS)},
    _source_file varchar not null,
    _batch_id varchar not null,
    _loaded_at timestamp not null
);
create table if not exists raw.station_information (
    gbfs_station_id varchar, short_name varchar, name varchar,
    lat double, lon double, capacity integer, region_id varchar,
    snapshot_at timestamp not null, _source_file varchar not null, _loaded_at timestamp not null
);
create table if not exists raw.weather_hourly (
    region varchar not null, ts_local timestamp not null, temperature_c double,
    precipitation_mm double, wind_speed_kmh double, weather_code integer,
    _source_file varchar not null, _loaded_at timestamp not null
);
create table if not exists raw.load_manifest (
    batch_id varchar not null, file_name varchar not null, kind varchar not null,
    sha256 varchar not null, rows_loaded bigint, rows_rejected_by_parser bigint,
    status varchar not null, message varchar, loaded_at timestamp not null
);
"""


@dataclass
class FileResult:
    file_name: str
    kind: str
    status: str
    rows_loaded: int = 0
    rows_rejected_by_parser: int = 0
    message: str = ""


def connect(path: Path | None = None) -> duckdb.DuckDBPyConnection:
    path = path or db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute(DDL)
    return con


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _previous(con: duckdb.DuckDBPyConnection, name: str, kind: str) -> str | None:
    row = con.execute(
        """select sha256 from raw.load_manifest
           where file_name = ? and kind = ? and status in ('loaded', 'replaced')
           order by loaded_at desc limit 1""",
        [name, kind],
    ).fetchone()
    return row[0] if row else None


def _record(con, batch_id: str, digest: str, res: FileResult) -> FileResult:
    con.execute(
        "insert into raw.load_manifest values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            batch_id,
            res.file_name,
            res.kind,
            digest,
            res.rows_loaded,
            res.rows_rejected_by_parser,
            res.status,
            res.message,
            _now(),
        ],
    )
    log.info(
        "%s %s %s rows=%s %s", res.kind, res.file_name, res.status, res.rows_loaded, res.message
    )
    return res


def _header(path: Path) -> list[str]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [c.strip() for c in next(csv.reader(fh), [])]


def load_trip_file(con, path: Path, batch_id: str) -> FileResult:
    name, digest = path.name, sha256(path)
    prev = _previous(con, name, "trips")
    if prev == digest:
        return _record(con, batch_id, digest, FileResult(name, "trips", "skipped"))

    header = _header(path)
    if sorted(header) != sorted(TRIP_COLUMNS):
        missing = sorted(set(TRIP_COLUMNS) - set(header))
        extra = sorted(set(header) - set(TRIP_COLUMNS))
        msg = f"schema_mismatch missing={missing} extra={extra}"
        return _record(con, batch_id, digest, FileResult(name, "trips", "rejected", message=msg))

    columns = "{" + ", ".join(f"'{c}': 'VARCHAR'" for c in header) + "}"
    con.execute("begin")
    try:
        if prev is not None:
            con.execute("delete from raw.trips where _source_file = ?", [name])
        con.execute(
            f"""insert into raw.trips
                select {", ".join(TRIP_COLUMNS)}, ?, ?, ?
                from read_csv(?, header = true, auto_detect = false, columns = {columns},
                              delim = ',', quote = '"', escape = '"',
                              store_rejects = true,
                              rejects_table = 'bwa_csv_rejects', rejects_scan = 'bwa_csv_scans')""",
            [name, batch_id, _now(), str(path)],
        )
        loaded = con.execute(
            "select count(*) from raw.trips where _source_file = ?", [name]
        ).fetchone()[0]
        bad = con.execute(
            """select count(distinct line) from bwa_csv_rejects
               where scan_id = (select max(scan_id) from bwa_csv_scans)"""
        ).fetchone()[0]
        status = "replaced" if prev is not None else "loaded"
        res = FileResult(name, "trips", status, loaded, bad)
        _record(con, batch_id, digest, res)
        con.execute("commit")
        return res
    except Exception:
        con.execute("rollback")
        raise


def load_station_information(con, path: Path, batch_id: str) -> FileResult:
    name, digest = path.name, sha256(path)
    if _previous(con, name, "gbfs") == digest:
        return _record(con, batch_id, digest, FileResult(name, "gbfs", "skipped"))
    doc = json.loads(path.read_text())
    snapshot = datetime.fromtimestamp(int(doc["last_updated"]), timezone.utc).replace(tzinfo=None)
    rows = [
        [
            str(s.get("station_id")),
            s.get("short_name"),
            s.get("name"),
            s.get("lat"),
            s.get("lon"),
            s.get("capacity"),
            None if s.get("region_id") is None else str(s.get("region_id")),
            snapshot,
            name,
            _now(),
        ]
        for s in doc["data"]["stations"]
    ]
    con.execute("begin")
    con.execute("delete from raw.station_information where snapshot_at = ?", [snapshot])
    con.executemany(
        "insert into raw.station_information values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows
    )
    res = _record(con, batch_id, digest, FileResult(name, "gbfs", "loaded", len(rows)))
    con.execute("commit")
    return res


def load_weather_file(con, path: Path, batch_id: str) -> FileResult:
    name, digest = path.name, sha256(path)
    if _previous(con, name, "weather") == digest:
        return _record(con, batch_id, digest, FileResult(name, "weather", "skipped"))
    header = _header(path)
    if header != list(WEATHER_COLUMNS):
        msg = f"schema_mismatch header={header}"
        return _record(con, batch_id, digest, FileResult(name, "weather", "rejected", message=msg))
    con.execute("begin")
    # Upsert by (region, hour). Duplicate local hours (DST fall-back) are averaged.
    con.execute(
        """create or replace temp table _weather_new as
           select region, cast(ts_local as timestamp) as ts_local,
                  avg(temperature_c) as temperature_c, avg(precipitation_mm) as precipitation_mm,
                  avg(wind_speed_kmh) as wind_speed_kmh, max(weather_code) as weather_code
           from read_csv(?, header = true, auto_detect = true)
           group by 1, 2""",
        [str(path)],
    )
    con.execute(
        """delete from raw.weather_hourly w using _weather_new n
           where w.region = n.region and w.ts_local = n.ts_local"""
    )
    con.execute("insert into raw.weather_hourly select *, ?, ? from _weather_new", [name, _now()])
    n = con.execute("select count(*) from _weather_new").fetchone()[0]
    res = _record(con, batch_id, digest, FileResult(name, "weather", "loaded", n))
    con.execute("commit")
    return res


def load_dir(data_dir: Path, db: Path | None = None) -> list[FileResult]:
    """Load ``trips/*.csv``, ``gbfs/station_information.json`` and ``weather/*.csv``."""
    batch_id = _now().strftime("%Y%m%dT%H%M%S%f")
    con = connect(db)
    results: list[FileResult] = []
    try:
        for path in sorted((data_dir / "trips").glob("*.csv")):
            results.append(load_trip_file(con, path, batch_id))
        gbfs = data_dir / "gbfs" / "station_information.json"
        if gbfs.exists():
            results.append(load_station_information(con, gbfs, batch_id))
        for path in sorted((data_dir / "weather").glob("*.csv")):
            results.append(load_weather_file(con, path, batch_id))
    finally:
        con.close()
    return results
