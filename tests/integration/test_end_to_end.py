"""Bout en bout : API simulée -> raw -> dbt build (modèles + tests) -> publication -> lecture.

Pas de réseau : l'API est simulée, mais DuckDB et dbt tournent pour de vrai.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import duckdb
import pytest
import responses

from ingestion.http_client import HttpClient
from ingestion.run import ingest, utc_today
from orchestration.pipeline import DbtBuildError, PipelinePaths, dbt_build, publish_serving_copy
from tests.fixtures.factory import payload_for

pytestmark = pytest.mark.integration

FORECAST = "https://forecast.test/v1/forecast"
AIR = "https://air.test/v1/air-quality"
COORDS = {(48.85, 2.35): "paris", (45.76, 4.83): "lyon"}


@pytest.fixture
def env(tmp_path, monkeypatch) -> PipelinePaths:
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "warehouse.duckdb"))
    monkeypatch.delenv("SERVING_DB_PATH", raising=False)
    monkeypatch.delenv("STATUS_PATH", raising=False)
    monkeypatch.delenv("ALERTS_LOG_PATH", raising=False)
    monkeypatch.delenv("DBT_TARGET_PATH", raising=False)
    monkeypatch.delenv("ALERT_WEBHOOK_URL", raising=False)
    monkeypatch.setenv("OPEN_METEO_FORECAST_URL", FORECAST)
    monkeypatch.setenv("OPEN_METEO_AIR_QUALITY_URL", AIR)
    monkeypatch.setenv("LOCATIONS", "paris:48.85:2.35,lyon:45.76:4.83")
    monkeypatch.setenv("HTTP_MIN_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("HTTP_MAX_RETRIES", "0")
    return PipelinePaths.from_env()


def api_callback(request):
    qs = parse_qs(urlparse(request.url).query)
    lat, lon = float(qs["latitude"][0]), float(qs["longitude"][0])
    source = "air_quality" if request.url.startswith(AIR) else "weather"
    day = date.fromisoformat(qs["start_date"][0])
    return 200, {}, json.dumps(payload_for(source, COORDS[(lat, lon)], lat, lon, day))


def mock_api() -> None:
    responses.add_callback(responses.GET, FORECAST, callback=api_callback)
    responses.add_callback(responses.GET, AIR, callback=api_callback)


def window() -> tuple[date, date]:
    end = utc_today() - timedelta(days=1)
    return end - timedelta(days=2), end


@responses.activate
def test_full_pipeline_success(env: PipelinePaths):
    mock_api()
    start, end = window()
    report = ingest(start, end, client=HttpClient(min_interval=0, max_retries=0))
    assert report.ok and report.stored == 3 * 2 * 2

    quality = dbt_build(env)
    assert quality.failed == 0 and quality.passed > 40

    publish_serving_copy(env)
    with duckdb.connect(str(env.serving), read_only=True) as con:
        assert con.execute("select count(*) from marts.mart_daily_city").fetchone()[0] == 3 * 2
        assert con.execute("select count(*) from marts.fct_hourly_weather_air").fetchone()[0] == 3 * 2 * 24
        # Re-ingérer la même période ne change rien en aval (idempotence de bout en bout).
    ingest(start, end, client=HttpClient(min_interval=0, max_retries=0))
    dbt_build(env)
    with duckdb.connect(str(env.warehouse), read_only=True) as con:
        assert con.execute("select count(*) from marts.fct_hourly_weather_air").fetchone()[0] == 3 * 2 * 24


@responses.activate
def test_critical_test_failure_stops_pipeline(env: PipelinePaths):
    mock_api()
    start, end = window()
    ingest(start, end, client=HttpClient(min_interval=0, max_retries=0))
    # On corrompt une température (999 °C) : le test de plage critique doit bloquer la suite.
    with duckdb.connect(str(env.warehouse)) as con:
        con.execute(
            """update raw.openmeteo_responses
               set payload = json_merge_patch(payload, '{"hourly": {"temperature_2m": [999'
                   || repeat(', 10', 23) || ']}}')
               where source = 'weather' and location_id = 'paris' and day = ?""",
            [end],
        )

    with pytest.raises(DbtBuildError) as err:
        dbt_build(env)
    failing = {issue["name"] for issue in err.value.quality.issues if issue["status"] != "warn"}
    assert any("temperature_c" in name for name in failing)
    assert err.value.quality.skipped > 0  # les marts en aval n'ont pas été construits


@responses.activate
def test_flow_failure_writes_status_and_alert(env: PipelinePaths, monkeypatch):
    from prefect.testing.utilities import prefect_test_harness

    from orchestration import flows

    responses.add(responses.GET, FORECAST, status=500)
    responses.add(responses.GET, AIR, status=500)
    monkeypatch.setattr(flows, "ingest_task", flows.ingest_task.with_options(retries=0))

    with prefect_test_harness(), pytest.raises(flows.IngestionFailed):
        flows.weather_air_pipeline(*window())

    status = json.loads(env.status.read_text(encoding="utf-8"))
    assert status["state"] == "failed" and "en échec" in status["error"]
    assert "en échec" in env.alerts_log.read_text(encoding="utf-8")
    assert not env.serving.exists()  # rien n'a été publié vers le dashboard
