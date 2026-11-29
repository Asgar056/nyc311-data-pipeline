# NYC 311 Data Pipeline

A dockerized data pipeline that pulls NYC 311 Service Requests from a public API, validates and cleans
them, stores them in PostgreSQL using a bronze / silver / gold structure, and serves analytical SQL
queries on top of the gold star schema.

Course: Data Engineering, Fall 2026 (team project).

## Team

| Member | GitHub | Role |
|---|---|---|
| Asgar Mammadov | [Asgar056](https://github.com/Asgar056) | Author: ingestion, validation and silver, database schema, gold and SCD2, performance, Docker, CI/CD, orchestration, failure testing |
| Elman | [Elman25](https://github.com/Elman25) | Joined after the initial implementation; added stale-run cleanup for killed pipeline processes (`mark_stale_runs`) and its test — see PR #9 |

The assignment asks for a team of three. The initial implementation was completed individually, so all three roles
were covered by one person, with a later contribution from a second team member (see Team table above).

## Architecture

```
NYC Open Data API (Socrata, dataset erm2-nwe9)
        |  pagination, retry/backoff, rate-limit handling, checkpoints
        v
   bronze.raw_311        raw JSON payload, one row per unique_key
        |  validation rules, quality gate
        v
   silver.requests       cleaned and typed rows
   silver.quarantine     rejected rows with a reason
        |  set-based SQL, single transaction
        v
   gold.fact_requests + dim_date, dim_location, dim_complaint_type, dim_agency (SCD2)
        |
        v
   queries/analytics.sql (CTEs and window functions)

ops.run_history          one row per run (mode, status, row counts, error)
ops.ingestion_checkpoint resume position per ingestion window
```

## How to run

Prerequisites: Docker Desktop, Python 3.12 (only needed for local pre-commit), Git.

```
git clone https://github.com/Asgar056/nyc311-data-pipeline.git
cd nyc311-data-pipeline
cp .env.example .env            # PowerShell: Copy-Item .env.example .env
# edit .env and set a real POSTGRES_PASSWORD (never commit .env)

docker compose up -d db
docker compose run --rm pipeline python -m src.migrate
```

Historical backfill for a chosen date range (end date is exclusive):

```
docker compose run --rm pipeline python -m src.ingest --start 2023-01-01 --end 2023-04-01
docker compose run --rm pipeline python -m src.silver
docker compose run --rm pipeline python -m src.gold
```

Normal incremental run (last two days, then silver, then gold):

```
docker compose run --rm pipeline python -m src.pipeline
```

Scheduled run (daily at `SCHEDULE_HOUR:SCHEDULE_MINUTE`, default 03:00):

```
docker compose --profile scheduler up -d scheduler
```

Analytics queries (PowerShell):

```
Get-Content queries/analytics.sql | docker compose exec -T db psql -U <POSTGRES_USER> -d <POSTGRES_DB>
```

Tests:

```
docker compose run --rm pipeline python -m pytest -q tests
```

Integration tests truncate tables, so they only run when `RUN_INTEGRATION=1` is set. CI sets it against a
throwaway Postgres service. Do not set it against a database you care about.

## Data model

### Bronze
`bronze.raw_311(unique_key PK, payload JSONB, run_id, ingested_at)`. The API record is stored as received.

### Silver
`silver.requests` holds typed columns (`created_date`, `closed_date`, `agency`, `agency_name`,
`complaint_type`, `descriptor`, `borough`, `incident_zip`, `status`, `latitude`, `longitude`).
`silver.quarantine(unique_key PK, reason, payload, run_id)` holds rejected records.

### Gold (star schema)

| Table | Type | Notes |
|---|---|---|
| `gold.fact_requests` | fact | one row per request; keys to all dimensions; `resolution_hours` measure |
| `gold.dim_date` | dimension | `date_key` as YYYYMMDD, year, quarter, month, day, weekday, weekend flag |
| `gold.dim_complaint_type` | dimension | one row per complaint type |
| `gold.dim_location` | dimension | borough and ZIP code |
| `gold.dim_agency` | **SCD Type 2** | `agency_key` (surrogate), `agency_code` (business key), `agency_name`, `valid_from`, `valid_to`, `is_current` |

### SCD Type 2 (`dim_agency`)
For every agency the latest name in silver is compared with the current version. If the name changed,
the current row is closed (`valid_to` is set, `is_current = false`) and a new current row is opened with
`valid_from` equal to the date of the first record using the new name. The first version of an agency
starts at `1900-01-01`, so older facts still match. Facts are linked to the version that was valid at the
request's `created_date`, so history is preserved. A partial unique index guarantees one current row per agency.

The NYC data is not expected to change agency names often, so most agencies have a single version. The
versioning behavior is covered by the integration test `test_scd2_closes_old_version_on_rename`.

## Data quality rules

Implemented in `src/validate.py` (pure functions, unit-tested):

| Rule | Rejection reason |
|---|---|
| `unique_key` present | `missing unique_key` |
| `created_date` present and parseable | `missing created_date` / `invalid created_date: ...` |
| `closed_date`, if present, parseable | `invalid closed_date: ...` |
| `closed_date` not before `created_date` | `closed_date before created_date` |
| `agency` present | `missing agency` |
| `complaint_type` present | `missing complaint_type` |
| `borough` in the allowed list (including `UNSPECIFIED`) | `invalid borough: ...` |
| coordinates, if present, numeric and inside the NYC bounding box | `invalid latitude/longitude` / `coordinates outside NYC` |

Rejected records are written to `silver.quarantine` with the reason and are never silently dropped.

**Quality gate:** if the share of rejected records in a run exceeds `MAX_FAIL_RATIO` (default 5%), the run
fails and the silver transaction is rolled back, so nothing is published downstream (and gold does not
run). Quarantine rows are written on a separate autocommit connection so they survive that rollback and
can be inspected. A failed run's quarantined records are re-evaluated on the next run, so the gate cannot
be bypassed by simply running again.

## Idempotency approach

- **Bronze:** `unique_key` primary key with `ON CONFLICT DO NOTHING`.
- **Silver:** only bronze rows that are not already in silver (or in the quarantine of a successful run)
  are processed; inserts use `ON CONFLICT DO NOTHING`.
- **Gold:** dimensions use `ON CONFLICT DO NOTHING` / `NOT EXISTS`; the SCD2 step only acts when the
  name differs from the current version; the fact load only inserts keys that are missing.
- Running a stage twice produces the same row counts (covered by `test_silver_and_gold_are_idempotent`).

## Ingestion, resumability and backfill

- Pagination with `$limit` / `$offset` (1000 rows per page) ordered by `unique_key`.
- Retry with exponential backoff on network errors and HTTP 5xx; HTTP 429 honors `Retry-After`.
- **Resumable:** each ingestion window (`<start>_<end>`) has a row in `ops.ingestion_checkpoint`. The
  checkpoint is updated in the same transaction as the page insert, so a crash can neither lose nor duplicate
  rows. The next run continues from `next_offset`.
- **Backfill vs incremental:** `--start/--end` runs a backfill for a chosen range; with no arguments the
  incremental run loads the last two days.
- The database connection retries up to 30 times, so the pipeline survives starting before the database is ready.

## Run tracking and orchestration

Every run (ingest, silver, gold) writes a row to `ops.run_history` (mode, window, start/finish time, status,
row counts, error message). `src/pipeline.py` chains ingest, silver and gold. `src/scheduler.py` uses
APScheduler (a simpler scheduler instead of Airflow) to run the pipeline daily; it is the `scheduler`
service under a compose profile.

## Scale

| Layer | Rows |
|---|---|
| `bronze.raw_311` | 900,937 |
| `silver.requests` | 898,834 |
| `silver.quarantine` | 2,103 |
| `gold.fact_requests` | 898,834 |

Bronze equals silver plus quarantine (898,834 + 2,103 = 900,937), so no record was lost. The quarantined
records all have the reason `closed_date before created_date` (a known data-quality issue in the NYC 311
data), about 0.23% of the data. Date ranges loaded: 2023-01-01 to 2023-04-01, 2023-06-01 to 2023-06-20, and
a small 2024-01-01 to 2024-01-03 window.

The dataset is about 90% of the 1M-row target. A further backfill window (2023-04-01 to 2023-05-01) was
started but failed with repeated network errors and was not completed; its checkpoint remains at offset 0.

## Performance

Details and raw `EXPLAIN ANALYZE` output: [docs/performance-report.md](docs/performance-report.md) and
`perf/results/`. Summary on about 0.73M fact rows:

| Query | Before | After |
|---|---|---|
| One day of requests | 52.9 ms (Seq Scan) | 3.1 ms (Index Scan) |
| One ZIP code and complaint type | 31.9 ms (Seq Scan) | 1.2 ms (Bitmap Index Scan) |
| One day on silver, sargable rewrite + index | 21.6 ms (Seq Scan) | 0.9 ms (Index Only Scan) |

Rewriting a non-sargable `date_trunc(...)` filter into a range predicate took the same indexed query from
37.9 ms to 0.9 ms. A monthly partitioned copy of the fact table showed working partition pruning but was
slower than the indexed table at this size, so partitioning was kept as an experiment.

## Failure and recovery tests

| Scenario | How it was tested | Result |
|---|---|---|
| Killed container | `docker kill` during a backfill of `2023-06-01_2023-06-20`; the same command was re-run | Checkpoint stopped at offset 8000. The next run fetched the remaining 157,257 rows (8,000 + 157,257 = 165,257 = final checkpoint). `count(*) = count(DISTINCT unique_key)`: no duplicates |
| Database not ready at startup | `docker compose stop db`, started the pipeline with `--no-deps`, then `docker compose start db` | Three `DB not ready (n/30)` warnings, then the pipeline connected and completed |
| Batch of malformed data | Inserted 50 bronze rows with `created_date = 'not-a-date'`, ran silver | `Quality gate failed: 50/50 = 100.0% invalid (limit 5.0%)`, run status `failed`, silver row count unchanged (898,834), the 50 rows in quarantine with reason `invalid created_date: not-a-date` |

**Stale runs:** when a process is killed, its `ops.run_history` row stays in status `running` (the
`finally` block never runs). The checkpoint is correct, so the next run resumes properly. At the start
of each incremental pipeline run, `mark_stale_runs()` (`src/pipeline.py`) marks non-backfill rows that
have been `running` longer than `STALE_RUN_HOURS` (default 6) as `failed`. Backfill rows are never
touched, so legitimate long-running backfills are not affected.

## Engineering practices

**Git**
- Feature branches (`feat/*`, `ci/*`, `perf/*`, `docs/*`) merged through pull requests into a protected `main`.
- Each PR has a review comment on the code (self-review, see Team).
- Conventional commits (`feat:`, `build:`, `ci:`, `test:`, `perf:`, `docs:`) with atomic commits, no force-push.
- Example from the history: the first attempt to commit the `perf/results` files was rejected by the
  pre-commit hooks (trailing whitespace and end-of-file fixes), the files were fixed by the hooks and re-committed.

**Quality automation**
- Pre-commit hooks: trailing whitespace, end-of-file, YAML check, large files, private key detection, ruff, ruff-format.
- pytest: 6 unit tests (validation rules) and 3 integration tests (quality gate, idempotency, SCD2).
- GitHub Actions (`.github/workflows/ci.yml`): lint, tests against a Postgres service container, and a Docker build.
  Branch protection on `main` requires the `test` and `docker-build` checks and a pull request.

**Docker**
- Multi-stage `Dockerfile`, non-root user (`appuser`), healthchecks (`pg_isready` for the database), named
  volume `pgdata`.
- Secrets live in `.env`, which is git-ignored; only `.env.example` is committed.

## Repository layout

```
src/            ingest.py, validate.py, silver.py, gold.py, migrate.py, pipeline.py, scheduler.py
migrations/     001 bronze and ops tables, 002 silver, 003 gold
queries/        analytics.sql
perf/           queries.sql, optimize.sql, partition.sql, results/
tests/          unit and integration tests
docs/           performance-report.md
```

## Limitations

- Dataset is about 0.9M rows (target: ~1M).
- Single-person project: self-review instead of peer review.
- Scheduling uses APScheduler, not Airflow.
- Killed backfill runs still stay in status `running` (only incremental, silver and gold runs are cleaned up automatically).
- The application container healthcheck only checks that the Python environment loads.
