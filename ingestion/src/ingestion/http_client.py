"""Client HTTP robuste : timeout, relances avec backoff exponentiel + jitter, limitation de débit."""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from typing import Any

import requests

logger = logging.getLogger(__name__)

# 429 = limite de débit dépassée ; 5xx = incident côté serveur. Les autres 4xx sont des erreurs
# de notre requête : relancer ne servirait à rien.
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class ApiError(RuntimeError):
    """Erreur définitive (non relançable ou relances épuisées)."""


class HttpClient:
    def __init__(
        self,
        timeout: float = 30.0,
        max_retries: int = 5,
        backoff_base: float = 2.0,
        min_interval: float = 0.2,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.min_interval = min_interval
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", "weather-air-pipeline/1.0 (projet étudiant)")
        self._sleep = sleep
        self._last_call = 0.0

    def _throttle(self) -> None:
        """Espace les appels pour rester sous la limite par minute de l'API."""
        wait = self.min_interval - (time.monotonic() - self._last_call)
        if wait > 0:
            self._sleep(wait)
        self._last_call = time.monotonic()

    def _backoff_delay(self, attempt: int, retry_after: str | None) -> float:
        if retry_after and retry_after.isdigit():
            return float(retry_after)
        # Backoff exponentiel plafonné à 60 s, avec jitter pour éviter les relances synchronisées.
        return min(60.0, self.backoff_base * 2**attempt) * random.uniform(0.5, 1.0)

    def get_json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        last_error: str = ""
        for attempt in range(self.max_retries + 1):
            self._throttle()
            retry_after = None
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            else:
                if response.status_code == 200:
                    return response.json()
                last_error = f"HTTP {response.status_code}: {response.text[:200]}"
                if response.status_code not in RETRYABLE_STATUS:
                    raise ApiError(f"{url} -> {last_error}")
                retry_after = response.headers.get("Retry-After")

            if attempt < self.max_retries:
                delay = self._backoff_delay(attempt, retry_after)
                logger.warning(
                    "Échec %s (tentative %d/%d), relance dans %.1fs",
                    last_error,
                    attempt + 1,
                    self.max_retries + 1,
                    delay,
                )
                self._sleep(delay)
        raise ApiError(f"{url} -> relances épuisées ({last_error})")
