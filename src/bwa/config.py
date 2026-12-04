"""Paths, constants and environment-driven settings."""

from __future__ import annotations

import os
from pathlib import Path


def _repo_root() -> Path:
    env = os.getenv("BWA_HOME")
    if env:
        return Path(env).resolve()
    for parent in Path(__file__).resolve().parents:
        if (parent / "dbt" / "dbt_project.yml").exists():
            return parent
    return Path.cwd()


ROOT = _repo_root()
DBT_DIR = ROOT / "dbt"


def db_path() -> Path:
    """DuckDB warehouse file. Override with BWA_DB."""
    return Path(os.getenv("BWA_DB", str(ROOT / "warehouse" / "bay_wheels.duckdb"))).resolve()


# Column layout of the Lyft trip files (May 2020 onwards).
TRIP_COLUMNS: tuple[str, ...] = (
    "ride_id",
    "rideable_type",
    "started_at",
    "ended_at",
    "start_station_name",
    "start_station_id",
    "end_station_name",
    "end_station_id",
    "start_lat",
    "start_lng",
    "end_lat",
    "end_lng",
    "member_casual",
)

# One weather point per service region. Bay Wheels runs in SF, the East Bay and San Jose,
# whose weather differs enough that a single SF point would misattribute rain.
REGION_POINTS: dict[str, tuple[float, float]] = {
    "San Francisco": (37.7749, -122.4194),
    "East Bay": (37.8044, -122.2712),
    "San Jose": (37.3382, -121.8863),
}

WEATHER_COLUMNS: tuple[str, ...] = (
    "region",
    "ts_local",
    "temperature_c",
    "precipitation_mm",
    "wind_speed_kmh",
    "weather_code",
)

# Schemas the Text-to-SQL assistant may read. raw and staging are deliberately excluded.
ASSISTANT_SCHEMAS: frozenset[str] = frozenset({"core", "ops", "analytics", "quality"})
