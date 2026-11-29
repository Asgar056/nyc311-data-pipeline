"""NYC 311 -> bronze ingestion.

- Pagination ($limit/$offset), rate-limit (429) və 5xx üçün retry/backoff
- Resumable: hər səhifə ilə checkpoint eyni transaksiyada yazılır
- Idempotent: ON CONFLICT DO NOTHING
- Incremental (default: son 2 gün) və backfill (--start/--end)
"""

import argparse
import logging
import os
import time
from datetime import date, timedelta

import psycopg2
import requests
from psycopg2.extras import Json, execute_values

API_URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.json"
PAGE_SIZE = 1000
MAX_RETRIES = 6

log = logging.getLogger("ingest")


def connect(retries: int = 30, delay: float = 2.0):
    """DB hazır olmayanda gözləyir (failure scenario: DB not ready at startup)."""
    for attempt in range(1, retries + 1):
        try:
            return psycopg2.connect(
                host=os.getenv("POSTGRES_HOST", "localhost"),
                port=os.getenv("POSTGRES_PORT", "5432"),
                dbname=os.environ["POSTGRES_DB"],
                user=os.environ["POSTGRES_USER"],
                password=os.environ["POSTGRES_PASSWORD"],
                client_encoding="UTF8",
            )
        except psycopg2.OperationalError as exc:
            log.warning("DB not ready (%s/%s): %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Database never became ready")


def fetch_page(start: str, end: str, offset: int) -> list[dict]:
    params = {
        "$where": f"created_date >= '{start}T00:00:00' AND created_date < '{end}T00:00:00'",
        "$order": "unique_key",
        "$limit": PAGE_SIZE,
        "$offset": offset,
    }
    headers = {}
    if os.getenv("SOCRATA_APP_TOKEN"):
        headers["X-App-Token"] = os.environ["SOCRATA_APP_TOKEN"]

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(API_URL, params=params, headers=headers, timeout=30)
            if resp.status_code == 429 or resp.status_code >= 500:
                wait = float(resp.headers.get("Retry-After", 2**attempt))
                log.warning("HTTP %s, retry in %.0fs", resp.status_code, wait)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except (requests.ConnectionError, requests.Timeout) as exc:
            log.warning("Network error: %s (attempt %s)", exc, attempt)
            time.sleep(2**attempt)
    raise RuntimeError(f"API failed after {MAX_RETRIES} retries")


def run(start: str, end: str, mode: str) -> None:
    conn = connect()
    window_key = f"{start}_{end}"

    with conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ops.run_history (mode, window_start, window_end) "
            "VALUES (%s, %s, %s) RETURNING run_id",
            (mode, start, end),
        )
        run_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO ops.ingestion_checkpoint (window_key) VALUES (%s) ON CONFLICT DO NOTHING",
            (window_key,),
        )
        cur.execute(
            "SELECT next_offset FROM ops.ingestion_checkpoint WHERE window_key = %s",
            (window_key,),
        )
        offset = cur.fetchone()[0]
    log.info("Run %s started, window %s, resuming at offset %s", run_id, window_key, offset)

    fetched = 0
    try:
        while True:
            rows = fetch_page(start, end, offset)
            with conn, conn.cursor() as cur:
                if rows:
                    execute_values(
                        cur,
                        "INSERT INTO bronze.raw_311 (unique_key, payload, run_id) VALUES %s "
                        "ON CONFLICT (unique_key) DO NOTHING",
                        [(r["unique_key"], Json(r), run_id) for r in rows if "unique_key" in r],
                    )
                offset += len(rows)
                fetched += len(rows)
                done = len(rows) < PAGE_SIZE
                # Checkpoint və data eyni transaksiyada -> crash olsa nə itir, nə təkrarlanır
                cur.execute(
                    "UPDATE ops.ingestion_checkpoint "
                    "SET next_offset = %s, done = %s, updated_at = now() WHERE window_key = %s",
                    (offset, done, window_key),
                )
            log.info("offset=%s fetched_total=%s", offset, fetched)
            if done:
                break

        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE ops.run_history SET status='success', finished_at=now(), rows_fetched=%s "
                "WHERE run_id=%s",
                (fetched, run_id),
            )
    except Exception as exc:
        conn.rollback()
        with conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE ops.run_history SET status='failed', finished_at=now(), "
                "rows_fetched=%s, error_message=%s WHERE run_id=%s",
                (fetched, str(exc)[:500], run_id),
            )
        raise
    finally:
        conn.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", help="YYYY-MM-DD (backfill)")
    parser.add_argument("--end", help="YYYY-MM-DD, exclusive (backfill)")
    args = parser.parse_args()

    if args.start and args.end:
        run(args.start, args.end, "backfill")
    else:
        today = date.today()
        run((today - timedelta(days=2)).isoformat(), today.isoformat(), "incremental")


if __name__ == "__main__":
    main()
