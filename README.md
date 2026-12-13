# weather-air-pipeline

Pipeline data local et 100 % gratuit. Il collecte chaque jour la météo et la qualité de l'air de cinq villes
françaises (API publique Open-Meteo, sans clé), les stocke en couches `raw → staging → marts` dans DuckDB,
les transforme et les teste avec dbt, les orchestre avec Prefect et les affiche dans un dashboard Streamlit.
Toute la pile se lance avec une seule commande Docker.

![Dashboard](docs/images/dashboard.png)
*Capture réalisée sur le jeu de données d'exemple synthétique (`scripts/load_sample_data.py`).*

## Le problème

Comment la météo (vent, pluie, température) influence-t-elle la qualité de l'air (PM2.5, PM10, NO₂, O₃)
d'une ville à l'autre, jour après jour ? Combien de jours dépassent les seuils journaliers de l'OMS ?

Le sujet sert surtout de prétexte à un pipeline construit comme en production : ingestion robuste et
idempotente, couches séparées, transformations versionnées, tests qualité qui bloquent, exécution planifiée,
alerte, backfill, CI et décisions d'architecture documentées.

## Architecture

```mermaid
flowchart LR
    API["API Open-Meteo<br/>forecast · archive · air-quality"]

    subgraph DC["docker compose"]
        PS["prefect-server<br/>UI, historique, planif."]
        subgraph PIPE["conteneur pipeline"]
            ORCH["Flow Prefect<br/>quotidien + backfill"]
            ING["Ingestion Python<br/>retry/backoff, débit limité"]
            DBT["dbt build<br/>modèles + tests"]
            PUB["Publication atomique"]
        end
        subgraph WH["warehouse.duckdb"]
            RAW[("raw<br/>JSON brut horodaté")]
            STG[("staging<br/>vues typées")]
            MART[("marts<br/>tables métier")]
        end
        SERV[("serving.duckdb<br/>copie validée")]
        DASH["Streamlit :8501"]
        DOCS["Docs dbt :8080"]
    end

    ALERT["Alerte<br/>logs · alerts.log · webhook"]

    PS <--> ORCH
    ORCH --> ING
    API --> ING
    ING -->|"upsert (source, ville, jour)"| RAW
    ORCH --> DBT
    RAW --> STG --> MART
    DBT -.-> STG
    DBT -.-> MART
    DBT -->|"si tous les tests critiques passent"| PUB
    PUB --> SERV --> DASH
    DBT -->|"pipeline_status.json"| DASH
    DBT --> DOCS
    ORCH -->|"échec"| ALERT
```

| Couche | Contenu | Matérialisation |
|---|---|---|
| `raw.openmeteo_responses` | Réponse JSON inchangée, une ligne par (source, ville, jour UTC), avec `run_id`, `ingested_at` et un hash | table, clé primaire |
| `staging.stg_openmeteo__*` | JSON déplié en lignes horaires, typé, renommé avec unités | vues |
| `marts.fct_hourly_weather_air` | Faits horaires ville × heure, météo + polluants + catégorie AQI | table |
| `marts.mart_daily_city` | Agrégats journaliers, dépassements des seuils OMS | table |
| `marts.mart_wind_pollution` | PM2.5 moyen par tranche de vent | table |

## Démarrage en 3 commandes

Prérequis : [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows, macOS) ou Docker
Engine + Compose (Linux). Rien d'autre.

```bash
git clone https://github.com/<votre-compte>/weather-air-pipeline.git && cd weather-air-pipeline
cp .env.example .env          # PowerShell : Copy-Item .env.example .env
docker compose up -d --build
```

| Service | URL |
|---|---|
| Dashboard | http://localhost:8501 |
| Prefect : runs, journaux, planification | http://localhost:4200 |
| Documentation dbt et lignage | http://localhost:8080 |

