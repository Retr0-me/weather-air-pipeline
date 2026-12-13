"""Paramètres lus depuis l'environnement (fichier .env chargé par Docker Compose)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Location:
    location_id: str
    latitude: float
    longitude: float


def parse_locations(raw: str) -> list[Location]:
    """Parse `paris:48.85:2.35,lyon:45.76:4.83` en liste de Location."""
    locations: list[Location] = []
    for item in filter(None, (part.strip() for part in raw.split(","))):
        try:
            name, lat, lon = item.split(":")
            locations.append(Location(name.strip().lower(), float(lat), float(lon)))
        except ValueError as exc:
            raise ValueError(f"LOCATIONS mal formé près de '{item}' (attendu nom:lat:lon)") from exc
    if not locations:
        raise ValueError("LOCATIONS est vide")
    ids = [loc.location_id for loc in locations]
    if len(ids) != len(set(ids)):
        raise ValueError("LOCATIONS contient des doublons")
    return locations


DEFAULT_LOCATIONS = (
    "paris:48.8566:2.3522,lyon:45.7640:4.8357,marseille:43.2965:5.3698,nantes:47.2184:-1.5536,lille:50.6292:3.0573"
)


@dataclass(frozen=True)
class Settings:
    forecast_url: str
    archive_url: str
    air_quality_url: str
    locations: list[Location] = field(default_factory=list)
    duckdb_path: str = "data/warehouse.duckdb"
    http_timeout_seconds: float = 30.0
    http_max_retries: int = 5
    http_backoff_base_seconds: float = 2.0
    http_min_interval_seconds: float = 0.2
    forecast_max_past_days: int = 85

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ.get
        return cls(
            forecast_url=env("OPEN_METEO_FORECAST_URL", "https://api.open-meteo.com/v1/forecast"),
            archive_url=env("OPEN_METEO_ARCHIVE_URL", "https://archive-api.open-meteo.com/v1/archive"),
            air_quality_url=env(
                "OPEN_METEO_AIR_QUALITY_URL",
                "https://air-quality-api.open-meteo.com/v1/air-quality",
            ),
            locations=parse_locations(env("LOCATIONS", DEFAULT_LOCATIONS)),
            duckdb_path=env("DUCKDB_PATH", "data/warehouse.duckdb"),
            http_timeout_seconds=float(env("HTTP_TIMEOUT_SECONDS", "30")),
            http_max_retries=int(env("HTTP_MAX_RETRIES", "5")),
            http_backoff_base_seconds=float(env("HTTP_BACKOFF_BASE_SECONDS", "2")),
            http_min_interval_seconds=float(env("HTTP_MIN_INTERVAL_SECONDS", "0.2")),
            forecast_max_past_days=int(env("FORECAST_MAX_PAST_DAYS", "85")),
        )
