#!/usr/bin/env python3
"""
Rewrite a raw source folder (single mgc.*.parquet files, e.g. test/test_data or
a subset from make_test_subset.py) in the layout of the public Dataverse
download (doi:10.7910/DVN/YTD1HS), so the Dataverse build path can be tested
without the 62 GB download:

  mgc.samples / taxa / cluster_reps.parquet          copied as they are
  contigs/mgc.contigs.<group>.parquet                split by sample group
  genes/mgc.genes.<group>.parquet                    split by sample group
  abundances/mgc.abundance_<depth>m_<filter>.parquet wide: Gene_id plus one
                                                     FLOAT column per sample,
                                                     NULL where absent

Groups follow the Dataverse files: 0.2 um samples (HSD00-20...) by cruise
range 267-282, 283-304, 305-342; all 0.02 um samples (HSD20-02...) together.
Samples whose names don't fit go to an "other" group.

A release built from the output should match one built from the input:

  python test/make_dataverse_layout.py --src test/test_data --out /tmp/dv
  python release_build/build_release.py --src test/test_data --version t --out /tmp/a
  python release_build/build_release.py --src /tmp/dv --version t --out /tmp/b
  python release_build/compare_releases.py /tmp/a /tmp/b
"""
from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

import duckdb

CRUISE_GROUPS = [(267, 282), (283, 304), (305, 342)]


def sample_parts(sample: str) -> tuple[str, int, int] | None:
    """(filter, cruise, depth) of a name like HSD00-20a-314-S2C009-0275, or
    HSD00-20a-S2C007-293-0175 (a few have the station first); None otherwise."""
    m = re.match(r"^HSD(\d\d-\d\d)[a-z]*-", sample)
    cruise = re.search(r"-(\d{3})-", sample)
    depth = re.search(r"-(\d{4})$", sample)
    if not (m and cruise and depth):
        return None
    return m.group(1), int(cruise.group(1)), int(depth.group(1))


def sample_group(sample: str) -> str:
    """Dataverse file group of a sample: e.g. HSD00-20_cruise_283-304."""
    parts = sample_parts(sample)
    if parts is None:
        return "other"
    size, cruise, _ = parts
    if size == "20-02":
        return "HSD20-02_all_cruises"
    for lo, hi in CRUISE_GROUPS:
        if lo <= cruise <= hi:
            return f"HSD{size}_cruise_{lo}-{hi}"
    return f"HSD{size}_other"


def abundance_file(sample: str) -> str:
    """Dataverse abundance file of a sample: e.g. mgc.abundance_0025m_00-20.parquet."""
    parts = sample_parts(sample)
    if parts is None:
        return "mgc.abundance_other.parquet"
    size, _, depth = parts
    return f"mgc.abundance_{depth:04d}m_{size}.parquet"


def copy_to(con, sql: str, path: Path, params=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY ({sql}) TO '{path}' (FORMAT parquet, COMPRESSION zstd)", params or [])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="folder with the single mgc.*.parquet files")
    ap.add_argument("--out", required=True, help="folder to write (must not exist)")
    ap.add_argument("--memory-limit", default="8GB")
    args = ap.parse_args()

    src, out = Path(args.src), Path(args.out)
    if out.exists():
        raise SystemExit(f"{out} already exists")
    out.mkdir(parents=True)
    con = duckdb.connect(config={"memory_limit": args.memory_limit})

    for name in ("samples", "taxa", "cluster_reps"):
        shutil.copy(src / f"mgc.{name}.parquet", out)

    samples = [r[0] for r in con.execute(
        f"SELECT Sample_id FROM '{src / 'mgc.samples.parquet'}' ORDER BY 1").fetchall()]
    con.execute("CREATE TEMP TABLE sample_files (sample VARCHAR, grp VARCHAR, abund VARCHAR)")
    con.executemany("INSERT INTO sample_files VALUES (?, ?, ?)",
                    [(s, sample_group(s), abundance_file(s)) for s in samples])

    # Contigs and genes, split by the group of the sample they come from.
    sample_of = {"contigs": r"regexp_extract(Contig_id, '^(.*)_c[0-9]+$', 1)",
                 "genes": r"regexp_extract(Gene, '^(.*)_c[0-9]+_[0-9]+$', 1)"}
    for table, expr in sample_of.items():
        con.execute(f"CREATE TEMP TABLE t AS SELECT x.*, coalesce(f.grp, 'other') AS _grp "
                    f"FROM '{src / f'mgc.{table}.parquet'}' x "
                    f"LEFT JOIN sample_files f ON f.sample = {expr}")
        for (grp,) in con.execute("SELECT DISTINCT _grp FROM t ORDER BY 1").fetchall():
            copy_to(con, "SELECT * EXCLUDE (_grp) FROM t WHERE _grp = ?",
                    out / table / f"mgc.{table}.{grp}.parquet", [grp])
        con.execute("DROP TABLE t")

    # Abundance, wide: one file per depth and filter size, one column per sample.
    con.execute(f"CREATE TEMP TABLE a AS SELECT x.Gene_id, x.Sample, x.abundance::FLOAT AS abundance, "
                f"coalesce(f.abund, 'mgc.abundance_other.parquet') AS _file "
                f"FROM '{src / 'mgc.abundances.parquet'}' x LEFT JOIN sample_files f ON f.sample = x.Sample")
    for (fname,) in con.execute("SELECT DISTINCT _file FROM a ORDER BY 1").fetchall():
        con.execute("CREATE TEMP TABLE one AS SELECT Gene_id, Sample, abundance FROM a WHERE _file = ?",
                    [fname])
        copy_to(con, "SELECT * FROM (PIVOT one ON Sample USING first(abundance) GROUP BY Gene_id) "
                     "ORDER BY Gene_id", out / "abundances" / fname)
        con.execute("DROP TABLE one")

    for path in sorted(out.rglob("*.parquet")):
        print(f"{path.relative_to(out)}  {path.stat().st_size / 1e6:8.2f} MB")


if __name__ == "__main__":
    main()
