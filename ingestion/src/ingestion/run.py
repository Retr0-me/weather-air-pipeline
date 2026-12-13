"""Point d'entrée de l'ingestion : `python -m ingestion --start AAAA-MM-JJ --end AAAA-MM-JJ`."""

from __future__ import annotations

import argparse
import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from ingestion.config import Settings
from ingestion.http_client import ApiError, HttpClient
from ingestion.openmeteo import PayloadError, plan_requests, validate_payload
from ingestion.storage import connect, upsert_response

logger = logging.getLogger(__name__)


@dataclass
class IngestionReport:
    run_id: str
    requested: int = 0
    stored: int = 0
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures


def utc_today() -> date:
    return datetime.now(UTC).date()


def ingest(
    start: date,
    end: date,
    settings: Settings | None = None,
    client: HttpClient | None = None,
    today: date | None = None,
) -> IngestionReport:
    settings = settings or Settings.from_env()
    today = today or utc_today()
    client = client or HttpClient(
        timeout=settings.http_timeout_seconds,
        max_retries=settings.http_max_retries,
        backoff_base=settings.http_backoff_base_seconds,
        min_interval=settings.http_min_interval_seconds,
    )
    report = IngestionReport(run_id=uuid.uuid4().hex[:12])
    requests_ = plan_requests(start, end, settings, today)
    report.requested = len(requests_)
    logger.info("Run %s : %d requêtes (%s → %s)", report.run_id, len(requests_), start, end)

    con = connect(settings.duckdb_path)
    try:
        for req in requests_:
            label = f"{req.source}/{req.location.location_id}/{req.day}"
            try:
                payload = client.get_json(req.url, req.params)
                validate_payload(payload, req.source)
            except (ApiError, PayloadError) as exc:
                # On continue les autres villes/jours : un échec isolé ne doit pas tout bloquer,
                # mais le run sera marqué en échec à la fin.
                logger.error("Échec %s : %s", label, exc)
                report.failures.append(f"{label}: {exc}")
                continue
            upsert_response(con, req, payload, report.run_id)
            report.stored += 1
    finally:
        con.close()

    logger.info(
        "Run %s terminé : %d/%d stockées, %d échecs",
        report.run_id,
        report.stored,
        report.requested,
        len(report.failures),
    )
    return report


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    yesterday = utc_today() - timedelta(days=1)
    parser = argparse.ArgumentParser(description="Ingestion Open-Meteo vers raw")
    parser.add_argument("--start", type=date.fromisoformat, default=yesterday)
    parser.add_argument("--end", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    report = ingest(args.start, args.end or args.start)
    return 0 if report.ok else 1
