#!/usr/bin/env python3
"""
Build a small, self-consistent test subset of the MGC gene-cluster dataset.

Output files keep the same names and columns as the originals, so the
release-build code can be developed against the subset unchanged.

How the subset is chosen
------------------------
1. Seed reps = a reproducible random fraction of cluster reps (hash of Gene_id)
              + every rep whose taxon matches --taxon at any rank (optional)
              + every rep with a --family in any annotation column (optional)
2. All member genes of the seed reps   -> "contigs containing cluster X" is complete
3. The contigs those genes sit on (contig = gene id minus its trailing _N)
4. ALL genes on those contigs          -> contig gene maps are complete
5. Cluster reps of those extra genes are kept as "context" reps
   (annotations only; listed in subset_seed_reps.parquet as is_seed = false)
6. Abundance rows for seed reps in all samples
   (--context-abundance adds the context reps; several times larger)
7. All samples and the whole taxa table (both small).

Usage
-----
  pip install duckdb pandas
  python make_test_subset.py --src /path/to/mgc --out test_tiny  --fraction 0.0002
  python make_test_subset.py --src /path/to/mgc --out test_small --fraction 0.005 \
      --taxon Prochlorococcus --taxon SAR11 --family K02588 --family PF00142
"""
import argparse
import json
import time
from pathlib import Path

import duckdb

# --------------------------------------------------------------------------
# Source layout. Paths are relative to --src (globs allowed).
# --------------------------------------------------------------------------
FILES = {
    "samples": "mgc.samples.parquet",
    "contigs": "mgc.contigs.parquet",
    "taxa": "mgc.taxa.parquet",
    "genes": "mgc.genes.parquet",
    "abundances": "mgc.abundances.parquet",
    "cluster_reps": "mgc.cluster_reps.parquet",
}

FUNCTION_COLUMNS = [
    "KEGG", "PFAM", "TIGRFAM", "EggNOG_OG", "CAZy",
    "BiGG_Reaction", "EggNOG_KEGG", "EggNOG_PFAM",
]
TAXON_RANKS = ["domain", "phylum", "class", "order", "family", "genus", "species"]

# Gene "X_c12_3" lies on contig "X_c12"; contig "X_c12" comes from sample "X".
GENE_TO_CONTIG = "regexp_extract({}, '^(.*)_[0-9]+$', 1)"
CONTIG_TO_SAMPLE = "regexp_extract({}, '^(.*)_c[0-9]+$', 1)"
# Annotation cells may hold several values; these characters separate them.
FUNCTION_SEPARATOR_REGEX = "[,;| ]+"
# --------------------------------------------------------------------------


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def write(con, sql: str, out: Path, name: str, order_by: str | None):
    path = out / FILES.get(name, f"{name}.parquet")
    t0 = time.time()
    order = f" ORDER BY {order_by}" if order_by else ""
    con.execute(
        f"COPY ({sql}{order}) TO '{path}' "
        "(FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 122880)"
    )
    n = con.execute(f"SELECT count(*) FROM read_parquet('{path}')").fetchone()[0]
    mb = path.stat().st_size / 1e6
    print(f"  {path.name:28s} {n:>14,} rows  {mb:>10.1f} MB  ({time.time() - t0:.0f}s)")
    return {"rows": n, "mb": round(mb, 1)}


