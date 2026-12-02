#!/usr/bin/env python3
"""
Compare two release folders built by build_release.py, e.g. one built from the
original single mgc.*.parquet files and one built from the public Dataverse
download. They should hold the same data.

For every table it compares the row count, the columns and their types, and a
fingerprint of each column's values (an order-independent sum of value
hashes), so differences are found without sorting or joining billions of rows.
For tables that differ and are small enough (--detail-rows), it also prints a
few rows found in only one of the two releases.

It also compares the manifests: version, layout, source row counts, checks and
notes. Build times, dates, paths and DuckDB versions are ignored.

Exit status 0 if the releases match, 1 if not.

Usage:
  python release_build/compare_releases.py RELEASE_A RELEASE_B [--threads 8]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import duckdb


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def manifest(path: Path) -> dict:
    return json.loads((path / "manifest.json").read_text())


def compare_manifests(a: dict, b: dict) -> list[str]:
    """Differences in what the manifests say about the data (not about the build)."""
    problems = []
    for key in ("version", "layout", "family_sources"):
        if a.get(key) != b.get(key):
            problems.append(f"manifest {key}: {a.get(key)!r} vs {b.get(key)!r}")
    for section in ("checks", "notes"):
        sa, sb = a.get(section, {}), b.get(section, {})
        for key in sorted(set(sa) ^ set(sb)):  # added or removed by a newer build script
            print(f"note: {section} {key} is only in {'A' if key in sa else 'B'}")
        for key in sorted(set(sa) & set(sb)):
            if sa[key] != sb[key]:
                problems.append(f"{section} {key}: {sa[key]} vs {sb[key]}")
    for name in sorted(set(a.get("sources", {})) | set(b.get("sources", {}))):
        ra = a.get("sources", {}).get(name, {}).get("rows")
        rb = b.get("sources", {}).get(name, {}).get("rows")
        if ra != rb:
            problems.append(f"source {name} rows: {ra} vs {rb}")
    return problems


def columns(con, path: str) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{path}')").fetchall()]


def fingerprint(con, path: str, cols: list[str]) -> dict[str, int]:
    """Row count and, per column, the sum of its values' hashes (order-independent)."""
    sums = ", ".join(f"sum(hash({q(c)}))::HUGEINT AS {q(c)}" for c in cols)
    con.execute(f"SELECT count(*) AS __rows, {sums} FROM read_parquet('{path}')")
    names = [d[0] for d in con.description]
    return dict(zip(names, con.fetchone()))


def sample_differences(con, pa: str, pb: str, cols: list[str], n: int) -> tuple[list, list]:
    select = ", ".join(q(c) for c in cols)
    only = []
    for x, y in ((pa, pb), (pb, pa)):
        only.append(con.execute(
            f"SELECT * FROM (SELECT {select} FROM read_parquet('{x}') EXCEPT ALL "
            f"SELECT {select} FROM read_parquet('{y}')) LIMIT {n}").fetchall())
    return only[0], only[1]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", type=Path)
    ap.add_argument("b", type=Path)
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--memory-limit", default="8GB")
    ap.add_argument("--temp-dir", default=None)
    ap.add_argument("--detail-rows", type=int, default=5_000_000,
                    help="list example differing rows only for tables up to this many rows")
    ap.add_argument("--examples", type=int, default=5, help="example rows per side")
    args = ap.parse_args()

    config = {"memory_limit": args.memory_limit}
    if args.threads:
        config["threads"] = args.threads
    if args.temp_dir:
        config["temp_directory"] = args.temp_dir
    con = duckdb.connect(config=config)

    ma, mb = manifest(args.a), manifest(args.b)
    problems = compare_manifests(ma, mb)
    tables_a, tables_b = set(ma["tables"]), set(mb["tables"])
    for t in sorted(tables_a ^ tables_b):
        problems.append(f"table {t} only in {args.a if t in tables_a else args.b}")

    print(f"{'table':22s} {'rows A':>15s} {'rows B':>15s}  result")
    for table in sorted(tables_a & tables_b):
        pa, pb = str(args.a / f"{table}.parquet"), str(args.b / f"{table}.parquet")
        ca, cb = columns(con, pa), columns(con, pb)
        issues = []
        if ca != cb:
            issues.append(f"columns differ: {ca} vs {cb}")
        common = [c for c, _ in ca if c in {n for n, _ in cb}]
        fa, fb = fingerprint(con, pa, common), fingerprint(con, pb, common)
        if fa["__rows"] != fb["__rows"]:
            issues.append("row counts differ")
        differing = [c for c in common if fa[c] != fb[c]]
        if differing:
            issues.append(f"values differ in {', '.join(differing)}")
        print(f"{table:22s} {fa['__rows']:>15,} {fb['__rows']:>15,}  "
              + ("same" if not issues else "; ".join(issues)))
        if issues:
            problems.extend(f"{table}: {i}" for i in issues)
            if max(fa["__rows"], fb["__rows"]) <= args.detail_rows and common:
                only_a, only_b = sample_differences(con, pa, pb, common, args.examples)
                for label, rows in (("only in A", only_a), ("only in B", only_b)):
                    for row in rows:
                        print(f"    {label}: {row}")

    print()
    if problems:
        print(f"{len(problems)} difference(s):")
        for p in problems:
            print(f"  {p}")
        sys.exit(1)
    print("The releases match.")


if __name__ == "__main__":
    main()
