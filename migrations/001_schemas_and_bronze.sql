CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

-- Hər run-ın qeydi
CREATE TABLE IF NOT EXISTS ops.run_history (
    run_id          BIGSERIAL PRIMARY KEY,
    mode            TEXT NOT NULL,              -- incremental | backfill
    window_start    TIMESTAMP NOT NULL,
    window_end      TIMESTAMP NOT NULL,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at     TIMESTAMPTZ,
    status          TEXT NOT NULL DEFAULT 'running',  -- running | success | failed
    rows_fetched    INTEGER NOT NULL DEFAULT 0,
    rows_quarantined INTEGER NOT NULL DEFAULT 0,
    error_message   TEXT
);

-- Resumable ingestion: pəncərə üzrə növbəti offset
CREATE TABLE IF NOT EXISTS ops.ingestion_checkpoint (
    window_key   TEXT PRIMARY KEY,              -- məs: 2024-01-01_2024-02-01
    next_offset  INTEGER NOT NULL DEFAULT 0,
    done         BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- BRONZE: xam data, olduğu kimi
CREATE TABLE IF NOT EXISTS bronze.raw_311 (
    unique_key   TEXT PRIMARY KEY,
    payload      JSONB NOT NULL,
    run_id       BIGINT REFERENCES ops.run_history(run_id),
    ingested_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
