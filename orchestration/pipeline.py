"""Étapes du pipeline en Python pur, indépendantes de l'orchestrateur (testables sans Prefect)."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import requests

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class PipelinePaths:
    warehouse: Path
    serving: Path
    status: Path
    alerts_log: Path
    dbt_project: Path
    dbt_target: Path

    @classmethod
    def from_env(cls) -> PipelinePaths:
        env = os.environ.get
        data = Path(env("DATA_DIR", str(ROOT / "data")))
        return cls(
            warehouse=Path(env("DUCKDB_PATH", str(data / "warehouse.duckdb"))),
            serving=Path(env("SERVING_DB_PATH", str(data / "serving.duckdb"))),
            status=Path(env("STATUS_PATH", str(data / "pipeline_status.json"))),
            alerts_log=Path(env("ALERTS_LOG_PATH", str(data / "alerts.log"))),
            dbt_project=Path(env("DBT_PROJECT_DIR", str(ROOT / "dbt_project"))),
            dbt_target=Path(env("DBT_TARGET_PATH", str(data / "dbt_target"))),
        )


@dataclass
class QualityReport:
    passed: int = 0
    warned: int = 0
    failed: int = 0
    skipped: int = 0
    issues: list[dict[str, str]] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.passed + self.warned + self.failed + self.skipped


class DbtBuildError(RuntimeError):
    def __init__(self, message: str, quality: QualityReport) -> None:
        super().__init__(message)
        self.quality = quality


def parse_run_results(path: Path) -> QualityReport:
    """Résume les tests de `run_results.json` (warn = non bloquant, fail/error = critique)."""
    report = QualityReport()
    if not path.exists():
        return report
    for result in json.loads(path.read_text(encoding="utf-8")).get("results", []):
        uid = result.get("unique_id", "")
        status = result.get("status")
        if not uid.startswith("test."):
            if status == "error":
                report.failed += 1
                report.issues.append({"name": uid, "status": "error", "message": result.get("message") or ""})
            continue
        name = uid.split(".")[2]
        if status == "pass":
            report.passed += 1
        elif status == "warn":
            report.warned += 1
            report.issues.append({"name": name, "status": "warn", "message": result.get("message") or ""})
        elif status in ("fail", "error"):
            report.failed += 1
            report.issues.append({"name": name, "status": status, "message": result.get("message") or ""})
        else:
            report.skipped += 1
    return report


def _run_dbt(args: list[str], paths: PipelinePaths) -> int:
    cmd = ["dbt", *args, "--project-dir", str(paths.dbt_project), "--profiles-dir", str(paths.dbt_project)]
    env = {**os.environ, "DUCKDB_PATH": str(paths.warehouse), "DBT_TARGET_PATH": str(paths.dbt_target)}
    logger.info("Exécution : %s", " ".join(cmd))
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    for line in proc.stdout.splitlines():
        logger.info("dbt | %s", line)
    if proc.stderr.strip():
        logger.warning("dbt stderr | %s", proc.stderr.strip())
    return proc.returncode


def dbt_build(paths: PipelinePaths) -> QualityReport:
    """Exécute modèles + tests dans l'ordre du lignage. Lève DbtBuildError si un test critique échoue."""
    code = _run_dbt(["build"], paths)
    quality = parse_run_results(paths.dbt_target / "run_results.json")
    if code != 0:
        raise DbtBuildError(f"dbt build en échec ({quality.failed} test(s)/modèle(s) critique(s) KO)", quality)
    return quality


def dbt_docs_generate(paths: PipelinePaths) -> None:
    if _run_dbt(["docs", "generate"], paths) != 0:
        logger.warning("dbt docs generate a échoué (non bloquant)")


def publish_serving_copy(paths: PipelinePaths) -> None:
    """Copie la base validée vers la base lue par le dashboard, en remplacement atomique.

    Le dashboard ne lit jamais une base en cours d'écriture : il voit soit l'ancienne version
    complète, soit la nouvelle (DuckDB n'accepte qu'un seul processus écrivain à la fois).
    """
    with duckdb.connect(str(paths.warehouse)) as con:
        con.execute("CHECKPOINT")  # vide le WAL dans le fichier principal avant copie
    tmp = paths.serving.with_suffix(".tmp")
    shutil.copy2(paths.warehouse, tmp)
    os.replace(tmp, paths.serving)
    logger.info("Base de lecture publiée : %s", paths.serving)


def write_status(paths: PipelinePaths, status: dict[str, Any]) -> None:
    paths.status.parent.mkdir(parents=True, exist_ok=True)
    tmp = paths.status.with_suffix(".tmp")
    tmp.write_text(json.dumps(status, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, paths.status)


def read_status(paths: PipelinePaths) -> dict[str, Any]:
    if not paths.status.exists():
        return {}
    return json.loads(paths.status.read_text(encoding="utf-8"))


def build_status(
    state: str,
    start: str,
    end: str,
    quality: QualityReport | None,
    error: str | None,
    previous: dict[str, Any],
) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat(timespec="seconds")
    return {
        "state": state,  # success | failed
        "finished_at_utc": now,
        "window": {"start": start, "end": end},
        "error": error,
        "quality": asdict(quality) if quality else None,
        "last_success_at_utc": now if state == "success" else previous.get("last_success_at_utc"),
    }


def send_alert(message: str, paths: PipelinePaths) -> None:
    """Alerte simple : journal ERROR + fichier alerts.log + webhook optionnel (ex. ntfy.sh, gratuit)."""
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    logger.error("ALERTE PIPELINE : %s", message)
    paths.alerts_log.parent.mkdir(parents=True, exist_ok=True)
    with paths.alerts_log.open("a", encoding="utf-8") as fh:
        fh.write(f"{stamp} {message}\n")
    url = os.environ.get("ALERT_WEBHOOK_URL", "").strip()
    if url:
        try:
            requests.post(
                url,
                data=f"[weather-air-pipeline] {message}".encode(),
                headers={"Title": "Pipeline en echec", "Priority": "high"},
                timeout=10,
            )
        except requests.RequestException as exc:  # l'alerte ne doit jamais masquer l'erreur d'origine
            logger.warning("Envoi du webhook d'alerte impossible : %s", exc)
