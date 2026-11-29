"""Silver -> gold (star schema + SCD2 agency dimension).

Hamısı set-based SQL ilə və BİR transaksiyada işləyir: ya hamısı yazılır, ya heç nə.
Idempotent: dimension-lar ON CONFLICT / NOT EXISTS ilə, fakt isə ON CONFLICT (unique_key) DO NOTHING.
"""

import logging

from src.ingest import connect

log = logging.getLogger("gold")

DIM_DATE = """
INSERT INTO gold.dim_date (date_key, full_date, year, quarter, month, day, day_of_week, is_weekend)
SELECT to_char(d, 'YYYYMMDD')::int, d,
       EXTRACT(year FROM d), EXTRACT(quarter FROM d), EXTRACT(month FROM d), EXTRACT(day FROM d),
       EXTRACT(isodow FROM d), EXTRACT(isodow FROM d) >= 6
FROM (
    SELECT created_date::date AS d FROM silver.requests
    UNION
    SELECT closed_date::date FROM silver.requests WHERE closed_date IS NOT NULL
) x
ON CONFLICT (date_key) DO NOTHING;
"""

DIM_COMPLAINT = """
INSERT INTO gold.dim_complaint_type (complaint_type)
SELECT DISTINCT complaint_type FROM silver.requests
ON CONFLICT (complaint_type) DO NOTHING;
"""

DIM_LOCATION = """
INSERT INTO gold.dim_location (borough, incident_zip)
SELECT DISTINCT borough, COALESCE(incident_zip, 'N/A') FROM silver.requests
ON CONFLICT (borough, incident_zip) DO NOTHING;
"""

# --- SCD2 ---
# 1) hər agentlik üçün silver-dəki ən son adı tap
SCD2_LATEST = """
CREATE TEMP TABLE _latest_agency ON COMMIT DROP AS
SELECT DISTINCT ON (agency) agency AS agency_code,
       COALESCE(agency_name, agency) AS agency_name
FROM silver.requests
ORDER BY agency, created_date DESC;
"""

# 2) yeni agentliklər: ilk versiya, valid_from = çox köhnə tarix (köhnə faktlar da üstünə düşsün)
SCD2_NEW = """
INSERT INTO gold.dim_agency (agency_code, agency_name, valid_from, is_current)
SELECT l.agency_code, l.agency_name, TIMESTAMP '1900-01-01', TRUE
FROM _latest_agency l
WHERE NOT EXISTS (SELECT 1 FROM gold.dim_agency d WHERE d.agency_code = l.agency_code);
"""

# 3) adı dəyişənlər: dəyişikliyin başladığı tarix = yeni adla olan ilk qeydin tarixi
SCD2_CHANGED = """
CREATE TEMP TABLE _changed_agency ON COMMIT DROP AS
SELECT l.agency_code, l.agency_name,
       (SELECT MIN(s.created_date) FROM silver.requests s
         WHERE s.agency = l.agency_code
           AND COALESCE(s.agency_name, s.agency) = l.agency_name
           AND s.created_date > d.valid_from) AS effective_from
FROM _latest_agency l
JOIN gold.dim_agency d ON d.agency_code = l.agency_code AND d.is_current
WHERE d.agency_name <> l.agency_name;
"""

SCD2_CLOSE = """
UPDATE gold.dim_agency d
SET valid_to = c.effective_from, is_current = FALSE
FROM _changed_agency c
WHERE d.agency_code = c.agency_code AND d.is_current AND c.effective_from IS NOT NULL;
"""

SCD2_OPEN = """
INSERT INTO gold.dim_agency (agency_code, agency_name, valid_from, is_current)
SELECT agency_code, agency_name, effective_from, TRUE
FROM _changed_agency WHERE effective_from IS NOT NULL;
"""

FACT = """
INSERT INTO gold.fact_requests
    (unique_key, created_date_key, closed_date_key, agency_key, complaint_type_key,
     location_key, status, resolution_hours, latitude, longitude)
SELECT s.unique_key,
       dc.date_key,
       dcl.date_key,
       da.agency_key,
       ct.complaint_type_key,
       loc.location_key,
       s.status,
       EXTRACT(EPOCH FROM (s.closed_date - s.created_date)) / 3600.0,
       s.latitude, s.longitude
FROM silver.requests s
JOIN gold.dim_date dc              ON dc.full_date = s.created_date::date
LEFT JOIN gold.dim_date dcl        ON dcl.full_date = s.closed_date::date
JOIN gold.dim_agency da            ON da.agency_code = s.agency
                                  AND s.created_date >= da.valid_from
                                  AND (da.valid_to IS NULL OR s.created_date < da.valid_to)
JOIN gold.dim_complaint_type ct    ON ct.complaint_type = s.complaint_type
JOIN gold.dim_location loc         ON loc.borough = s.borough
                                  AND loc.incident_zip = COALESCE(s.incident_zip, 'N/A')
WHERE NOT EXISTS (SELECT 1 FROM gold.fact_requests f WHERE f.unique_key = s.unique_key)
ON CONFLICT (unique_key) DO NOTHING;
"""


def run() -> dict:
    conn = connect()
    side = connect()
    side.autocommit = True
    with side.cursor() as cur:
        cur.execute(
            "INSERT INTO ops.run_history (mode, window_start, window_end) "
            "VALUES ('gold', now(), now()) RETURNING run_id"
        )
        run_id = cur.fetchone()[0]

    inserted, error = 0, None
    try:
        with conn, conn.cursor() as cur:  # tək transaksiya
            for sql in (
                DIM_DATE,
                DIM_COMPLAINT,
                DIM_LOCATION,
                SCD2_LATEST,
                SCD2_NEW,
                SCD2_CHANGED,
                SCD2_CLOSE,
                SCD2_OPEN,
            ):
                cur.execute(sql)
            cur.execute(FACT)
            inserted = cur.rowcount
        status = "success"
    except Exception as exc:
        status, error = "failed", str(exc)[:500]
        log.error(error)
    finally:
        with side.cursor() as cur:
            cur.execute(
                "UPDATE ops.run_history SET status=%s, finished_at=now(), rows_fetched=%s, "
                "error_message=%s WHERE run_id=%s",
                (status, inserted, error, run_id),
            )
        conn.close()
        side.close()

    if status == "failed":
        raise SystemExit(1)
    log.info("gold ok: %s new fact rows", inserted)
    return {"run_id": run_id, "fact_rows_inserted": inserted}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    print(run())