Au premier démarrage, le pipeline charge automatiquement les 30 derniers jours (`BOOTSTRAP_DAYS`), ce qui
prend quelques minutes. Il s'exécute ensuite chaque jour à 6 h (heure de Paris) sur la veille.

### Commandes utiles

Avec `make` (macOS, Linux, ou Windows via Git Bash ou WSL) ou directement avec Docker :

| Besoin | make | Commande équivalente |
|---|---|---|
| Lancer / arrêter | `make run` / `make stop` | `docker compose up -d --build` / `docker compose down` |
| Journaux du pipeline | `make logs` | `docker compose logs -f pipeline` |
| État du dernier run | `make status` | `docker compose exec pipeline cat /data/pipeline_status.json` |
| **Backfill** d'une période | `make backfill START=2026-10-01 END=2026-10-31` | `docker compose exec pipeline python -m orchestration run --start 2026-10-01 --end 2026-10-31` |
| Run immédiat (hier) | — | `docker compose exec pipeline python -m orchestration run` |

Le backfill est aussi disponible depuis l'UI Prefect : deployment `daily` → *Run* → *Custom run*, puis
renseigner `start_date` et `end_date`. Les jours de plus de 85 jours passent automatiquement par l'API
d'archive. Rejouer une période déjà chargée ne crée aucun doublon.

### Développement local (sans Docker)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install --no-deps --only-binary=:all: -r requirements/dev.txt
make lint test                                       # ou : ruff check . ; pytest -v
```

## Qualité des données

`dbt build` exécute **47 tests** à chaque run, dans l'ordre du lignage :

- génériques : `not_null`, `unique`, `accepted_values`, `relationships`, plages plausibles (`value_between`),
  clés composites (`unique_combination`) ;
- 5 règles personnalisées : pas d'observation dans le futur, min ≤ moyenne ≤ max, tranches AQI contiguës
  (critiques) ; couverture horaire complète et fraîcheur (avertissements).

Un test **critique** en échec arrête le pipeline : les modèles en aval sont sautés, l'alerte part et la base
du dashboard **n'est pas remplacée**. Un **avertissement** est signalé sans bloquer. Le dashboard affiche la
fraîcheur, l'état du dernier run et le taux de tests réussis. Détails dans
[ADR 0005](docs/adr/0005-strategie-tests-qualite.md).

## Alertes

En cas d'échec : journal `ERROR` visible dans Prefect et `docker compose logs`, ligne ajoutée à
`/data/alerts.log`, bandeau rouge sur le dashboard et, si `ALERT_WEBHOOK_URL` est renseignée, une
notification push. Avec [ntfy.sh](https://ntfy.sh), c'est gratuit et sans compte : il suffit d'une URL
`https://ntfy.sh/<sujet-secret>` et de l'application ntfy.

## Tests et CI

- `tests/unit` : client HTTP (relances sur 429/5xx, `Retry-After`, backoff, pas de relance sur 4xx),
  planification des requêtes, validation des réponses, idempotence de l'ingestion. L'API est simulée avec
  `responses`.
- `tests/integration` : bout en bout avec un vrai DuckDB et un vrai `dbt build` (succès, réingestion sans
  doublon, blocage sur une donnée corrompue, flow Prefect en échec → statut + alerte, aucune publication).
- GitHub Actions (`.github/workflows/ci.yml`) : ruff, tests, puis `dbt build` sur un jeu d'exemple généré
  hors ligne.

## Structure du dépôt

```
ingestion/src/ingestion/   client HTTP robuste, requêtes Open-Meteo, écriture idempotente dans raw
dbt_project/               modèles staging et marts, tests génériques et règles personnalisées, seed AQI
orchestration/             flow Prefect, étapes du pipeline, alerte, publication ; Dockerfile du pipeline
dashboard/                 application Streamlit ; Dockerfile
tests/                     unitaires, intégration, fabrique de réponses synthétiques
scripts/                   chargement d'un jeu d'exemple hors ligne
requirements/              dépendances directes (*.in) et verrouillées (*.txt)
docs/adr/                  décisions d'architecture
```