def build(con, args):
    src = {k: f"read_parquet('{Path(args.src) / v}')" for k, v in FILES.items()}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # ---- 1. seed reps ------------------------------------------------------
    conds = [f"(hash(r.Gene_id) % 1000000) < {int(args.fraction * 1_000_000)}"]
    params: list = []
    if args.taxon:
        rank_match = " OR ".join(f"lower(t.{q(rk)}) = lower(?)" for rk in TAXON_RANKS)
        for name in args.taxon:
            conds.append(f"({rank_match})")
            params.extend([name] * len(TAXON_RANKS))
    if args.family:
        for col in FUNCTION_COLUMNS:
            conds.append(
                f"list_has_any(regexp_split_to_array(coalesce(r.{q(col)}, ''), "
                f"'{FUNCTION_SEPARATOR_REGEX}'), ?::VARCHAR[])"
            )
            params.append(args.family)

    print("Selecting seed reps ...")
    con.execute(
        "CREATE TEMP TABLE seed AS SELECT DISTINCT r.Gene_id AS rep "
        f"FROM {src['cluster_reps']} r LEFT JOIN {src['taxa']} t ON r.Taxon_id = t.\"index\" "
        f"WHERE {' OR '.join(conds)}",
        params,
    )
    n_seed = con.execute("SELECT count(*) FROM seed").fetchone()[0]
    print(f"  {n_seed:,} seed reps")
    if args.taxon or args.family:
        # report how many seeds came from the targeted picks
        for label, vals in (("taxon", args.taxon), ("family", args.family)):
            if vals:
                print(f"  (--{label} {', '.join(vals)} included)")

    # ---- 2-4. member genes -> contigs -> all genes on those contigs --------
    print("Collecting contigs and genes (full pass over genes) ...")
    contig_of_gene = GENE_TO_CONTIG.format("Gene")
    con.execute(
        f"CREATE TEMP TABLE ctg AS SELECT DISTINCT {contig_of_gene} AS contig "
        f"FROM {src['genes']} WHERE Cluster_rep IN (SELECT rep FROM seed)"
    )
    print(f"  {con.execute('SELECT count(*) FROM ctg').fetchone()[0]:,} contigs")
    con.execute(
        f"CREATE TEMP TABLE genes_sub AS SELECT *, {contig_of_gene} AS _contig "
        f"FROM {src['genes']} WHERE {contig_of_gene} IN (SELECT contig FROM ctg)"
    )

    # ---- 5. final rep set ---------------------------------------------------
    con.execute(
        "CREATE TEMP TABLE rep_set AS "
        "SELECT rep, true AS is_seed FROM seed "
        "UNION ALL SELECT DISTINCT Cluster_rep, false FROM genes_sub "
        "WHERE Cluster_rep IS NOT NULL AND Cluster_rep NOT IN (SELECT rep FROM seed)"
    )
    abund_reps = "SELECT rep FROM rep_set" if args.context_abundance else "SELECT rep FROM seed"

    # ---- write (same file names and columns as the source) -----------------
    print(f"Writing to {out}/ ...")
    stats = {}
    stats["cluster_reps"] = write(
        con,
        f"SELECT * FROM {src['cluster_reps']} WHERE Gene_id IN (SELECT rep FROM rep_set)",
        out, "cluster_reps", "Taxon_id, Gene_id",
    )
    stats["genes"] = write(
        con, "SELECT * EXCLUDE (_contig) FROM genes_sub", out, "genes", "_contig, Start",
    )
    stats["contigs"] = write(
        con,
        f"SELECT * FROM {src['contigs']} WHERE Contig_id IN (SELECT contig FROM ctg)",
        out, "contigs", "Contig_id",
    )
    stats["samples"] = write(con, f"SELECT * FROM {src['samples']}", out, "samples", "Sample_id")
    stats["taxa"] = write(con, f"SELECT * FROM {src['taxa']}", out, "taxa", '"index"')
    print("  (abundances: full pass over the largest file) ...")
    stats["abundances"] = write(
        con,
        f"SELECT * FROM {src['abundances']} WHERE Gene_id IN ({abund_reps})",
        out, "abundances", "Gene_id, Sample",
    )
    stats["seed_reps"] = write(
        con, "SELECT rep AS Gene_id, is_seed FROM rep_set", out, "subset_seed_reps", "Gene_id",
    )

    # ---- integrity checks ---------------------------------------------------
    p = {k: f"read_parquet('{out / v}')" for k, v in FILES.items()}
    checks = {
        "genes_without_contig":
            f"SELECT count(*) FROM {p['genes']} g ANTI JOIN {p['contigs']} c "
            f"ON {GENE_TO_CONTIG.format('g.Gene')} = c.Contig_id",
        "genes_without_rep":
            f"SELECT count(*) FROM {p['genes']} g ANTI JOIN {p['cluster_reps']} r "
            "ON g.Cluster_rep = r.Gene_id WHERE g.Cluster_rep IS NOT NULL",
        "seed_reps_missing_members":
            f"SELECT count(*) FROM {p['cluster_reps']} r "
            f"JOIN read_parquet('{out / 'subset_seed_reps.parquet'}') s USING (Gene_id) "
            f"WHERE s.is_seed AND r.Gene_count <> "
            f"(SELECT count(*) FROM {p['genes']} g WHERE g.Cluster_rep = r.Gene_id)",
        "abundance_without_rep":
            f"SELECT count(*) FROM {p['abundances']} a ANTI JOIN {p['cluster_reps']} r "
            "ON a.Gene_id = r.Gene_id",
        "abundance_without_sample":
            f"SELECT count(*) FROM {p['abundances']} a ANTI JOIN {p['samples']} s "
            "ON a.Sample = s.Sample_id",
        "contigs_without_sample":
            f"SELECT count(*) FROM {p['contigs']} c ANTI JOIN {p['samples']} s "
            f"ON {CONTIG_TO_SAMPLE.format('c.Contig_id')} = s.Sample_id",
        "reps_without_taxon":
            f"SELECT count(*) FROM {p['cluster_reps']} r ANTI JOIN {p['taxa']} t "
            "ON r.Taxon_id = t.\"index\" WHERE r.Taxon_id IS NOT NULL",
    }
    print("Integrity checks (all should be 0):")
    results = {}
    for name, sql in checks.items():
        results[name] = con.execute(sql).fetchone()[0]
        print(f"  {name:28s} {results[name]:,}")

    manifest = {
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "args": vars(args),
        "seed_reps": n_seed,
        "tables": stats,
        "integrity": results,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    total = sum(s["mb"] for s in stats.values())
    print(f"Done: {total:,.0f} MB total. Manifest: {out / 'manifest.json'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="folder holding the mgc.*.parquet files")
    ap.add_argument("--out", default="test_subset", help="output folder")
    ap.add_argument("--fraction", type=float, default=0.005, help="random fraction of reps to seed")
    ap.add_argument("--taxon", action="append", default=[],
                    help="include all reps with this taxon name at any rank (repeatable)")
    ap.add_argument("--family", action="append", default=[],
                    help="include all reps with this annotation, e.g. K02588 or PF00142 (repeatable)")
    ap.add_argument("--context-abundance", action="store_true", help="abundance for context reps too")
    ap.add_argument("--memory-limit", default="16GB")
    ap.add_argument("--threads", type=int, default=0, help="0 = all cores")
    ap.add_argument("--temp-dir", default=None, help="spill directory (needs free disk space)")
    args = ap.parse_args()

    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{args.memory_limit}'")
    if args.threads:
        con.execute(f"SET threads = {args.threads}")
    if args.temp_dir:
        con.execute(f"SET temp_directory = '{args.temp_dir}'")
    con.execute("SET preserve_insertion_order = false")
    build(con, args)


if __name__ == "__main__":
    main()
