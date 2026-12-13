# affiche la commande Docker équivalente, utilisable telle quelle dans PowerShell.
.DEFAULT_GOAL := help
COMPOSE := docker compose
START ?=
END ?=

.PHONY: help env run stop logs status backfill shell test lint format sample dbt-build

help: ## Liste les commandes
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

env: ## Crée .env à partir de .env.example (si absent)
	@test -f .env || cp .env.example .env

run: env ## Construit et lance toute la pile (= docker compose up -d --build)
	$(COMPOSE) up -d --build

stop: ## Arrête la pile (les données sont conservées dans le volume)
	$(COMPOSE) down

logs: ## Suit les journaux du pipeline
	$(COMPOSE) logs -f pipeline

status: ## Affiche l'état du dernier run
	$(COMPOSE) exec pipeline cat /data/pipeline_status.json

backfill: ## Rejoue une période : make backfill START=2026-11-01 END=2026-11-30
	@test -n "$(START)" || (echo "Usage : make backfill START=AAAA-MM-JJ END=AAAA-MM-JJ" && exit 1)
	$(COMPOSE) exec pipeline python -m orchestration run --start $(START) --end $(or $(END),$(START))

shell: ## Ouvre un shell dans le conteneur pipeline
	$(COMPOSE) exec pipeline bash

# --- Développement local (venv Python 3.11 avec requirements/dev.txt) ---
test: ## Tests unitaires et d'intégration
	pytest -v

lint: ## Vérifie le style (ruff)
	ruff check . && ruff format --check .

format: ## Corrige le style automatiquement
	ruff check --fix . && ruff format .

sample: ## Charge un jeu d'exemple hors ligne dans data/warehouse.duckdb
	PYTHONPATH=ingestion/src:. python scripts/load_sample_data.py

dbt-build: ## dbt build sur la base locale
	cd dbt_project && dbt build --profiles-dir .