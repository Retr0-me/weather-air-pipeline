# Image du pipeline : ingestion + dbt + orchestration Prefect.
FROM python:3.11.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/ingestion/src:/app \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false

WORKDIR /app

COPY requirements/pipeline.txt requirements/pipeline.txt
# --only-binary : aucune compilation ni téléchargement caché pendant le build ; échoue clairement sinon.
RUN pip install --no-deps --only-binary=:all: -r requirements/pipeline.txt

COPY ingestion/ ingestion/
COPY dbt_project/ dbt_project/
COPY orchestration/ orchestration/

# Utilisateur non root : un conteneur compromis n'a pas les droits root sur l'hôte.
RUN useradd --create-home --uid 1000 app && mkdir -p /data && chown app:app /data
USER app

CMD ["python", "-m", "orchestration", "serve"]
