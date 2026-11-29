-- Performans ölçmə sorğuları. İKİ DƏFƏ işlət: optimize.sql-dən ƏVVƏL və SONRA.
-- Hər sorğunun "Execution Time" dəyərini və plan növünü (Seq Scan / Index Scan) perf report-a yaz.
-- Vacib: indeks yalnız SEÇİCİ sorğuda (cədvəlin kiçik hissəsini qaytaranda) kömək edir.

-- P1. Bir günün şikayətləri (fakt cədvəlində created_date_key üzrə filtr)
EXPLAIN (ANALYZE, BUFFERS)
SELECT c.complaint_type, COUNT(*)
FROM gold.fact_requests f
JOIN gold.dim_complaint_type c ON c.complaint_type_key = f.complaint_type_key
WHERE f.created_date_key = 20230215
GROUP BY c.complaint_type
ORDER BY 2 DESC;

-- P2. Konkret ZIP kod + şikayət növü üzrə orta həll müddəti
EXPLAIN (ANALYZE, BUFFERS)
SELECT AVG(f.resolution_hours)
FROM gold.fact_requests f
JOIN gold.dim_location l       ON l.location_key = f.location_key
JOIN gold.dim_complaint_type c ON c.complaint_type_key = f.complaint_type_key
WHERE l.incident_zip = '10001' AND c.complaint_type = 'Noise - Residential';

-- P3a. Qeyri-sargable sorğu (sütun üzərində funksiya indeksi əngəlləyir) — BƏD VERSİYA
EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*)
FROM silver.requests
WHERE date_trunc('day', created_date) = DATE '2023-02-15';

-- P3b. Eyni nəticə, sargable yenidən yazılmış versiya (query rewrite) — YAXŞI VERSİYA
EXPLAIN (ANALYZE, BUFFERS)
SELECT COUNT(*)
FROM silver.requests
WHERE created_date >= DATE '2023-02-15' AND created_date < DATE '2023-02-16';
