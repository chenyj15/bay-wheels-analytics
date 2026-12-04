from pathlib import Path

import duckdb

from bwa import load, sample


def _digests(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): load.sha256(p) for p in sorted(root.rglob("*.*"))}


def test_sample_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    sample.generate(a)
    sample.generate(b)
    assert _digests(a) == _digests(b)


def test_reload_is_skipped_and_counts_do_not_change(tmp_path):
    data, db = tmp_path / "data", tmp_path / "w.duckdb"
    injected = sample.generate(data)
    first = load.load_dir(data, db)
    second = load.load_dir(data, db)
    assert {r.status for r in first} == {"loaded"}
    assert {r.status for r in second} == {"skipped"}
    con = duckdb.connect(str(db), read_only=True)
    assert con.execute("select count(*) from raw.trips").fetchone()[0] == injected["raw_rows"]


def test_changed_file_replaces_its_rows(tmp_path):
    data, db = tmp_path / "data", tmp_path / "w.duckdb"
    sample.generate(data)
    load.load_dir(data, db)
    path = sorted((data / "trips").glob("*.csv"))[0]
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[:101]) + "\n")  # header + 100 rows: a re-published file
    results = {r.file_name: r for r in load.load_dir(data, db)}
    assert results[path.name].status == "replaced"
    con = duckdb.connect(str(db), read_only=True)
    n = con.execute(
        "select count(*) from raw.trips where _source_file = ?", [path.name]
    ).fetchone()[0]
    assert n == 100


def test_old_layout_is_rejected_and_nothing_is_written(tmp_path):
    data, db = tmp_path / "data", tmp_path / "w.duckdb"
    sample.write_broken(data)
    (result,) = load.load_dir(data, db)
    assert result.status == "rejected"
    assert "schema_mismatch" in result.message
    con = duckdb.connect(str(db), read_only=True)
    assert con.execute("select count(*) from raw.trips").fetchone()[0] == 0


def test_unparseable_csv_lines_are_counted(tmp_path):
    data, db = tmp_path / "data", tmp_path / "w.duckdb"
    trips = data / "trips"
    trips.mkdir(parents=True)
    header = ",".join(sample.TRIP_COLUMNS)
    good = "A1,classic_bike,2026-01-01 08:00:00,2026-01-01 08:10:00,S,SF-1,E,SF-2,37.7,-122.4,37.7,-122.4,member"
    bad = good + ",extra_field"
    (trips / "202601-baywheels-tripdata.csv").write_text(f"{header}\n{good}\n{bad}\n")
    (result,) = load.load_dir(data, db)
    assert result.status == "loaded"
    assert result.rows_loaded == 1
    assert result.rows_rejected_by_parser == 1
