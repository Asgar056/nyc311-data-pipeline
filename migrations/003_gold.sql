-- GOLD: star schema

CREATE TABLE IF NOT EXISTS gold.dim_date (
    date_key     INTEGER PRIMARY KEY,           -- YYYYMMDD
    full_date    DATE NOT NULL UNIQUE,
    year         SMALLINT NOT NULL,
    quarter      SMALLINT NOT NULL,
    month        SMALLINT NOT NULL,
    day          SMALLINT NOT NULL,
    day_of_week  SMALLINT NOT NULL,             -- 1=Mon ... 7=Sun
    is_weekend   BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS gold.dim_complaint_type (
    complaint_type_key  SERIAL PRIMARY KEY,
    complaint_type      TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS gold.dim_location (
    location_key   SERIAL PRIMARY KEY,
    borough        TEXT NOT NULL,
    incident_zip   TEXT NOT NULL DEFAULT 'N/A',
    UNIQUE (borough, incident_zip)
);

-- SCD Type 2: agentlik adı dəyişəndə köhnə sətir bağlanır, yenisi açılır
CREATE TABLE IF NOT EXISTS gold.dim_agency (
    agency_key    SERIAL PRIMARY KEY,           -- surrogate key (hər versiya üçün ayrı)
    agency_code   TEXT NOT NULL,                -- business key
    agency_name   TEXT NOT NULL,
    valid_from    TIMESTAMP NOT NULL,
    valid_to      TIMESTAMP,                    -- NULL = hazırkı versiya
    is_current    BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_dim_agency_current
    ON gold.dim_agency (agency_code) WHERE is_current;
CREATE INDEX IF NOT EXISTS ix_dim_agency_lookup
    ON gold.dim_agency (agency_code, valid_from);

CREATE TABLE IF NOT EXISTS gold.fact_requests (
    unique_key          TEXT PRIMARY KEY,
    created_date_key    INTEGER NOT NULL REFERENCES gold.dim_date(date_key),
    closed_date_key     INTEGER REFERENCES gold.dim_date(date_key),
    agency_key          INTEGER NOT NULL REFERENCES gold.dim_agency(agency_key),
    complaint_type_key  INTEGER NOT NULL REFERENCES gold.dim_complaint_type(complaint_type_key),
    location_key        INTEGER NOT NULL REFERENCES gold.dim_location(location_key),
    status              TEXT,
    resolution_hours    DOUBLE PRECISION,
    latitude            DOUBLE PRECISION,
    longitude           DOUBLE PRECISION
);
