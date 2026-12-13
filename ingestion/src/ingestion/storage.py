"""Écriture idempotente dans la couche raw (DuckDB)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from ingestion.openmeteo import ApiRequest

DDL = """
CREATE SCHEMA IF NOT EXISTS raw;
CREATE TABLE IF NOT EXISTS raw.openmeteo_responses (
    source          VARCHAR   NOT NULL,  -- 'weather' | 'air_quality'
    location_id     VARCHAR   NOT NULL,
    latitude        DOUBLE    NOT NULL,
    longitude       DOUBLE    NOT NULL,
    day             DATE      NOT NULL,  -- jour UTC couvert par la réponse
    endpoint_url    VARCHAR   NOT NULL,
    payload         JSON      NOT NULL,  -- réponse brute, inchangée
    payload_sha256  VARCHAR   NOT NULL,
    run_id          VARCHAR   NOT NULL,
    ingested_at     TIMESTAMP NOT NULL,  -- UTC
    PRIMARY KEY (source, location_id, day)
);
"""

UPSERT = """
INSERT OR REPLACE INTO raw.openmeteo_responses
    (source, location_id, latitude, longitude, day, endpoint_url,
     payload, payload_sha256, run_id, ingested_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def connect(path: str) -> duckdb.DuckDBPyConnection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(path)
    con.execute(DDL)
    return con


def upsert_response(
    con: duckdb.DuckDBPyConnection,
    request: ApiRequest,
    payload: dict[str, Any],
    run_id: str,
) -> None:
    """Rejouer le même (source, ville, jour) remplace la ligne : jamais de doublon."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    con.execute(
        UPSERT,
        [
            request.source,
            request.location.location_id,
            request.location.latitude,
            request.location.longitude,
            request.day,
            request.url,
            body,
            hashlib.sha256(body.encode()).hexdigest(),
            run_id,
            datetime.now(UTC).replace(tzinfo=None),
        ],
    )
