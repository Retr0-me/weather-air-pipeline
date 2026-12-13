from datetime import date

import pytest

from ingestion.config import Settings, parse_locations
from ingestion.openmeteo import PayloadError, build_request, plan_requests, validate_payload
from tests.fixtures.factory import weather_payload

TODAY = date(2026, 12, 13)


def settings() -> Settings:
    return Settings(
        forecast_url="F",
        archive_url="A",
        air_quality_url="Q",
        locations=parse_locations("paris:48.85:2.35,lyon:45.76:4.83"),
    )


def test_parse_locations_rejects_bad_input():
    with pytest.raises(ValueError):
        parse_locations("paris:48.85")
    with pytest.raises(ValueError):
        parse_locations("paris:1:2,paris:3:4")


def test_plan_requests_one_per_source_location_day():
    reqs = plan_requests(date(2026, 12, 10), date(2026, 12, 12), settings(), TODAY)
    assert len(reqs) == 3 * 2 * 2
    assert len({(r.source, r.location.location_id, r.day) for r in reqs}) == len(reqs)


def test_plan_requests_refuses_today_or_inverted_range():
    with pytest.raises(ValueError):
        plan_requests(TODAY, TODAY, settings(), TODAY)
    with pytest.raises(ValueError):
        plan_requests(date(2026, 12, 5), date(2026, 12, 1), settings(), TODAY)


def test_weather_uses_archive_for_old_days_and_utc():
    loc = settings().locations[0]
    recent = build_request("weather", loc, date(2026, 12, 1), TODAY, settings())
    old = build_request("weather", loc, date(2025, 1, 1), TODAY, settings())
    assert recent.url == "F" and old.url == "A"
    assert recent.params["timezone"] == "GMT"
    assert build_request("air_quality", loc, date(2025, 1, 1), TODAY, settings()).url == "Q"


def test_validate_payload():
    good = weather_payload("paris", 48.85, 2.35, date(2026, 12, 12))
    validate_payload(good, "weather")

    missing = {**good, "hourly": {k: v for k, v in good["hourly"].items() if k != "cloud_cover"}}
    with pytest.raises(PayloadError, match="cloud_cover"):
        validate_payload(missing, "weather")

    ragged = {**good, "hourly": {**good["hourly"], "precipitation": [0.0]}}
    with pytest.raises(PayloadError, match="longueur"):
        validate_payload(ragged, "weather")
