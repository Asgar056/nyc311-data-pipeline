-- SILVER: təmizlənmiş və yoxlanmış data
CREATE TABLE IF NOT EXISTS silver.requests (
    unique_key      TEXT PRIMARY KEY,
    created_date    TIMESTAMP NOT NULL,
    closed_date     TIMESTAMP,
    agency          TEXT NOT NULL,
    agency_name     TEXT,
    complaint_type  TEXT NOT NULL,
    descriptor      TEXT,
    borough         TEXT NOT NULL,
    incident_zip    TEXT,
    status          TEXT,
    latitude        DOUBLE PRECISION,
    longitude       DOUBLE PRECISION,
    run_id          BIGINT,
    loaded_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Karantin: pis qeydlər səbəbi ilə saxlanır, heç vaxt səssizcə atılmır
CREATE TABLE IF NOT EXISTS silver.quarantine (
    unique_key      TEXT PRIMARY KEY,
    reason          TEXT NOT NULL,
    payload         JSONB NOT NULL,
    run_id          BIGINT,
    quarantined_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
