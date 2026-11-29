-- ANALYTICS: gold layer üzərində CTE + window function sorğuları

-- Q1. Rayon üzrə aylıq sorğu sayı və əvvəlki aya görə dəyişmə (LAG)
WITH monthly AS (
    SELECT l.borough,
           d.year, d.month,
           COUNT(*) AS requests
    FROM gold.fact_requests f
    JOIN gold.dim_date d     ON d.date_key = f.created_date_key
    JOIN gold.dim_location l ON l.location_key = f.location_key
    GROUP BY l.borough, d.year, d.month
)
SELECT borough, year, month, requests,
       LAG(requests) OVER w AS prev_month,
       ROUND(100.0 * (requests - LAG(requests) OVER w) / NULLIF(LAG(requests) OVER w, 0), 1) AS pct_change
FROM monthly
WINDOW w AS (PARTITION BY borough ORDER BY year, month)
ORDER BY borough, year, month;

-- Q2. Hər rayonda ən çox şikayət olunan 3 növ (ROW_NUMBER)
WITH counts AS (
    SELECT l.borough, c.complaint_type, COUNT(*) AS cnt
    FROM gold.fact_requests f
    JOIN gold.dim_location l       ON l.location_key = f.location_key
    JOIN gold.dim_complaint_type c ON c.complaint_type_key = f.complaint_type_key
    GROUP BY l.borough, c.complaint_type
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY borough ORDER BY cnt DESC) AS rn
    FROM counts
)
SELECT borough, complaint_type, cnt, rn
FROM ranked
WHERE rn <= 3
ORDER BY borough, rn;

-- Q3. Agentlik üzrə orta həll müddəti (saat) və reytinq (RANK)
WITH per_agency AS (
    SELECT a.agency_code,
           COUNT(*) AS closed_requests,
           AVG(f.resolution_hours) AS avg_hours
    FROM gold.fact_requests f
    JOIN gold.dim_agency a ON a.agency_key = f.agency_key
    WHERE f.resolution_hours IS NOT NULL
    GROUP BY a.agency_code
    HAVING COUNT(*) >= 100
)
SELECT agency_code, closed_requests,
       ROUND(avg_hours::numeric, 1) AS avg_hours,
       RANK() OVER (ORDER BY avg_hours ASC) AS speed_rank
FROM per_agency
ORDER BY speed_rank;

-- Q4. Gündəlik sorğu sayı və 7 günlük hərəkətli orta (window frame)
WITH daily AS (
    SELECT d.full_date, COUNT(*) AS requests
    FROM gold.fact_requests f
    JOIN gold.dim_date d ON d.date_key = f.created_date_key
    GROUP BY d.full_date
)
SELECT full_date, requests,
       ROUND(AVG(requests) OVER (ORDER BY full_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 1) AS moving_avg_7d
FROM daily
ORDER BY full_date;

-- Q5. Aylıq yığılan (running) cəm və ümumi sorğuda payı (SUM OVER)
WITH monthly AS (
    SELECT d.year, d.month, COUNT(*) AS requests
    FROM gold.fact_requests f
    JOIN gold.dim_date d ON d.date_key = f.created_date_key
    GROUP BY d.year, d.month
)
SELECT year, month, requests,
       SUM(requests) OVER (ORDER BY year, month) AS running_total,
       ROUND(100.0 * requests / SUM(requests) OVER (), 2) AS pct_of_total
FROM monthly
ORDER BY year, month;
