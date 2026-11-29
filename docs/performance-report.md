# Performance report

All numbers come from `EXPLAIN (ANALYZE, BUFFERS)` on PostgreSQL 16 running in Docker on a laptop.
Raw output is stored in `perf/results/` (`perf_before.txt`, `perf_after.txt`, `perf_partition.txt`).
The queries are in `perf/queries.sql`; the optimizations are in `perf/optimize.sql` and `perf/partition.sql`.

## Dataset at measurement time

| Table | Rows |
|---|---|
| `gold.fact_requests` | 733,633 (at the time of the first before/after measurement) |
| `silver.requests` | 733,633 |

The tables later grew to 898,834 rows (see README) after a second backfill window was loaded.

## Method

1. Run `perf/queries.sql` with only the primary keys present (before).
2. Apply `perf/optimize.sql` (three indexes, then `ANALYZE`).
3. Run `perf/queries.sql` again (after).
4. Compare `Execution Time` and the scan node types in the plans.

Indexes are applied from `perf/` and not from `migrations/` on purpose, so that the "before" state
can be reproduced.

## Results

| Query | Before | After | Speed-up | Plan change |
|---|---|---|---|---|
| P1: one day of requests (`created_date_key = 20230215`) | 52.9 ms | 3.1 ms | ~17x | Parallel Seq Scan on `fact_requests` -> Index Scan on `ix_fact_created_date` |
| P2: one ZIP code and complaint type (average resolution time) | 31.9 ms | 1.2 ms | ~26x | Seq Scan over all rows (~244K per worker) -> Bitmap Index Scan on `ix_fact_location_complaint` (317 rows) |
| P3b: one day on `silver.requests`, sargable range predicate | 21.6 ms | 0.9 ms | ~23x | Parallel Seq Scan -> Index Only Scan with an `Index Cond` on `created_date` |
| P3a: one day, `date_trunc('day', created_date) = ...` (non-sargable) | 274.1 ms | 37.9 ms | ~7x | Falls back to a Parallel Index Only Scan that still reads the whole index |

### Query rewrite

With the same index in place, rewriting the predicate from
`date_trunc('day', created_date) = DATE '2023-02-15'` (P3a) to
`created_date >= DATE '2023-02-15' AND created_date < DATE '2023-02-16'` (P3b)
reduces the time from 37.9 ms to 0.9 ms (~41x). A function applied to the indexed column prevents
PostgreSQL from using the index range, so it must scan the entire index.

The 274 ms "before" value for P3a was a single run and is probably inflated by a cold cache
(the scan node shows `actual time=142..269`). The fair comparison is therefore the one above, with the
index present in both cases.

### Partitioning experiment

`perf/partition.sql` builds a copy of the fact table partitioned by month (`created_date_key`).
A query for February 2023 was run on the partitioned copy and on the indexed, non-partitioned table.

| Table | Execution time | Plan |
|---|---|---|
| Partitioned copy | 18.6 ms | Only `fact_requests_p2023_02` is scanned (partition pruning works), Seq Scan, 2542 buffers |
| Non-partitioned + index | 10.0 ms | Parallel Index Only Scan on `ix_fact_created_date`, 196 buffers |

Partition pruning worked, but at this size (about 0.7M rows) the index is faster than a sequential scan
of one partition. Partitioning would pay off with much larger data or for retention (dropping old
months cheaply). It was therefore kept as an experiment and not applied to the production fact table.

## Conclusions

- Indexes help when the query is selective (a day or a ZIP code out of ~90 days and ~200 ZIP codes).
  Selective queries went from tens of milliseconds to 1-3 ms.
- An index does not help a query that returns a large part of the table. An earlier version of the
  benchmark queries (a whole month, one third of the table) did not benefit from the indexes, so the
  benchmark queries were redesigned to be selective.
- Writing predicates so that they can use an index (sargable form) matters as much as the index itself.

## Limitations

- Single-run measurements on a laptop; absolute values will vary. Relative improvements and the
  plan changes are the meaningful part.
- The "after" data was measured on the same table size as "before".
