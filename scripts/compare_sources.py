#!/usr/bin/env python3
"""
Compare two source folders for build_release.py, table by table, e.g. the
original single mgc.*.parquet files and the public Dataverse download.

compare_releases.py says *that* two releases differ; this says why, from the
inputs. For each source table (found with build_release.find_sources, so
either layout works) it reports:

- rows and distinct keys on each side, per file, and duplicated keys (with examples
  and the files holding the copies);
- keys found on only one side: count, the samples they come from (contigs,
  genes) and examples;
- for keys on both sides, how many differ in each column, with examples.

Keys: samples Sample_id, contigs Contig_id, genes Gene, cluster_reps Gene_id,
taxa index; abundances (Gene_id, Sample) only with --abundances (wide
Dataverse files are unpivoted; slow on the full data).

Usage:
  python scripts/compare_sources.py ORIGINAL_DIR DATAVERSE_DIR --threads 32 \\
      --memory-limit 200GB --temp-dir /scratch/duckdb_tmp > sources.comp.out
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "release_build"))
from build_release import find_sources, q, source_exprs, sql_list  # noqa: E402

KEYS = {
    "samples": ["Sample_id"],
    "taxa": ["index"],
    "cluster_reps": ["Gene_id"],
    "contigs": ["Contig_id"],
    "genes": ["Gene"],
    "abundances": ["Gene_id", "Sample"],
}
# Sample of a key, to show where missing or extra keys come from.
SAMPLE_OF = {
    "contigs": r"regexp_extract(Contig_id, '^(.*)_c[0-9]+$', 1)",
    "genes": r"regexp_extract(Gene, '^(.*)_c[0-9]+_[0-9]+$', 1)",
    "abundances": "Sample",
}


def show(con, sql: str, limit: int) -> None:
    for row in con.execute(f"{sql} LIMIT {limit}").fetchall():
        print(f"      {row}")


def compare_table(con, name: str, src_a: str, src_b: str, files_a, files_b, examples: int) -> None:
    keys = KEYS[name]
    key_sql = ", ".join(q(k) for k in keys)
    t0 = time.time()
    print(f"\n=== {name} (key {', '.join(keys)})")

    # Per-file rows and distinct keys (not for the unpivoted abundance).
    if name != "abundances":
        for label, files in (("A", files_a), ("B", files_b)):
            for path in files:
                n, d = con.execute(f"SELECT count(*), count(DISTINCT ({key_sql})) "
                                   f"FROM read_parquet({sql_list([path])})").fetchone()
                print(f"  {label} {path.name}: {n:,} rows, {d:,} distinct keys"
                      + (f", {n - d:,} duplicate rows" if n != d else ""))

    for label, src in (("a", src_a), ("b", src_b)):
        # Abundance as the release stores it (float32): the original files hold doubles.
        select = "Gene_id, Sample, abundance::FLOAT AS abundance" if name == "abundances" else "*"
        con.execute(f"CREATE OR REPLACE TEMP TABLE {label} AS SELECT {select} FROM {src}")
    cols_a = [r[0] for r in con.execute("DESCRIBE a").fetchall()]
    cols_b = [r[0] for r in con.execute("DESCRIBE b").fetchall()]
    if cols_a != cols_b:
        print(f"  columns differ: only A {sorted(set(cols_a) - set(cols_b))}, "
              f"only B {sorted(set(cols_b) - set(cols_a))}, "
              f"same set, different order: {set(cols_a) == set(cols_b)}")

    for label in ("a", "b"):
        n, d = con.execute(f"SELECT count(*), count(DISTINCT ({key_sql})) FROM {label}").fetchone()
        print(f"  {label.upper()}: {n:,} rows, {d:,} distinct keys, {n - d:,} duplicate rows")
        if n != d:
            print("    most duplicated keys (copies, distinct row values):")
            show(con, f"SELECT {key_sql}, count(*) AS copies, count(DISTINCT {label}) AS distinct_rows "
                      f"FROM {label} GROUP BY {key_sql} HAVING count(*) > 1 "
                      f"ORDER BY copies DESC, {key_sql}", examples)
            dist = con.execute(f"SELECT copies, count(*) FROM (SELECT count(*) AS copies FROM {label} "
                               f"GROUP BY {key_sql} HAVING count(*) > 1) GROUP BY 1 ORDER BY 1").fetchall()
            print(f"    keys by number of copies: {dist[:15]}")
            files = files_a if label == "a" else files_b
            if name != "abundances" and len(files) > 1:
                print("    duplicated keys by the files holding their copies:")
                show(con, f"SELECT files, count(*) AS keys FROM (SELECT {key_sql}, "
                          f"list(DISTINCT parse_filename(filename) ORDER BY parse_filename(filename)) AS files "
                          f"FROM read_parquet({sql_list(files)}, filename = true) "
                          f"GROUP BY {key_sql} HAVING count(*) > 1) GROUP BY files ORDER BY keys DESC",
                     examples * 2)

    join = " AND ".join(f"x.{q(k)} = y.{q(k)}" for k in keys)
    for x, y in (("a", "b"), ("b", "a")):
        missing = f"SELECT DISTINCT {key_sql} FROM {x} ANTI JOIN {y} USING ({key_sql})"
        n = con.execute(f"SELECT count(*) FROM ({missing})").fetchone()[0]
        print(f"  keys only in {x.upper()}: {n:,}")
        if n:
            if name in SAMPLE_OF:
                print("    by sample (top):")
                show(con, f"SELECT {SAMPLE_OF[name]} AS sample, count(*) AS n FROM ({missing}) "
                          f"GROUP BY 1 ORDER BY n DESC, 1", examples * 2)
                n_samples = con.execute(f"SELECT count(DISTINCT {SAMPLE_OF[name]}) "
                                        f"FROM ({missing})").fetchone()[0]
                print(f"    from {n_samples:,} samples")
            print("    examples:")
            show(con, f"SELECT * FROM {x} SEMI JOIN ({missing} ORDER BY ALL LIMIT {examples}) m "
                      f"USING ({key_sql}) ORDER BY ALL", examples)

    # Shared keys: one row per key on each side (an arbitrary but fixed one if duplicated).
    common = [c for c in cols_a if c in cols_b and c not in keys]
    if common:
        for label in ("a", "b"):
            con.execute(f"CREATE OR REPLACE TEMP TABLE {label}1 AS SELECT * FROM {label} "
                        f"QUALIFY row_number() OVER (PARTITION BY {key_sql} ORDER BY hash({label})) = 1")
        diffs = ", ".join(f"count(*) FILTER (WHERE x.{q(c)} IS DISTINCT FROM y.{q(c)}) AS {q(c)}"
                          for c in common)
        con.execute(f"SELECT count(*) AS shared, {diffs} FROM a1 x JOIN b1 y ON {join}")
        names = [d[0] for d in con.description]
        counts = dict(zip(names, con.fetchone()))
        print(f"  shared keys: {counts.pop('shared'):,}; differing values by column:")
        for col, n in counts.items():
            if n:
                print(f"    {col}: {n:,}")
                show(con, f"SELECT {', '.join('x.' + q(k) for k in keys)}, x.{q(col)} AS a, y.{q(col)} AS b "
                          f"FROM a1 x JOIN b1 y ON {join} WHERE x.{q(col)} IS DISTINCT FROM y.{q(col)} "
                          f"ORDER BY ALL", examples)
        if not any(counts.values()):
            print("    none")
        con.execute("DROP TABLE a1; DROP TABLE b1")
    con.execute("DROP TABLE a; DROP TABLE b")
    print(f"  ({time.time() - t0:.0f} s)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", type=Path, help="source folder A (e.g. the original files)")
    ap.add_argument("b", type=Path, help="source folder B (e.g. the Dataverse download)")
    ap.add_argument("--tables", nargs="+", default=["samples", "taxa", "cluster_reps", "contigs", "genes"],
                    choices=list(KEYS))
    ap.add_argument("--abundances", action="store_true", help="also compare abundances (slow)")
    ap.add_argument("--examples", type=int, default=5)
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--memory-limit", default="16GB")
    ap.add_argument("--temp-dir", default=None)
    args = ap.parse_args()

    config = {"memory_limit": args.memory_limit, "preserve_insertion_order": False}
    if args.threads:
        config["threads"] = args.threads
    if args.temp_dir:
        config["temp_directory"] = args.temp_dir
    con = duckdb.connect(config=config)

    with_abundances = args.abundances or "abundances" in args.tables
    files_a, files_b = find_sources(args.a, with_abundances), find_sources(args.b, with_abundances)
    src_a, _ = source_exprs(con, files_a)
    src_b, _ = source_exprs(con, files_b)
    tables = list(dict.fromkeys(args.tables + (["abundances"] if args.abundances else [])))
    print(f"A = {args.a}\nB = {args.b}")
    for name in tables:
        compare_table(con, name, src_a[name], src_b[name], files_a[name], files_b[name], args.examples)


if __name__ == "__main__":
    main()
