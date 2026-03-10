"""
Configuration settings for WeatherBot.
"""

import os
from dataclasses import dataclass


def _get_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    scan_interval_seconds: int
    wind_threshold: float
    precipitation_threshold: float
    pressure_threshold: float
    match_distance_km: float
    grid_step: int
    batch_size: int
    history_limit: int
    alert_reset_minutes: int
    api_base_url: str


settings = Settings(
    scan_interval_seconds=_get_int("SCAN_INTERVAL_SECONDS", 300),
    wind_threshold=_get_float("STORM_WIND_THRESHOLD", 50.0),
    precipitation_threshold=_get_float("STORM_PRECIPITATION_THRESHOLD", 5.0),
    pressure_threshold=_get_float("STORM_PRESSURE_THRESHOLD", 1005.0),
    match_distance_km=_get_float("STORM_MATCH_DISTANCE_KM", 250.0),
    grid_step=_get_int("STORM_GRID_STEP", 10),
    batch_size=_get_int("STORM_BATCH_SIZE", 20),
    history_limit=_get_int("STORM_HISTORY_LIMIT", 12),
    alert_reset_minutes=_get_int("ALERT_RESET_MINUTES", 240),
    api_base_url=os.getenv("OPEN_METEO_URL", "https://api.open-meteo.com/v1/forecast"),
)
