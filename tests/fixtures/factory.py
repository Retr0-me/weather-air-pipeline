"""Fabrique de réponses Open-Meteo synthétiques mais réalistes (même structure que l'API).

Utilisée par les tests (API simulée) et pour charger un jeu d'exemple dans la CI.
"""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta
from typing import Any

from ingestion.openmeteo import AIR_QUALITY_VARIABLES, WEATHER_VARIABLES


def _hours(day: date) -> list[str]:
    start = datetime(day.year, day.month, day.day)
    return [(start + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(24)]


def _rng(location_id: str, day: date, source: str) -> random.Random:
    return random.Random(f"{location_id}-{day.isoformat()}-{source}")


def _wind_series(location_id: str, day: date) -> list[float]:
    rng = _rng(location_id, day, "wind")
    base = rng.uniform(5, 30)
    return [round(max(0.0, base + 6 * math.sin(h / 24 * 2 * math.pi) + rng.gauss(0, 2)), 1) for h in range(24)]


def weather_payload(location_id: str, lat: float, lon: float, day: date) -> dict[str, Any]:
    rng = _rng(location_id, day, "weather")
    base_temp = 8 + 6 * math.sin((day.timetuple().tm_yday - 100) / 365 * 2 * math.pi) + (lat < 45) * 4
    hourly: dict[str, list[Any]] = {"time": _hours(day)}
    hourly["temperature_2m"] = [
        round(base_temp + 4 * math.sin((h - 9) / 24 * 2 * math.pi) + rng.gauss(0, 0.5), 1) for h in range(24)
    ]
    hourly["relative_humidity_2m"] = [int(min(100, max(20, 75 + rng.gauss(0, 10)))) for _ in range(24)]
    hourly["precipitation"] = [round(max(0.0, rng.gauss(-0.5, 1.0)), 1) for _ in range(24)]
    hourly["wind_speed_10m"] = _wind_series(location_id, day)
    hourly["cloud_cover"] = [int(min(100, max(0, rng.gauss(60, 25)))) for _ in range(24)]
    assert set(WEATHER_VARIABLES) <= hourly.keys()
    return {
        "latitude": lat,
        "longitude": lon,
        "generationtime_ms": 0.1,
        "utc_offset_seconds": 0,
        "timezone": "GMT",
        "timezone_abbreviation": "GMT",
        "elevation": 35.0,
        "hourly_units": {
            "time": "iso8601",
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "precipitation": "mm",
            "wind_speed_10m": "km/h",
            "cloud_cover": "%",
        },
        "hourly": hourly,
    }


def air_quality_payload(location_id: str, lat: float, lon: float, day: date) -> dict[str, Any]:
    rng = _rng(location_id, day, "air")
    wind = _wind_series(location_id, day)
    # Plus de vent => meilleure dispersion => moins de particules (relation recherchée dans les marts).
    pm25 = [round(max(1.0, 30 - 0.8 * w + rng.gauss(0, 3)), 1) for w in wind]
    hourly: dict[str, list[Any]] = {"time": _hours(day), "pm2_5": pm25}
    hourly["pm10"] = [round(max(0.0, v * 1.6 + rng.gauss(0, 2)), 1) for v in pm25]
    hourly["nitrogen_dioxide"] = [round(max(0.0, 25 + rng.gauss(0, 8)), 1) for _ in range(24)]
    hourly["ozone"] = [round(max(0.0, 50 + 20 * math.sin((h - 6) / 24 * 2 * math.pi)), 1) for h in range(24)]
    hourly["european_aqi"] = [int(min(150, v * 2)) for v in pm25]
    assert set(AIR_QUALITY_VARIABLES) <= hourly.keys()
    return {
        "latitude": lat,
        "longitude": lon,
        "generationtime_ms": 0.1,
        "utc_offset_seconds": 0,
        "timezone": "GMT",
        "timezone_abbreviation": "GMT",
        "elevation": 35.0,
        "hourly_units": {"time": "iso8601", "pm10": "μg/m³", "pm2_5": "μg/m³"},
        "hourly": hourly,
    }


def payload_for(source: str, location_id: str, lat: float, lon: float, day: date) -> dict[str, Any]:
    factory = weather_payload if source == "weather" else air_quality_payload
    return factory(location_id, lat, lon, day)
