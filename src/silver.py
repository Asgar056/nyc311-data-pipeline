"""Bronze -> silver.

- Hər sətir validate() ilə yoxlanır; pis olanlar səbəb ilə silver.quarantine-ə düşür.
- Quality gate: pis sətirlərin payı MAX_FAIL_RATIO-nu keçərsə run FAIL olur
  və silver-ə HEÇ NƏ yazılmır (silver transaksiyası rollback olur).
- Idempotent: yalnız hələ silver-də olmayan bronze sətirləri işlənir; ON CONFLICT ilə yazılır.
"""

import logging
import os

from psycopg2.extras import Json, execute_values

from src.ingest import connect
from src.validate import validate

CHUNK = 5000
MAX_FAIL_RATIO = float(os.getenv("MAX_FAIL_RATIO", "0.05"))

SILVER_COLS = (
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "agency_name",
    "complaint_type",
    "descriptor",
    "borough",
    "incident_zip",
    "status",
    "latitude",
    "longitude",
)

log = logging.getLogger("silver")


class QualityGateError(RuntimeError):
    pass


def run() -> dict:
    main_conn = connect()  # silver yazılışı: gate keçməsə rollback
    side_conn = connect()  # run_history + karantin: həmişə commit olur
    side_conn.autocommit = True

    with side_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO ops.run_history (mode, window_start, window_end) "
            "VALUES ('silver', now(), now()) RETURNING run_id"
        )
        run_id = cur.fetchone()[0]

    total = good = bad = 0
    try:
        read_cur = main_conn.cursor(name="bronze_reader")  # server-side cursor
        read_cur.itersize = CHUNK
        read_cur.execute(
            "SELECT b.payload FROM bronze.raw_311 b "
            "WHERE NOT EXISTS (SELECT 1 FROM silver.requests s WHERE s.unique_key = b.unique_key) "
            # Yalnız uğurlu run-da karantinə düşənlər təkrar yoxlanmır; uğursuz run-ın
            # karantini növbəti run-da yenidən işlənir (gate-i yan keçmək olmasın deyə).
            "AND NOT EXISTS (SELECT 1 FROM silver.quarantine q "
            "JOIN ops.run_history r ON r.run_id = q.run_id AND r.status = 'success' "
            "WHERE q.unique_key = b.unique_key)"
        )
        write_cur = main_conn.cursor()

        while True:
            batch = read_cur.fetchmany(CHUNK)
            if not batch:
                break
            clean_rows, rejected = [], []
            for (payload,) in batch:
                row, reason = validate(payload)
                if row:
                    clean_rows.append(tuple(row[c] for c in SILVER_COLS) + (run_id,))
                else:
                    rejected.append(
                        (
                            payload.get("unique_key") or f"nokey-{run_id}-{total}",
                            reason,
                            Json(payload),
                            run_id,
                        )
                    )
                total += 1

            if clean_rows:
                execute_values(
                    write_cur,
                    f"INSERT INTO silver.requests ({', '.join(SILVER_COLS)}, run_id) VALUES %s "
                    "ON CONFLICT (unique_key) DO NOTHING",
                    clean_rows,
                )
            if rejected:
                with side_conn.cursor() as cur:
                    execute_values(
                        cur,
                        "INSERT INTO silver.quarantine (unique_key, reason, payload, run_id) VALUES %s "
                        "ON CONFLICT (unique_key) DO UPDATE SET reason = EXCLUDED.reason, "
                        "payload = EXCLUDED.payload, run_id = EXCLUDED.run_id, quarantined_at = now()",
                        rejected,
                    )
            good += len(clean_rows)
            bad += len(rejected)
            log.info("processed=%s good=%s quarantined=%s", total, good, bad)

        ratio = (bad / total) if total else 0.0
        if ratio > MAX_FAIL_RATIO:
            raise QualityGateError(
                f"Quality gate failed: {bad}/{total} = {ratio:.1%} invalid (limit {MAX_FAIL_RATIO:.1%})"
            )

        main_conn.commit()  # gate keçdi -> silver dərc olunur
        status, error = "success", None
    except Exception as exc:
        main_conn.rollback()  # nothing published downstream
        status, error = "failed", str(exc)[:500]
        log.error(error)
    finally:
        with side_conn.cursor() as cur:
            cur.execute(
                "UPDATE ops.run_history SET status=%s, finished_at=now(), rows_fetched=%s, "
                "rows_quarantined=%s, error_message=%s WHERE run_id=%s",
                (status, good, bad, error, run_id),
            )
        main_conn.close()
        side_conn.close()

    if status == "failed":
        raise SystemExit(1)
    return {"run_id": run_id, "total": total, "good": good, "quarantined": bad}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run())
