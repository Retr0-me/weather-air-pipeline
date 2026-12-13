"""Ingestion de bout en bout côté Python, avec l'API simulée par `responses`."""

import json
from datetime import date
from urllib.parse import parse_qs, urlparse

import duckdb
import responses

from ingestion.config import Settings, parse_locations
from ingestion.http_client import HttpClient
from ingestion.run import ingest
from tests.fixtures.factory import payload_for

TODAY = date(2026, 12, 13)
FORECAST = "https://forecast.test/v1/forecast"
AIR = "https://air.test/v1/air-quality"


def make_settings(tmp_path) -> Settings:
    return Settings(
        forecast_url=FORECAST,
        archive_url="https://archive.test/v1/archive",
        air_quality_url=AIR,
        locations=parse_locations("paris:48.85:2.35,lyon:45.76:4.83"),
        duckdb_path=str(tmp_path / "wh.duckdb"),
    )


def fake_api(failing_location: str | None = None):
    """Callback qui renvoie une réponse cohérente avec les paramètres reçus."""

    def callback(request):
        qs = parse_qs(urlparse(request.url).query)
        lat, lon = float(qs["latitude"][0]), float(qs["longitude"][0])
        loc = "paris" if lat > 47 else "lyon"
        if loc == failing_location:
            return (400, {}, '{"error": true, "reason": "invalid"}')
        source = "air_quality" if request.url.startswith(AIR) else "weather"
        day = date.fromisoformat(qs["start_date"][0])
        return (200, {}, json.dumps(payload_for(source, loc, lat, lon, day)))

    return callback


def client() -> HttpClient:
    return HttpClient(max_retries=1, min_interval=0, sleep=lambda _: None)


def count(path: str) -> int:
    with duckdb.connect(path, read_only=True) as con:
        return con.execute("select count(*) from raw.openmeteo_responses").fetchone()[0]


@responses.activate
def test_ingest_is_idempotent(tmp_path):
    responses.add_callback(responses.GET, FORECAST, callback=fake_api())
    responses.add_callback(responses.GET, AIR, callback=fake_api())
    s = make_settings(tmp_path)

    first = ingest(date(2026, 12, 11), date(2026, 12, 12), s, client(), TODAY)
    assert first.ok and first.stored == 8
    assert count(s.duckdb_path) == 8

    second = ingest(date(2026, 12, 11), date(2026, 12, 12), s, client(), TODAY)
    assert second.ok
    assert count(s.duckdb_path) == 8  # relancer ne crée aucun doublon

    with duckdb.connect(s.duckdb_path, read_only=True) as con:
        run_ids = {r[0] for r in con.execute("select distinct run_id from raw.openmeteo_responses").fetchall()}
    assert run_ids == {second.run_id}  # les lignes ont été remplacées par le dernier run


@responses.activate
def test_ingest_reports_partial_failure_but_keeps_good_data(tmp_path):
    responses.add_callback(responses.GET, FORECAST, callback=fake_api(failing_location="lyon"))
    responses.add_callback(responses.GET, AIR, callback=fake_api(failing_location="lyon"))
    s = make_settings(tmp_path)

    report = ingest(date(2026, 12, 12), date(2026, 12, 12), s, client(), TODAY)
    assert not report.ok
    assert report.stored == 2 and len(report.failures) == 2
    assert count(s.duckdb_path) == 2
