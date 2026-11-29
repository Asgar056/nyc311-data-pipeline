-- Partitioning təcrübəsi: fakt cədvəlinin aylıq partitionlu surəti.
-- Orijinal cədvələ toxunmur; müqayisə üçün ayrı cədvəl yaradılır.

DROP TABLE IF EXISTS gold.fact_requests_part;

CREATE TABLE gold.fact_requests_part (
    unique_key          TEXT NOT NULL,
    created_date_key    INTEGER NOT NULL,
    closed_date_key     INTEGER,
    agency_key          INTEGER NOT NULL,
    complaint_type_key  INTEGER NOT NULL,
    location_key        INTEGER NOT NULL,
    status              TEXT,
    resolution_hours    DOUBLE PRECISION,
    latitude            DOUBLE PRECISION,
    longitude           DOUBLE PRECISION,
    PRIMARY KEY (unique_key, created_date_key)      -- partition açarı PK-ya daxil olmalıdır
) PARTITION BY RANGE (created_date_key);

CREATE TABLE gold.fact_requests_p2023_01 PARTITION OF gold.fact_requests_part FOR VALUES FROM (20230101) TO (20230201);
CREATE TABLE gold.fact_requests_p2023_02 PARTITION OF gold.fact_requests_part FOR VALUES FROM (20230201) TO (20230301);
CREATE TABLE gold.fact_requests_p2023_03 PARTITION OF gold.fact_requests_part FOR VALUES FROM (20230301) TO (20230401);
CREATE TABLE gold.fact_requests_p2023_04 PARTITION OF gold.fact_requests_part FOR VALUES FROM (20230401) TO (20230501);
CREATE TABLE gold.fact_requests_p2023_05 PARTITION OF gold.fact_requests_part FOR VALUES FROM (20230501) TO (20230601);
CREATE TABLE gold.fact_requests_pdefault PARTITION OF gold.fact_requests_part DEFAULT;

INSERT INTO gold.fact_requests_part SELECT * FROM gold.fact_requests;
ANALYZE gold.fact_requests_part;

-- Müqayisə (bir ay üzrə sorğu). Plan yalnız bir partitionu oxumalıdır (partition pruning).
-- Eyni sorğunu partitionsuz cədvəldə də işlət və Execution Time-ı müqayisə et.
EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*) FROM gold.fact_requests_part WHERE created_date_key BETWEEN 20230201 AND 20230228;

EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*) FROM gold.fact_requests WHERE created_date_key BETWEEN 20230201 AND 20230228;
