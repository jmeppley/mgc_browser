#!/usr/bin/env python
"""Show why a sample-page query is slow: row-group pruning and the query plan.

    python scripts/diagnose_sample_query.py /path/to/release [sample]

Prints how many row groups of abundance_by_sample could hold the sample (from
the footer's min/max statistics), how many rows it has, then EXPLAIN ANALYZE
of the count query, run twice so the second run has a warm footer cache. Then
times a page read as a file_row_number range (what the sample page does) and
shows its plan: it should scan only one or two row groups.
"""
import sys
import time

import duckdb

release = sys.argv[1].rstrip("/")
path = f"{release}/abundance_by_sample.parquet"
con = duckdb.connect(config={"threads": 8, "memory_limit": "16GB",
                             "parquet_metadata_cache": True})
con.execute(f"CREATE VIEW abundance_by_sample AS SELECT * FROM read_parquet('{path}')")
con.execute(f"CREATE VIEW abundance_by_sample_rows AS "
            f"SELECT * FROM read_parquet('{path}', file_row_number=true)")
con.execute(f"CREATE VIEW samples AS SELECT * FROM read_parquet('{release}/samples.parquet')")
sample = sys.argv[2] if len(sys.argv) > 2 else con.execute(
    "SELECT sample FROM samples ORDER BY gene_count DESC LIMIT 1").fetchone()[0]
sample_id = con.execute("SELECT sample_id FROM samples WHERE sample = ?", [sample]).fetchone()[0]
print(f"sample {sample} (sample_id {sample_id})")

start = time.perf_counter()
groups = con.execute(f"""
    SELECT count(DISTINCT row_group_id) AS row_groups,
           count(DISTINCT row_group_id) FILTER (
               WHERE TRY_CAST(stats_min_value AS INTEGER) <= ?
                 AND TRY_CAST(stats_max_value AS INTEGER) >= ?) AS candidate_groups,
           count(DISTINCT row_group_id) FILTER (WHERE stats_min_value IS NULL) AS no_stats,
           max(row_group_num_rows) AS max_rows_per_group
    FROM parquet_metadata('{path}') WHERE path_in_schema = 'sample_id'
""", [sample_id, sample_id]).fetchone()
print(f"row groups {groups[0]:,}; could hold this sample {groups[1]:,}; "
      f"without stats {groups[2]:,}; rows per group <= {groups[3]:,} "
      f"(metadata read in {time.perf_counter() - start:.2f}s)")

for run in ("first", "again"):
    start = time.perf_counter()
    n = con.execute("SELECT count(*) FROM abundance_by_sample a WHERE a.sample_id = ?",
                    [sample_id]).fetchone()[0]
    print(f"count ({run}): {n:,} rows in {time.perf_counter() - start:.2f}s")

print("\nEXPLAIN ANALYZE (bound parameter, as the page runs it):")
for row in con.execute("EXPLAIN ANALYZE SELECT count(*) FROM abundance_by_sample a "
                       "WHERE a.sample_id = ?", [sample_id]).fetchall():
    print(row[-1])

first = con.execute("SELECT min(file_row_number) FROM abundance_by_sample_rows "
                    "WHERE sample_id = ?", [sample_id]).fetchone()[0]
page = ("SELECT rep_id, abundance FROM abundance_by_sample_rows "
        "WHERE file_row_number BETWEEN ? AND ? ORDER BY file_row_number")
for offset in (0, 10_000_000):
    lo = first + offset
    for run in ("first", "again"):
        start = time.perf_counter()
        con.execute(page, [lo, lo + 24]).fetchall()
        print(f"page at offset {offset:,} ({run}): {time.perf_counter() - start:.2f}s")
print("\nEXPLAIN ANALYZE (page of 25 by row-number range):")
for row in con.execute("EXPLAIN ANALYZE " + page, [first, first + 24]).fetchall():
    print(row[-1])
