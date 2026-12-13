"""Charge un jeu de données d'exemple dans raw, sans appeler l'API (CI, démo hors ligne).

Usage : python scripts/load_sample_data.py [--days 14]
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta

from ingestion.config import Settings
from ingestion.openmeteo import plan_requests
from ingestion.storage import connect, upsert_response
from tests.fixtures.factory import payload_for


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=14)
    args = parser.parse_args()

    settings = Settings.from_env()
    today = datetime.now(UTC).date()
    start, end = today - timedelta(days=args.days), today - timedelta(days=1)
    con = connect(settings.duckdb_path)
    for req in plan_requests(start, end, settings, today):
        loc = req.location
        upsert_response(
            con, req, payload_for(req.source, loc.location_id, loc.latitude, loc.longitude, req.day), "sample"
        )
    con.close()
    print(f"Jeu d'exemple chargé : {start} → {end}, {len(settings.locations)} villes, base {settings.duckdb_path}")


if __name__ == "__main__":
    main()
