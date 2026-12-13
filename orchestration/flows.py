"""Flow Prefect : planification quotidienne, relances, journaux, alerte et backfill.

Commandes (dans le conteneur `pipeline`) :
    python -m orchestration serve                                    # planification quotidienne
    python -m orchestration run                                      # un run immédiat (hier, UTC)
    python -m orchestration run --start 2026-11-01 --end 2026-11-30  # backfill d'une période
"""

from __future__ import annotations

import argparse
import logging
import os
from datetime import date, timedelta

from prefect import flow, get_run_logger, task
from prefect.schedules import Cron

from ingestion.run import ingest, utc_today
from orchestration.pipeline import (
    DbtBuildError,
    PipelinePaths,
    QualityReport,
    build_status,
    dbt_build,
    dbt_docs_generate,
    publish_serving_copy,
    read_status,
    send_alert,
    write_status,
)


class IngestionFailed(RuntimeError):
    pass


# Relancer cette tâche est sûr parce que l'écriture dans raw est idempotente.
@task(retries=2, retry_delay_seconds=120)
def ingest_task(start: date, end: date) -> int:
    report = ingest(start, end)
    if not report.ok:
        raise IngestionFailed(f"{len(report.failures)} requête(s) en échec, ex. : {report.failures[0]}")
    return report.stored


@task
def dbt_build_task(paths: PipelinePaths) -> QualityReport:
    return dbt_build(paths)


@task
def publish_task(paths: PipelinePaths) -> None:
    dbt_docs_generate(paths)
    publish_serving_copy(paths)


@flow(name="weather-air-pipeline", log_prints=True)
def weather_air_pipeline(start_date: date | None = None, end_date: date | None = None) -> dict:
    logger = get_run_logger()
    paths = PipelinePaths.from_env()
    start = start_date or utc_today() - timedelta(days=1)
    end = end_date or start
    previous = read_status(paths)
    quality: QualityReport | None = None
    try:
        stored = ingest_task(start, end)
        logger.info("%d réponses stockées dans raw", stored)
        quality = dbt_build_task(paths)
        publish_task(paths)
    except Exception as exc:
        if isinstance(exc, DbtBuildError):
            quality = exc.quality
        status = build_status("failed", str(start), str(end), quality, str(exc), previous)
        write_status(paths, status)
        send_alert(f"Run {start} → {end} en échec : {exc}", paths)
        raise
    status = build_status("success", str(start), str(end), quality, None, previous)
    write_status(paths, status)
    logger.info("Run réussi : %d tests OK, %d avertissement(s)", quality.passed, quality.warned)
    return status


def bootstrap_if_empty() -> None:
    """Au tout premier démarrage, charge un historique récent pour que le dashboard ne soit pas vide."""
    paths = PipelinePaths.from_env()
    if paths.serving.exists():
        return
    days = int(os.environ.get("BOOTSTRAP_DAYS", "30"))
    if days <= 0:
        return
    yesterday = utc_today() - timedelta(days=1)
    logging.getLogger(__name__).info("Premier démarrage : backfill des %d derniers jours", days)
    try:
        weather_air_pipeline(yesterday - timedelta(days=days - 1), yesterday)
    except Exception:  # l'échec est déjà journalisé et alerté ; on lance quand même la planification
        logging.getLogger(__name__).exception("Backfill initial en échec")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    parser = argparse.ArgumentParser(prog="python -m orchestration")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="planifie l'exécution quotidienne")
    run = sub.add_parser("run", help="exécute une fois (backfill si --start/--end)")
    run.add_argument("--start", type=date.fromisoformat)
    run.add_argument("--end", type=date.fromisoformat)
    args = parser.parse_args()

    if args.command == "run":
        weather_air_pipeline(args.start, args.end or args.start)
        return

    bootstrap_if_empty()
    weather_air_pipeline.serve(
        name="daily",
        schedules=[
            Cron(
                os.environ.get("SCHEDULE_CRON", "0 6 * * *"),
                timezone=os.environ.get("SCHEDULE_TIMEZONE", "Europe/Paris"),
            )
        ],
        limit=1,  # jamais deux runs en parallèle : DuckDB n'a qu'un écrivain
    )
