"""Download logic, tested offline with a fake HTTP session."""

import io
import zipfile
from datetime import date

import pytest

from bwa import download


class FakeResponse:
    def __init__(self, status=200, content=b"", payload=None):
        self.status_code, self.content, self._payload = status, content, payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise download.requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs.get("params")))
        return self.routes.get(url, FakeResponse(404))


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_months_crosses_year_boundary():
    assert download.months("2025-11", "2026-02") == ["202511", "202512", "202601", "202602"]


def test_extract_ignores_macosx_entries(tmp_path):
    blob = _zip({"__MACOSX/._x.csv": b"junk", "202601-baywheels-tripdata.csv": b"a,b\n1,2\n"})
    path = download.extract_trip_csv(blob, "202601", tmp_path)
    assert path.read_bytes() == b"a,b\n1,2\n"


def test_download_trips_skips_unpublished_months(tmp_path):
    ok = download.TRIPS_URL.format(month="202601")
    session = FakeSession({ok: FakeResponse(content=_zip({"x.csv": b"h\n"}))})
    written = download.download_trips("2026-01", "2026-02", tmp_path, session=session)
    assert [p.name for p in written] == ["202601-baywheels-tripdata.csv"]
    assert len(session.calls) == 2


@pytest.mark.parametrize(
    "doc",
    [
        {"data": {"en": {"feeds": [{"name": "station_information", "url": "U"}]}}},  # v1 / v2
        {"data": {"feeds": [{"name": "station_information", "url": "U"}]}},  # v3
    ],
)
def test_gbfs_discovery_versions(doc):
    assert download.station_information_url(doc) == "U"


def test_gbfs_falls_back_to_the_next_discovery_url(tmp_path):
    second = download.GBFS_DISCOVERY_URLS[1]
    session = FakeSession(
        {
            second: FakeResponse(
                payload={
                    "data": {
                        "en": {
                            "feeds": [{"name": "station_information", "url": "https://x/si.json"}]
                        }
                    }
                }
            ),
            "https://x/si.json": FakeResponse(
                content=b'{"last_updated": 1, "data": {"stations": []}}'
            ),
        }
    )
    path = download.download_station_information(tmp_path, session=session)
    assert path.read_bytes().startswith(b'{"last_updated"')


def test_weather_is_requested_per_region_and_year(tmp_path):
    payload = {
        "hourly": {
            "time": ["2025-12-31T23:00"],
            "temperature_2m": [10.0],
            "precipitation": [0.4],
            "wind_speed_10m": [12.0],
            "weather_code": [61],
        }
    }

    class AnyURL(FakeSession):
        def get(self, url, **kwargs):
            self.calls.append((url, kwargs.get("params")))
            return FakeResponse(payload=payload)

    session = AnyURL({})
    path = download.download_weather(date(2025, 11, 1), date(2026, 2, 1), tmp_path, session=session)
    assert len(session.calls) == 3 * 2  # three regions x two calendar years
    assert {c[1]["timezone"] for c in session.calls} == {"America/Los_Angeles"}
    lines = path.read_text().splitlines()
    assert lines[0] == ",".join(download.WEATHER_COLUMNS) and len(lines) == 1 + 6