## Décisions d'architecture

| ADR | Décision |
|---|---|
| [0001](docs/adr/0001-duckdb-vs-postgres.md) | DuckDB plutôt que PostgreSQL |
| [0002](docs/adr/0002-elt-vs-etl.md) | ELT plutôt qu'ETL |
| [0003](docs/adr/0003-orchestrateur.md) | Prefect plutôt que cron ou Airflow |
| [0004](docs/adr/0004-idempotence.md) | Idempotence : grain fixe d'un jour, clé naturelle, upsert |
| [0005](docs/adr/0005-strategie-tests-qualite.md) | Tests qualité à deux niveaux de sévérité |
| [0006](docs/adr/0006-publication-base-de-lecture.md) | Publication atomique d'une base de lecture |

Préparation à l'oral : [docs/questions-entretien.md](docs/questions-entretien.md).

## Limites

- **Données modélisées, pas mesurées** : la météo vient de modèles numériques, les polluants du modèle CAMS.
  Ce ne sont pas des capteurs ; une comparaison avec les stations réelles reste à faire.
- **Jour UTC** : les agrégats journaliers sont calculés en UTC, décalés d'1 à 2 h par rapport au jour civil
  français. C'est le prix d'une absence totale d'heures en double ou manquantes au changement d'heure.
- **Valeurs révisées** : la veille est lue dans l'API *forecast* (meilleure estimation à J+1). Une réanalyse
  plus tardive peut légèrement différer ; un backfill ultérieur remplace proprement les valeurs.
- **DuckDB, un seul écrivain** : adapté à ce volume, pas à de nombreux utilisateurs concurrents.
- **API gratuite sans garantie de service**, usage non commercial uniquement (Open-Meteo, CC BY 4.0).
- Les relances couvrent les incidents courts. Une panne de plusieurs heures se rattrape par un backfill.

## Ce que je changerais pour passer en production

| Sujet | Local (ce projet) | Production |
|---|---|---|
| Stockage | Fichier DuckDB dans un volume Docker | Brut en Parquet sur stockage objet (S3, GCS), partitionné par jour, avec rétention ; entrepôt managé (BigQuery, Snowflake ou MotherDuck) |
| Transformations | dbt complet à chaque run | Modèles incrémentaux (`merge` sur la clé naturelle), `dbt build --select state:modified+` en CI, environnements dev/prod séparés |
| Orchestration | Serveur Prefect local, SQLite | Prefect Cloud ou orchestrateur managé (Cloud Composer, MWAA) ; workers sur Kubernetes ou ECS |
| Supervision | Logs, `alerts.log`, webhook | Métriques (durée, lignes ingérées, taux d'échec) vers Prometheus/Grafana ou Datadog ; alertes vers l'astreinte (PagerDuty, Slack) ; SLO de fraîcheur ; observabilité data (Elementary, Monte Carlo) |
| Secrets | Fichier `.env` local | Gestionnaire de secrets (Vault, AWS Secrets Manager, GCP Secret Manager), injectés au runtime, rotation |
| Sécurité | Conteneurs non root | Réseau privé, IAM au moindre privilège, images scannées (Trivy), dépendances surveillées (Dependabot) |
| Déploiement | `docker compose` | Images publiées dans un registre, infrastructure en code (Terraform), CD par environnement |
| Source | API gratuite non commerciale | Abonnement Open-Meteo (SLA, usage commercial) ou instance auto-hébergée (le serveur est open source) |
| Coûts | 0 € | Quelques dizaines d'euros par mois à ce volume : stockage objet et requêtes d'entrepôt quasi négligeables ; l'orchestrateur managé et l'abonnement API dominent |

## Attribution

Données : *Weather data by [Open-Meteo.com](https://open-meteo.com/)*, licence
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
