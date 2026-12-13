# ADR 0003 — Prefect comme orchestrateur

- **Statut** : accepté
- **Date** : 2026-12-13

## Contexte

Le pipeline doit s'exécuter chaque jour, relancer une étape qui échoue, produire des journaux lisibles,
alerter en cas d'échec et permettre de rejouer une période passée (backfill). Le tout en local,
avec Docker, sur une machine personnelle (RAM limitée, Windows).

## Options

| Option | Pour | Contre |
|---|---|---|
| **cron** (conteneur + crontab) | Trivial, aucune dépendance, très léger | Pas d'historique des runs ni d'interface ; relances, alertes et backfill à coder entièrement ; fuseaux et journaux pénibles ; cron dans un conteneur est un piège classique (variables d'environnement, PID 1) |
| **Prefect 3** | Code Python pur (`@flow`, `@task`) ; relances par tâche ; UI avec historique, journaux, planification cron + fuseau horaire ; runs paramétrés = backfill natif ; 2 conteneurs légers | Une dépendance de plus ; serveur à faire tourner (SQLite embarqué ici) |
| **Airflow** | Standard de l'industrie, écosystème énorme | Lourd en local : webserver, scheduler, triggerer, base de métadonnées (~4 Go de RAM recommandés) ; modèle de DAG plus verbeux ; disproportionné pour 3 étapes |

## Décision

**Prefect 3**, avec un serveur local (`prefect-server`) et un processus `serve()` dans le conteneur `pipeline`.

- Planification : `Cron(SCHEDULE_CRON, timezone=SCHEDULE_TIMEZONE)`, par défaut à 6 h, heure de Paris.
- Relances : `ingest_task(retries=2, retry_delay_seconds=120)`. C'est sûr parce que l'ingestion est
  idempotente ([ADR 0004](0004-idempotence.md)).
- Concurrence : `limit=1`, jamais deux runs simultanés (DuckDB n'accepte qu'un écrivain).
- Backfill : le même flow, paramétré par `start_date`/`end_date`
  (`python -m orchestration run --start … --end …`, ou « Run » depuis l'UI).
- Alerte : journal `ERROR`, fichier `alerts.log`, webhook optionnel (ex. ntfy.sh, gratuit) et
  `pipeline_status.json`, que le dashboard affiche.

## Conséquences

- La logique métier reste dans `orchestration/pipeline.py`, en Python pur, testable sans Prefect.
  `flows.py` n'est qu'une fine couche d'orchestration : changer d'orchestrateur ne touche pas au métier.
- En production, on remplacerait le serveur local par Prefect Cloud ou un orchestrateur managé
  (Cloud Composer, MWAA, Dagster+) sans réécrire les étapes.
