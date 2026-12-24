"""Tam pipeline: ingest (incremental) -> silver -> gold. Hər mərhələ run_history-də qeyd olunur."""

import logging
import os
from datetime import date, timedelta

from src import gold, ingest, silver

log = logging.getLogger("pipeline")

STALE_HOURS = float(os.getenv("STALE_RUN_HOURS", "6"))


def mark_stale_runs(hours: float = STALE_HOURS) -> int:
    """Mark non-backfill runs stuck in 'running' longer than `hours` as failed (process was killed)."""
    conn = ingest.connect()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE ops.run_history SET status='failed', finished_at=now(), "
                "error_message='abandoned: process killed before finishing' "
                "WHERE status='running' AND mode <> 'backfill' "
                "AND started_at < now() - (%s * interval '1 hour')",
                (hours,),
            )
            return cur.rowcount
    finally:
        conn.close()


def run_incremental() -> None:
    stale = mark_stale_runs()
    if stale:
        log.warning("marked %d stale run(s) as failed", stale)
    today = date.today()
    ingest.run((today - timedelta(days=2)).isoformat(), today.isoformat(), "incremental")
    silver.run()  # gate keçməsə SystemExit -> gold işə düşmür, aşağı axına heç nə getmir
    gold.run()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run_incremental()
