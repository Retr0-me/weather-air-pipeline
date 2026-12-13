"""Construction des requêtes Open-Meteo et validation minimale des réponses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from ingestion.config import Location, Settings

WEATHER_VARIABLES = (
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "wind_speed_10m",
    "cloud_cover",
)
AIR_QUALITY_VARIABLES = ("pm10", "pm2_5", "nitrogen_dioxide", "ozone", "european_aqi")

SOURCES = ("weather", "air_quality")


class PayloadError(ValueError):
    """Réponse 200 mais inexploitable (structure inattendue)."""


@dataclass(frozen=True)
class ApiRequest:
    source: str
    location: Location
    day: date
    url: str
    params: dict[str, Any]


def weather_url_for(day: date, today: date, settings: Settings) -> str:
    """L'API forecast couvre les ~3 derniers mois ; au-delà on passe par l'archive (backfill).

    L'archive (réanalyse ERA5) a quelques jours de retard : elle ne convient pas au run quotidien.
    """
    if (today - day).days <= settings.forecast_max_past_days:
        return settings.forecast_url
    return settings.archive_url


def build_request(source: str, location: Location, day: date, today: date, settings: Settings) -> ApiRequest:
    if source not in SOURCES:
        raise ValueError(f"Source inconnue : {source}")
    variables = WEATHER_VARIABLES if source == "weather" else AIR_QUALITY_VARIABLES
    url = weather_url_for(day, today, settings) if source == "weather" else settings.air_quality_url
    params = {
        "latitude": location.latitude,
        "longitude": location.longitude,
        "hourly": ",".join(variables),
        "start_date": day.isoformat(),
        "end_date": day.isoformat(),
        # Tout est stocké en UTC : pas d'heure en double ni manquante aux changements d'heure.
        "timezone": "GMT",
    }
    return ApiRequest(source, location, day, url, params)


def plan_requests(start: date, end: date, settings: Settings, today: date) -> list[ApiRequest]:
    """Une requête par (source, ville, jour) : c'est l'unité d'idempotence de la couche raw."""
    if end < start:
        raise ValueError("end_date doit être >= start_date")
    if end >= today:
        # Un jour pas encore terminé donnerait des agrégats journaliers faux.
        raise ValueError("Seuls les jours révolus (< aujourd'hui) sont ingérés")
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    return [
        build_request(source, loc, day, today, settings)
        for day in days
        for loc in settings.locations
        for source in SOURCES
    ]


def validate_payload(payload: dict[str, Any], source: str) -> None:
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict) or "time" not in hourly:
        raise PayloadError(f"{source}: bloc 'hourly.time' absent")
    expected = WEATHER_VARIABLES if source == "weather" else AIR_QUALITY_VARIABLES
    n = len(hourly["time"])
    if n == 0:
        raise PayloadError(f"{source}: aucune heure renvoyée")
    for var in expected:
        if var not in hourly:
            raise PayloadError(f"{source}: variable '{var}' absente")
        if len(hourly[var]) != n:
            raise PayloadError(f"{source}: longueur incohérente pour '{var}'")
