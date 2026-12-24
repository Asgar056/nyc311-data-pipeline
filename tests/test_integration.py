"""Integration testləri real Postgres tələb edir. Yalnız RUN_INTEGRATION=1 olanda işləyir
(DB-ni təmizlədiyi üçün real data bazasında təsadüfən işləməsin deyə)."""

import os

import pytest
from psycopg2.extras import Json

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION") != "1", reason="set RUN_INTEGRATION=1 (wipes tables!)"
)


@pytest.fixture()
def db():
    from src.ingest import connect
    from src.migrate import main as migrate

    migrate()
    conn = connect()
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(
            "TRUNCATE gold.fact_requests, gold.dim_agency, gold.dim_date, gold.dim_location, "
            "gold.dim_complaint_type, silver.requests, silver.quarantine, bronze.raw_311, "
            "ops.run_history RESTART IDENTITY CASCADE"
        )
    yield conn
    conn.close()


def _good(i, created="2024-01-01T10:00:00.000", name="Police"):
    return {
        "unique_key": str(i),
        "created_date": created,
        "agency": "NYPD",
        "agency_name": name,
        "complaint_type": "Noise",
        "borough": "QUEENS",
    }


def _bronze(conn, payloads):
    with conn.cursor() as cur:
        for p in payloads:
            cur.execute(
                "INSERT INTO bronze.raw_311 (unique_key, payload) VALUES (%s, %s)",
                (p["unique_key"], Json(p)),
            )


def _count(conn, table):
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {table}")
        return cur.fetchone()[0]


def test_quality_gate_blocks_publish(db):
    from src import silver

    good = [_good(i) for i in range(90)]
    bad = [{**_good(1000 + i), "borough": "Atlantis"} for i in range(10)]  # 10% > 5%
    _bronze(db, good + bad)
    with pytest.raises(SystemExit):
        silver.run()
    assert _count(db, "silver.requests") == 0  # nothing published
    assert _count(db, "silver.quarantine") == 10  # reasons kept


def test_silver_and_gold_are_idempotent(db):
    from src import gold, silver

    _bronze(db, [_good(i) for i in range(50)])
    silver.run()
    gold.run()
    first = (_count(db, "silver.requests"), _count(db, "gold.fact_requests"))
    silver.run()
    gold.run()
    assert first == (_count(db, "silver.requests"), _count(db, "gold.fact_requests"))
    assert first == (50, 50)


def test_scd2_closes_old_version_on_rename(db):
    from src import gold, silver

    _bronze(db, [_good(i, "2024-01-05T10:00:00.000", "Old Name") for i in range(10)])
    silver.run()
    gold.run()
    _bronze(db, [_good(100 + i, "2024-03-05T10:00:00.000", "New Name") for i in range(5)])
    silver.run()
    gold.run()
    with db.cursor() as cur:
        cur.execute(
            "SELECT agency_name, is_current, valid_to FROM gold.dim_agency ORDER BY agency_key"
        )
        rows = cur.fetchall()
    assert [r[0] for r in rows] == ["Old Name", "New Name"]
    assert [r[1] for r in rows] == [False, True]
    assert rows[0][2] is not None and rows[1][2] is None


def test_stale_runs_are_marked_failed(db):
    from src.pipeline import mark_stale_runs

    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO ops.run_history (mode, window_start, window_end, started_at) VALUES "
            "('incremental', now(), now(), now() - interval '10 hours'), "
            "('backfill',    now(), now(), now() - interval '10 hours'), "
            "('incremental', now(), now(), now() - interval '1 hour')"
        )
    assert mark_stale_runs(hours=6) == 1
    with db.cursor() as cur:
        cur.execute("SELECT mode, status FROM ops.run_history ORDER BY run_id")
        assert cur.fetchall() == [
            ("incremental", "failed"),
            ("backfill", "running"),
            ("incremental", "running"),
        ]
