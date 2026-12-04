"""Download the real inputs: Lyft monthly trip files, the GBFS station feed, hourly weather.

Network access is only needed here. Everything downstream reads the landed files.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import quote

import requests

from bwa.config import REGION_POINTS, WEATHER_COLUMNS

log = logging.getLogger(__name__)

BUCKET_URL = "https://s3.amazonaws.com/baywheels-data"
GBFS_DISCOVERY_URLS = (
    "https://gbfs.lyft.com/gbfs/2.3/bay/gbfs.json",
    "https://gbfs.lyft.com/gbfs/1.1/bay/gbfs.json",
    "https://gbfs.baywheels.com/gbfs/gbfs.json",
)
OPEN_METEO_URL = "https://archive-api.open-meteo.com/v1/archive"
HOURLY_VARS = "temperature_2m,precipitation,wind_speed_10m,weather_code"
HEADERS = {"User-Agent": "bay-wheels-analytics/0.1 (portfolio project)"}
TIMEOUT = 60


def months(start: str, end: str) -> list[str]:
    """Inclusive list of YYYYMM between two YYYY-MM strings."""
    y, m = (int(x) for x in start.split("-"))
    ey, em = (int(x) for x in end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def extract_trip_csv(zip_bytes: bytes, month: str, out_dir: Path) -> Path:
    """Write the single trip CSV inside a Lyft zip (ignoring __MACOSX entries)."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        members = [
            n for n in zf.namelist() if n.lower().endswith(".csv") and not n.startswith("__MACOSX")
        ]
        if len(members) != 1:
            raise ValueError(f"{month}: expected one CSV in the zip, found {members}")
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / f"{month}-baywheels-tripdata.csv"
        with zf.open(members[0]) as src, open(target, "wb") as dst:
            while chunk := src.read(1 << 20):
                dst.write(chunk)
    return target


def list_bucket_keys(session=requests) -> list[str]:
    """All object keys in the public trip-data bucket (S3 ListObjects, paginated)."""
    keys: list[str] = []
    marker = ""
    while True:
        params = {"marker": marker} if marker else None
        resp = session.get(BUCKET_URL, params=params, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        ns = {"s3": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
        prefix = "s3:" if ns else ""
        page = [el.text for el in root.iterfind(f"{prefix}Contents/{prefix}Key", ns) if el.text]
        keys.extend(page)
        truncated = root.findtext(f"{prefix}IsTruncated", default="false", namespaces=ns)
        if truncated.lower() != "true" or not page:
            return keys
        marker = page[-1]


def key_for_month(keys: list[str], month: str) -> str | None:
    """The trip zip for YYYYMM. Lyft's file names vary between years, so match on the month
    prefix and prefer names that contain 'tripdata'."""
    pattern = re.compile(rf"(^|/){month}[^/]*\.zip$", re.IGNORECASE)
    matches = sorted(k for k in keys if pattern.search(k))
    if not matches:
        return None
    preferred = [k for k in matches if "tripdata" in k.lower()]
    return (preferred or matches)[0]


def download_trips(start: str, end: str, out_dir: Path, session=requests) -> list[Path]:
    wanted = months(start, end)
    try:
        keys = list_bucket_keys(session)
        log.info("bucket lists %d files", len(keys))
    except (requests.RequestException, ET.ParseError) as exc:
        log.warning("could not list the bucket (%s); guessing file names", exc)
        keys = None

    written = []
    for month in wanted:
        target = out_dir / "trips" / f"{month}-baywheels-tripdata.csv"
        if target.exists() and target.stat().st_size > 0:
            log.info("trips %s already downloaded", month)
            written.append(target)
            continue
        if keys is None:
            key = f"{month}-baywheels-tripdata.csv.zip"
        else:
            key = key_for_month(keys, month)
            if key is None:
                near = [k for k in keys if k[:4] == month[:4]]
                log.warning(
                    "trips %s: no file in the bucket. Files for %s: %s", month, month[:4], near
                )
                continue
        url = f"{BUCKET_URL}/{quote(key)}"
        resp = session.get(url, headers=HEADERS, timeout=TIMEOUT)
        if resp.status_code in (403, 404):
            log.warning("trips %s not published (HTTP %s): %s", month, resp.status_code, url)
            continue
        resp.raise_for_status()
        written.append(extract_trip_csv(resp.content, month, out_dir / "trips"))
        log.info("trips %s <- %s", month, key)
    return written


def station_information_url(discovery: dict) -> str | None:
    """Find station_information in a gbfs.json (v1/v2 keyed by language, v3 flat)."""
    data = discovery.get("data", {})
    feeds = data.get("feeds")
    if feeds is None:
        lang = data.get("en") or next(iter(data.values()), {})
        feeds = lang.get("feeds", [])
    for feed in feeds:
        if feed.get("name") == "station_information":
            return feed.get("url")
    return None


def download_station_information(out_dir: Path, session=requests) -> Path:
    last_error = None
    for url in GBFS_DISCOVERY_URLS:
        try:
            resp = session.get(url, headers=HEADERS, timeout=TIMEOUT)
            resp.raise_for_status()
            feed_url = station_information_url(resp.json())
            if not feed_url:
                raise ValueError(f"no station_information feed in {url}")
            feed = session.get(feed_url, headers=HEADERS, timeout=TIMEOUT)
            feed.raise_for_status()
            target = out_dir / "gbfs" / "station_information.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(feed.content)
            log.info("gbfs %s -> %s", feed_url, target)
            return target
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            log.warning("gbfs discovery failed at %s: %s", url, exc)
    raise RuntimeError(f"could not download GBFS station_information: {last_error}")


def weather_rows(region: str, payload: dict) -> list[list]:
    hourly = payload["hourly"]
    return [
        [region, ts, t, p, w, c]
        for ts, t, p, w, c in zip(
            hourly["time"],
            hourly["temperature_2m"],
            hourly["precipitation"],
            hourly["wind_speed_10m"],
            hourly["weather_code"],
            strict=True,
        )
    ]


def download_weather(start: date, end: date, out_dir: Path, session=requests) -> Path:
    rows: list[list] = []
    for region, (lat, lng) in REGION_POINTS.items():
        for year in range(start.year, end.year + 1):
            chunk_start = max(start, date(year, 1, 1))
            chunk_end = min(end, date(year, 12, 31))
            params = {
                "latitude": lat,
                "longitude": lng,
                "start_date": chunk_start.isoformat(),
                "end_date": chunk_end.isoformat(),
                "hourly": HOURLY_VARS,
                "timezone": "America/Los_Angeles",
            }
            resp = session.get(OPEN_METEO_URL, params=params, headers=HEADERS, timeout=TIMEOUT)
            resp.raise_for_status()
            rows.extend(weather_rows(region, resp.json()))
            log.info("weather %s %s..%s", region, chunk_start, chunk_end)
    target = out_dir / "weather" / "weather_hourly.csv"
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(WEATHER_COLUMNS)
        writer.writerows(rows)
    return target
