FROM python:3.11.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_THEME_PRIMARY_COLOR="#257de0"

WORKDIR /app

COPY requirements/dashboard.txt requirements/dashboard.txt
RUN pip install --no-deps --only-binary=:all: -r requirements/dashboard.txt

COPY dashboard/app.py dashboard/app.py

# Même uid que l'image pipeline : le volume partagé /data doit appartenir à cet utilisateur,
# quel que soit le conteneur qui l'initialise en premier.
RUN useradd --create-home --uid 1000 app && mkdir -p /data && chown app:app /data
USER app

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"

CMD ["streamlit", "run", "dashboard/app.py", "--server.port=8501", "--server.address=0.0.0.0"]
