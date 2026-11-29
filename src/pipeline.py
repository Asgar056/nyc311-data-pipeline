"""Tam pipeline: ingest (incremental) -> silver -> gold. Hər mərhələ run_history-də qeyd olunur."""

import logging
from datetime import date, timedelta

from src import gold, ingest, silver

log = logging.getLogger("pipeline")


def run_incremental() -> None:
    today = date.today()
    ingest.run((today - timedelta(days=2)).isoformat(), today.isoformat(), "incremental")
    silver.run()  # gate keçməsə SystemExit -> gold işə düşmür, aşağı axına heç nə getmir
    gold.run()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_incremental()
