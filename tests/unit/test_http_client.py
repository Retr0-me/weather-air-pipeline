import pytest
import requests
import responses

from ingestion.http_client import ApiError, HttpClient

URL = "https://api.example.test/v1/forecast"


def make_client(sleeps: list[float], max_retries: int = 3) -> HttpClient:
    return HttpClient(max_retries=max_retries, backoff_base=1.0, min_interval=0.0, sleep=sleeps.append)


@responses.activate
def test_returns_json_on_success():
    responses.get(URL, json={"ok": True})
    assert make_client([]).get_json(URL, {"a": 1}) == {"ok": True}


@responses.activate
def test_retries_on_429_then_succeeds_and_honours_retry_after():
    responses.get(URL, status=429, headers={"Retry-After": "7"})
    responses.get(URL, status=503)
    responses.get(URL, json={"ok": True})
    sleeps: list[float] = []

    assert make_client(sleeps).get_json(URL, {}) == {"ok": True}
    assert len(responses.calls) == 3
    assert sleeps[0] == 7.0  # Retry-After respecté
    assert 1.0 <= sleeps[1] <= 2.0  # backoff exponentiel : base * 2**1 * jitter[0.5, 1]


@responses.activate
def test_retries_on_connection_error():
    responses.get(URL, body=requests.ConnectionError("boom"))
    responses.get(URL, json={"ok": True})
    assert make_client([]).get_json(URL, {}) == {"ok": True}


@responses.activate
def test_does_not_retry_client_errors():
    responses.get(URL, status=400, json={"error": True, "reason": "bad latitude"})
    with pytest.raises(ApiError, match="HTTP 400"):
        make_client([]).get_json(URL, {})
    assert len(responses.calls) == 1


@responses.activate
def test_gives_up_after_max_retries():
    for _ in range(4):
        responses.get(URL, status=500)
    sleeps: list[float] = []
    with pytest.raises(ApiError, match="relances épuisées"):
        make_client(sleeps, max_retries=3).get_json(URL, {})
    assert len(responses.calls) == 4
    assert len(sleeps) == 3
