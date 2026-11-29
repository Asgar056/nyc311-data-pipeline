-- Optimizasiya: indekslər. (migrations/ qovluğunda DEYİL, qəsdən əl ilə tətbiq olunur ki, before/after ölçülə bilsin)

CREATE INDEX IF NOT EXISTS ix_fact_created_date ON gold.fact_requests (created_date_key);
CREATE INDEX IF NOT EXISTS ix_fact_location_complaint ON gold.fact_requests (location_key, complaint_type_key);
CREATE INDEX IF NOT EXISTS ix_silver_created ON silver.requests (created_date);

ANALYZE gold.fact_requests;
ANALYZE silver.requests;
