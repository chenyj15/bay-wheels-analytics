"""Deterministic synthetic data in the real Bay Wheels file layouts.

Everything here is invented: station names, IDs, coordinates and trips. The point is a small
dataset with known answers, so tests and CI can check the pipeline end to end:

* dirty rows with exactly one defect each; the counts are written to ``_injected.json``
* one station renamed mid-period (exercises the SCD2 station dimension)
* a GBFS feed that matches most stations by ``short_name``, one only by name, one not at all
* commuter flows: residential stations drain in the morning and office stations fill up.
  ``SF-R01`` is built so that a half-full start fails on most weekdays.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from bwa.config import TRIP_COLUMNS, WEATHER_COLUMNS

START = date(2026, 1, 1)
END = date(2026, 3, 31)
HOLIDAYS = {date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16)}
RENAME_STATION = "SF-D02"
RENAME_AT = datetime(2026, 2, 15)
RENAMED_TO = "Cedar St & 5th Ave (Plaza)"
NAME_ONLY_STATION = "SF-M02"
NOT_IN_GBFS_STATION = "OK-M01"
DRAIN_STATION = "SF-R01"
BASE_RATE = 2.5
RAIN_MM = 0.3
RAIN_FACTOR = 0.5

DIRTY_COUNTS = {
    "missing_ride_id": 3,
    "unparseable_timestamp": 4,
    "duplicate_ride_id": 6,
    "non_positive_duration": 12,
    "duration_over_24h": 8,
    "duration_under_60s": 20,
    "unknown_rideable_type": 3,
    "invalid_start_location": 5,
}


@dataclass(frozen=True)
class Station:
    station_id: str
    name: str
    kind: str
    region: str
    lat: float
    lng: float
    capacity: int
    size: float


STATIONS: tuple[Station, ...] = (
    Station(
        "SF-R01", "Alder St & 3rd Ave", "residential", "San Francisco", 37.7605, -122.4350, 19, 1.6
    ),
    Station(
        "SF-R02", "Birch St & 9th Ave", "residential", "San Francisco", 37.7650, -122.4660, 23, 1.0
    ),
    Station(
        "SF-R03",
        "Cypress St & 14th Ave",
        "residential",
        "San Francisco",
        37.7820,
        -122.4720,
        19,
        0.8,
    ),
    Station(
        "SF-R04",
        "Dogwood St & 22nd Ave",
        "residential",
        "San Francisco",
        37.7530,
        -122.4180,
        27,
        1.1,
    ),
    Station(
        "SF-R05", "Elm St & 30th Ave", "residential", "San Francisco", 37.7440, -122.4220, 15, 0.7
    ),
    Station(
        "SF-D01", "Fir St & Harbor Way", "office", "San Francisco", 37.7900, -122.3990, 19, 2.2
    ),
    Station("SF-D02", "Cedar St & 5th Ave", "office", "San Francisco", 37.7870, -122.4040, 31, 1.2),
    Station(
        "SF-D03", "Gingko St & Pier Rd", "office", "San Francisco", 37.7950, -122.3950, 35, 1.3
    ),
    Station(
        "SF-D04", "Hazel St & Main Ave", "office", "San Francisco", 37.7840, -122.4080, 27, 1.0
    ),
    Station(
        "SF-D05", "Ivy St & Station Rd", "office", "San Francisco", 37.7765, -122.3950, 39, 1.4
    ),
    Station(
        "SF-M01", "Juniper St & Park Ave", "mixed", "San Francisco", 37.7720, -122.4300, 23, 0.9
    ),
    Station("SF-M02", "Kauri St & 18th Ave", "mixed", "San Francisco", 37.7610, -122.4100, 19, 0.8),
    Station(
        "SF-T01", "Laurel St & Bay Rd", "tourist", "San Francisco", 37.8070, -122.4170, 31, 1.0
    ),
    Station(
        "SF-T02", "Maple St & Beach Rd", "tourist", "San Francisco", 37.8050, -122.4400, 23, 0.8
    ),
    Station(
        "OK-R01", "Nutmeg St & 40th St", "residential", "East Bay", 37.8300, -122.2650, 19, 0.8
    ),
    Station(
        "OK-R02", "Oak St & College Ave", "residential", "East Bay", 37.8550, -122.2550, 23, 0.7
    ),
    Station("OK-R03", "Palm St & 51st St", "residential", "East Bay", 37.8380, -122.2700, 15, 0.5),
    Station("OK-D01", "Quince St & Broadway", "office", "East Bay", 37.8070, -122.2700, 27, 1.0),
    Station("OK-D02", "Redwood St & 14th St", "office", "East Bay", 37.8040, -122.2750, 23, 0.8),
    Station("OK-M01", "Spruce St & Lake Ave", "mixed", "East Bay", 37.8100, -122.2600, 19, 0.6),
    Station(
        "SJ-R01", "Tamarind St & 7th St", "residential", "San Jose", 37.3450, -121.8800, 15, 0.5
    ),
    Station("SJ-R02", "Umbel St & 11th St", "residential", "San Jose", 37.3400, -121.8700, 15, 0.4),
    Station("SJ-D01", "Vine St & Santa Ave", "office", "San Jose", 37.3360, -121.8900, 19, 0.6),
    Station("SJ-M01", "Willow St & Market Ave", "mixed", "San Jose", 37.3320, -121.8850, 15, 0.4),
)


def _bumps(*peaks: tuple[float, float, float]) -> np.ndarray:
    hours = np.arange(24) + 0.5
    rate = 0.05 + 0.25 * np.exp(-(((hours - 13) / 5) ** 2))
    for center, width, height in peaks:
        rate = rate + height * np.exp(-(((hours - center) / width) ** 2))
    rate[:5] *= 0.15
    return rate


WEEKDAY_PROFILE = {
    "residential": _bumps((8, 1.2, 1.6), (18, 1.5, 0.25)),
    "office": _bumps((8.5, 1.0, 0.15), (17.5, 1.3, 1.5)),
    "mixed": _bumps((8, 1.5, 0.5), (17.5, 1.5, 0.5)),
    "tourist": _bumps((13, 3.0, 0.5)),
}
_WEEKEND_SHAPE = _bumps((13, 3.5, 0.8))
WEEKEND_PROFILE = {
    "residential": 0.7 * _WEEKEND_SHAPE,
    "office": 0.35 * _WEEKEND_SHAPE,
    "mixed": 0.8 * _WEEKEND_SHAPE,
    "tourist": 1.6 * _WEEKEND_SHAPE,
}


def _haversine_km(a: Station, b: Station) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a.lat, a.lng, b.lat, b.lng))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _name_at(station: Station, ts: datetime) -> str:
    if station.station_id == RENAME_STATION and ts >= RENAME_AT:
        return RENAMED_TO
    return station.name


def _day_type(day: date) -> str:
    return "weekend_holiday" if day.weekday() >= 5 or day in HOLIDAYS else "weekday"


def _dest_weights(origin: Station, peers: list[Station], hour: int, day_type: str) -> np.ndarray:
    am = day_type == "weekday" and 6 <= hour < 11
    pm = day_type == "weekday" and 15 <= hour < 20
    weights = []
    for dest in peers:
        if am and origin.kind == "residential":
            k = {"office": 4.0, "mixed": 1.5, "residential": 0.4, "tourist": 0.3}[dest.kind]
        elif pm and origin.kind == "office":
            k = {"residential": 4.0, "mixed": 1.5, "office": 0.4, "tourist": 0.3}[dest.kind]
        elif day_type != "weekday":
            k = {"tourist": 2.5, "mixed": 1.5}.get(dest.kind, 1.0)
        else:
            k = 1.0
        if dest.station_id == origin.station_id:
            k *= 0.6 if origin.kind == "tourist" else 0.05
        weights.append(k * dest.size)
    w = np.asarray(weights)
    return w / w.sum()


def _weather(
    rng: np.random.Generator,
) -> dict[tuple[str, datetime], tuple[float, float, float, int]]:
    """Hourly weather per region: (temperature_c, precipitation_mm, wind_kmh, weather_code)."""
    base_temp = {"San Francisco": 12.0, "East Bay": 12.5, "San Jose": 13.5}
    out: dict[tuple[str, datetime], tuple[float, float, float, int]] = {}
    day = START
    while day <= END:
        storm = rng.random() < 0.22
        storm_start = int(rng.integers(0, 20))
        storm_len = int(rng.integers(3, 10))
        intensity = float(rng.uniform(0.4, 3.0))
        day_noise = float(rng.normal(0, 1.5))
        for region in base_temp:
            hits = storm and rng.random() < 0.85
            offset = int(rng.integers(-1, 2))
            for hour in range(24):
                ts = datetime(day.year, day.month, day.day, hour)
                temp = base_temp[region] + day_noise + 4 * math.sin(2 * math.pi * (hour - 9) / 24)
                in_spell = hits and storm_start + offset <= hour < storm_start + offset + storm_len
                precip = round(intensity * float(rng.uniform(0.6, 1.4)), 1) if in_spell else 0.0
                wind = round(float(rng.uniform(6, 24)) + (8 if in_spell else 0), 1)
                code = (63 if precip >= 1.5 else 61) if precip > 0 else int(rng.choice([1, 2, 3]))
                out[(region, ts)] = (round(temp, 1), precip, wind, code)
        day += timedelta(days=1)
    return out


def _fmt_ts(ts: datetime, rng: np.random.Generator) -> str:
    text = ts.strftime("%Y-%m-%d %H:%M:%S")
    if rng.random() < 0.15:
        text += f".{int(rng.integers(0, 1000)):03d}"
    return text


def _ride_id(rng: np.random.Generator) -> str:
    return f"{int(rng.integers(0, 2**63)):016X}"


def _trips(rng: np.random.Generator, weather: dict) -> list[dict[str, str]]:
    by_region: dict[str, list[Station]] = {}
    for s in STATIONS:
        by_region.setdefault(s.region, []).append(s)
    rows: list[dict[str, str]] = []
    day = START
    while day <= END:
        day_type = _day_type(day)
        profile = WEEKDAY_PROFILE if day_type == "weekday" else WEEKEND_PROFILE
        for hour in range(24):
            hour_ts = datetime(day.year, day.month, day.day, hour)
            for origin in STATIONS:
                precip = weather[(origin.region, hour_ts)][1]
                lam = BASE_RATE * origin.size * profile[origin.kind][hour]
                if precip >= RAIN_MM:
                    lam *= RAIN_FACTOR
                peers = by_region[origin.region]
                probs = _dest_weights(origin, peers, hour, day_type)
                for _ in range(int(rng.poisson(lam))):
                    dest = peers[int(rng.choice(len(peers), p=probs))]
                    rows.append(_one_trip(rng, origin, dest, hour_ts, day_type))
        day += timedelta(days=1)
    return rows


def _one_trip(
    rng: np.random.Generator, origin: Station, dest: Station, hour_ts: datetime, day_type: str
) -> dict[str, str]:
    p_casual = 0.65 if origin.kind == "tourist" else (0.2 if day_type == "weekday" else 0.45)
    member = "casual" if rng.random() < p_casual else "member"
    electric = rng.random() < (0.6 if member == "casual" else 0.45)
    speed = 16.0 if electric else 12.0
    dist = _haversine_km(origin, dest)
    minutes = dist / speed * 60 * (1.3 if member == "casual" else 1.0)
    minutes += float(rng.lognormal(1.0, 0.6))
    if origin.station_id == dest.station_id:
        minutes += float(rng.lognormal(2.8, 0.5))
    started = hour_ts + timedelta(seconds=int(rng.integers(0, 3600)))
    ended = started + timedelta(seconds=max(120, int(minutes * 60)))

    def coords(s: Station, scale: float) -> tuple[str, str]:
        if not electric:
            return f"{s.lat:.6f}", f"{s.lng:.6f}"
        return (
            f"{s.lat + float(rng.normal(0, scale)):.6f}",
            f"{s.lng + float(rng.normal(0, scale)):.6f}",
        )

    dockless_start = electric and rng.random() < 0.02
    dockless_end = electric and rng.random() < 0.04
    slat, slng = coords(origin, 0.002 if dockless_start else 0.0003)
    elat, elng = coords(dest, 0.002 if dockless_end else 0.0003)
    return {
        "ride_id": _ride_id(rng),
        "rideable_type": "electric_bike" if electric else "classic_bike",
        "started_at": _fmt_ts(started, rng),
        "ended_at": _fmt_ts(ended, rng),
        "start_station_name": "" if dockless_start else _name_at(origin, started),
        "start_station_id": "" if dockless_start else origin.station_id,
        "end_station_name": "" if dockless_end else _name_at(dest, ended),
        "end_station_id": "" if dockless_end else dest.station_id,
        "start_lat": slat,
        "start_lng": slng,
        "end_lat": elat,
        "end_lng": elng,
        "member_casual": member,
        "_month": started.strftime("%Y%m"),
    }


def _make_dirty(rng: np.random.Generator, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Copies of valid rows, each with exactly one defect."""
    dirty: list[dict[str, str]] = []
    picks = iter(rng.choice(len(rows), size=sum(DIRTY_COUNTS.values()), replace=False))

    def parse(ts: str) -> datetime:
        return datetime.strptime(ts[:19], "%Y-%m-%d %H:%M:%S")

    for reason, count in DIRTY_COUNTS.items():
        for i in range(count):
            row = dict(rows[int(next(picks))])
            start = parse(row["started_at"])
            if reason != "duplicate_ride_id":
                row["ride_id"] = _ride_id(rng)
            if reason == "missing_ride_id":
                row["ride_id"] = ""
            elif reason == "unparseable_timestamp":
                if i % 2 == 0:
                    row["started_at"] = "not-a-timestamp"
                else:
                    row["ended_at"] = "2026-13-45 99:00:00"
            elif reason == "duplicate_ride_id":
                if i % 3 == 0 and row["_month"] != "202603":
                    # Re-delivered in the next month's file: the earlier copy must win.
                    nxt = start.replace(day=1) + timedelta(days=32)
                    row["_month"] = nxt.strftime("%Y%m")
            elif reason == "non_positive_duration":
                back = 0 if i < 2 else int(rng.integers(1, 600))
                row["ended_at"] = (start - timedelta(seconds=back)).strftime("%Y-%m-%d %H:%M:%S")
            elif reason == "duration_over_24h":
                fwd = timedelta(hours=int(rng.integers(25, 41)))
                row["ended_at"] = (start + fwd).strftime("%Y-%m-%d %H:%M:%S")
            elif reason == "duration_under_60s":
                fwd = timedelta(seconds=int(rng.integers(5, 56)))
                row["ended_at"] = (start + fwd).strftime("%Y-%m-%d %H:%M:%S")
            elif reason == "unknown_rideable_type":
                row["rideable_type"] = "unicycle"
            elif reason == "invalid_start_location":
                row["start_lat"], row["start_lng"] = "0.0", "0.0"
            dirty.append(row)
    return dirty


def _gbfs(last_updated: datetime) -> dict:
    stations = []
    for s in STATIONS:
        if s.station_id == NOT_IN_GBFS_STATION:
            continue
        name = RENAMED_TO if s.station_id == RENAME_STATION else s.name
        row = {
            "station_id": hashlib.md5(s.station_id.encode()).hexdigest(),
            "short_name": s.station_id,
            "name": name,
            "lat": s.lat,
            "lon": s.lng,
            "capacity": s.capacity,
            "region_id": {"San Francisco": "3", "East Bay": "12", "San Jose": "5"}[s.region],
        }
        if s.station_id == NAME_ONLY_STATION:
            del row["short_name"]
        stations.append(row)
    stations.append(
        {
            "station_id": hashlib.md5(b"SF-N01").hexdigest(),
            "short_name": "SF-N01",
            "name": "New Station (no trips yet)",
            "lat": 37.79,
            "lon": -122.41,
            "capacity": 15,
            "region_id": "3",
        }
    )
    return {
        "last_updated": int(last_updated.timestamp()),
        "ttl": 60,
        "version": "2.3",
        "data": {"stations": stations},
    }


def generate(out_dir: Path, seed: int = 42) -> dict:
    """Write the sample under ``out_dir`` and return what was injected."""
    rng = np.random.default_rng(seed)
    weather = _weather(rng)
    rows = _trips(rng, weather)
    dirty = _make_dirty(rng, rows)

    trips_dir = out_dir / "trips"
    trips_dir.mkdir(parents=True, exist_ok=True)
    months: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        months.setdefault(row["_month"], []).append(row)
    for row in dirty:
        bucket = months.setdefault(row["_month"], [])
        bucket.insert(int(rng.integers(0, len(bucket) + 1)), row)
    for month, month_rows in sorted(months.items()):
        with open(trips_dir / f"{month}-baywheels-tripdata.csv", "w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=TRIP_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(month_rows)

    gbfs_dir = out_dir / "gbfs"
    gbfs_dir.mkdir(parents=True, exist_ok=True)
    (gbfs_dir / "station_information.json").write_text(
        json.dumps(_gbfs(datetime(2026, 4, 1, 8)), indent=1)
    )

    weather_dir = out_dir / "weather"
    weather_dir.mkdir(parents=True, exist_ok=True)
    with open(weather_dir / "weather_hourly.csv", "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(WEATHER_COLUMNS)
        for (region, ts), (temp, precip, wind, code) in sorted(weather.items()):
            writer.writerow([region, ts.strftime("%Y-%m-%dT%H:%M"), temp, precip, wind, code])

    injected = {
        "seed": seed,
        "valid_trips": len(rows),
        "raw_rows": len(rows) + len(dirty),
        "dirty": DIRTY_COUNTS,
        "stations_in_trips": len(STATIONS),
        "renamed_station": RENAME_STATION,
        "name_only_gbfs_station": NAME_ONLY_STATION,
        "station_not_in_gbfs": NOT_IN_GBFS_STATION,
        "drain_station": DRAIN_STATION,
        "months": sorted(months),
    }
    (out_dir / "_injected.json").write_text(json.dumps(injected, indent=2))
    return injected


OLD_FORMAT_HEADER = (
    "duration_sec,start_time,end_time,start_station_id,start_station_name,"
    "start_station_latitude,start_station_longitude,end_station_id,end_station_name,"
    "end_station_latitude,end_station_longitude,bike_id,user_type"
)


def write_broken(out_dir: Path) -> Path:
    """A trip file in the pre-2020 Ford GoBike layout. The loader must reject it."""
    trips_dir = out_dir / "trips"
    trips_dir.mkdir(parents=True, exist_ok=True)
    path = trips_dir / "202604-baywheels-tripdata.csv"
    path.write_text(
        OLD_FORMAT_HEADER
        + "\n812,2026-04-01 08:01:02,2026-04-01 08:14:34,SF-R01,Alder St & 3rd Ave,"
        "37.7605,-122.435,SF-D01,Fir St & Harbor Way,37.79,-122.399,1234,Subscriber\n"
    )
    return path
