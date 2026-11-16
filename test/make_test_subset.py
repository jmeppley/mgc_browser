#!/usr/bin/env python3
"""
Build a small, self-consistent test subset of the MGC gene-cluster dataset.

The output files keep the same names and columns as the source files, so code
written against the subset (the release build, the web views) runs unchanged on
the full data.

How the subset is chosen ("hybrid" sampling)
--------------------------------------------
1. Seed clusters: a reproducible random fraction of cluster reps, chosen by a
   hash of the rep id, limited to clusters with at most --max-seed-genes members
   (so one giant cluster can't pull in 100k contigs). Clusters picked by --taxon
   or --family are added on top, with no size limit.
2. Seed genes: every member gene of every seed cluster.
3. Contigs: every contig that holds a seed gene.
4. Genes: every gene on those contigs, so each contig's gene map is complete.
5. Clusters: every cluster with at least one kept gene. Two kinds:
     * seed clusters    - all members are kept, so the cluster is complete and
                          keeps its real rep id.
     * context clusters - came in only because a member sits on a pulled contig;
                          usually just one or two members are kept.
   If a cluster's real rep is not among its kept genes, the longest kept member
   becomes the new rep. The new rep inherits the old rep's annotations and
   abundance, and Gene_count is recomputed from the kept members.
6. Abundance: the rows of every kept cluster (seed and context), relabelled to
   the new rep id.
7. All samples and the whole taxa table (both are small).

What is real and what is approximate
------------------------------------
* Seed clusters are exact: members, rep id, annotations and abundance match the
  full data.
* Context clusters are partial. Their annotations and abundance describe the
  whole original cluster, so abundance will not add up from the kept members.
  This is fine for development, but nothing should rely on it.
* subset_reps.parquet maps every rep in the subset back to its original rep
  (orig_rep) and records whether it was a seed (is_seed). Tests can use
  is_seed to know which clusters are complete.

Usage
-----
  pip install duckdb
  # 1. Dry run: print the subset size (and an abundance estimate) without writing.
  python make_test_subset.py --src /path/to/mgc --out test_tiny --fraction 0.00002 --dry-run
  # 2. Real run.
  python make_test_subset.py --src /path/to/mgc --out test_tiny --fraction 0.00002
  python make_test_subset.py --src /path/to/mgc --out test_small --fraction 0.0005 \\
      --taxon Prochlorococcus --family K02588 --family PF00142

Output
------
  <out>/mgc.*.parquet       same names and columns as the source files
  <out>/subset_reps.parquet Gene_id (rep id in the subset), orig_rep, is_seed
  <out>/manifest.json       arguments, row counts, file sizes, integrity checks
"""
# Lets the "str | None" type hints work on Python 3.9 as well.
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb

# --------------------------------------------------------------------------
# Source layout. Paths are relative to --src (globs allowed, e.g. a folder of
# part files). Each output file gets the same name.
# --------------------------------------------------------------------------
FILES = {
    "samples": "mgc.samples.parquet",
    "contigs": "mgc.contigs.parquet",
    "taxa": "mgc.taxa.parquet",
    "genes": "mgc.genes.parquet",
    "abundances": "mgc.abundances.parquet",
    "cluster_reps": "mgc.cluster_reps.parquet",
}
SUBSET_REPS_FILE = "subset_reps.parquet"

# Annotation columns that --family searches. A cell may hold several values.
FUNCTION_COLUMNS = [
    "KEGG", "PFAM", "TIGRFAM", "EggNOG_OG", "CAZy",
    "BiGG_Reaction", "EggNOG_KEGG", "EggNOG_PFAM",
]
# Characters that separate several values in one annotation cell.
FUNCTION_SEPARATOR_REGEX = "[,;| ]+"
TAXON_RANKS = ["domain", "phylum", "class", "order", "family", "genus", "species"]

# ID conventions (the files have no explicit foreign-key columns for these):
#   gene   "X_c12_3" lies on contig "X_c12"  (drop the trailing _N)
#   contig "X_c12"   comes from sample "X"   (drop the trailing _cN)
GENE_TO_CONTIG = "regexp_extract({}, '^(.*)_[0-9]+$', 1)"
CONTIG_TO_SAMPLE = "regexp_extract({}, '^(.*)_c[0-9]+$', 1)"

# Seed selection keeps a rep when hash(rep id) % HASH_BUCKETS < fraction * HASH_BUCKETS.
# A large modulus lets very small fractions (e.g. 0.00002) still be honoured.
HASH_BUCKETS = 1_000_000_000

# Parquet writer settings for every output file.
PARQUET_OPTIONS = "FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 122880"
# --------------------------------------------------------------------------


def q(name: str) -> str:
    """Quote an SQL identifier (needed for column names like "order" or "index")."""
    return '"' + name.replace('"', '""') + '"'


def scalar(con: duckdb.DuckDBPyConnection, sql: str, params=None):
    """Run a query that returns a single value and return that value."""
    return con.execute(sql, params or []).fetchone()[0]


def column_type(con: duckdb.DuckDBPyConnection, relation: str, column: str) -> str:
    """
    Return the SQL type of `column` in `relation` (a table name or read_parquet(...)).

    Used to cast recomputed values back to the source column's type, so the
    subset's schema matches the original exactly.
    """
    rows = con.execute(f"DESCRIBE SELECT {q(column)} FROM {relation}").fetchall()
    return rows[0][1]


def select_seed_reps(con, src: dict, args) -> int:
    """
    Create temp table `seed(rep)`: the cluster reps whose clusters are kept complete.

    A rep is a seed when any of these holds:
      * it falls in the random sample (hash of Gene_id below the --fraction
        cutoff) AND its cluster has at most --max-seed-genes members;
      * its taxon matches a --taxon name at any rank (case-insensitive);
      * any of its annotation columns contains a --family value.

    Hashing the id (instead of random()) means the same arguments always give the
    same subset. Returns the number of seed reps.
    """
    cutoff = int(args.fraction * HASH_BUCKETS)
    conditions = [
        f"((hash(r.Gene_id) % {HASH_BUCKETS}) < {cutoff} "
        f"AND r.Gene_count <= {int(args.max_seed_genes)})"
    ]
    params: list = []

    # --taxon NAME: match NAME against every rank of the rep's taxon.
    for name in args.taxon:
        rank_match = " OR ".join(f"lower(t.{q(rank)}) = lower(?)" for rank in TAXON_RANKS)
        conditions.append(f"({rank_match})")
        params.extend([name] * len(TAXON_RANKS))

    # --family VALUE: split each annotation cell into a list of values and look
    # for any of the requested ones (exact match on whole values, not substrings).
    if args.family:
        for col in FUNCTION_COLUMNS:
            conditions.append(
                f"list_has_any(regexp_split_to_array(coalesce(r.{q(col)}, ''), "
                f"'{FUNCTION_SEPARATOR_REGEX}'), ?::VARCHAR[])"
            )
            params.append(args.family)

    con.execute(
        "CREATE TEMP TABLE seed AS "
        "SELECT DISTINCT r.Gene_id AS rep "
        f"FROM {src['cluster_reps']} r "
        f"LEFT JOIN {src['taxa']} t ON r.Taxon_id = t.\"index\" "
        f"WHERE {' OR '.join(conditions)}",
        params,
    )
    return scalar(con, "SELECT count(*) FROM seed")


def collect_contigs_and_genes(con, src: dict) -> None:
    """
    Create temp tables `ctg(contig)` and `genes_sub` (all kept genes).

    Step 1 scans the genes file for members of seed clusters and records the
    contigs they sit on. Step 2 scans it again for every gene on those contigs.
    Both scans read all ~490M gene ids, so this is the slow part.

    `genes_sub` holds every source column plus two helper columns, dropped when
    the genes file is written:
      _contig  contig id, derived from the gene id
      _len     gene length in bp, used to choose a new rep
    Every seed member is in `genes_sub`, because its contig was pulled in step 1.
    """
    contig_of_gene = GENE_TO_CONTIG.format("Gene")
    con.execute(
        f"CREATE TEMP TABLE ctg AS SELECT DISTINCT {contig_of_gene} AS contig "
        f"FROM {src['genes']} WHERE Cluster_rep IN (SELECT rep FROM seed)"
    )
    con.execute(
        "CREATE TEMP TABLE genes_sub AS "
        f"SELECT *, {contig_of_gene} AS _contig, abs(\"End\" - Start) + 1 AS _len "
        f"FROM {src['genes']} "
        f"WHERE {contig_of_gene} IN (SELECT contig FROM ctg)"
    )


def assign_cluster_reps(con) -> None:
    """
    Create temp table `rep_map(orig_rep, new_rep, is_seed, n_genes)`.

    There is one row per cluster with at least one kept gene:
      orig_rep  the cluster's rep in the source data
      new_rep   the rep it has in the subset (a gene that is in `genes_sub`)
      is_seed   true for seed clusters (complete), false for context clusters
      n_genes   number of kept members: the subset's new Gene_count

    The new rep is the first kept member in this order:
      1. the original rep itself, if it was kept (always true for seed
         clusters, because all their members are kept);
      2. otherwise the longest kept member;
      3. ties broken by the smallest gene id, so reruns pick the same gene.
    Genes with no cluster (Cluster_rep IS NULL) are left out; they keep a NULL rep.
    """
    con.execute(
        """
        CREATE TEMP TABLE rep_map AS
        WITH ranked AS (
            SELECT
                Cluster_rep AS orig_rep,
                Gene,
                row_number() OVER (
                    PARTITION BY Cluster_rep
                    ORDER BY (Gene = Cluster_rep) DESC, _len DESC, Gene
                ) AS pick,
                count(*) OVER (PARTITION BY Cluster_rep) AS n_genes
            FROM genes_sub
            WHERE Cluster_rep IS NOT NULL
        )
        SELECT
            orig_rep,
            Gene AS new_rep,
            orig_rep IN (SELECT rep FROM seed) AS is_seed,
            n_genes
        FROM ranked
        WHERE pick = 1
        """
    )


def report_counts(con, src: dict) -> dict:
    """
    Print and return the subset's size before anything is written.

    The abundance estimate assumes the kept clusters have the dataset's average
    number of non-zero samples (total abundance rows / total reps). Both totals
    come from Parquet metadata, so they cost nothing to read. Seed clusters skew
    a little larger than average, so treat the estimate as a rough guide.
    """
    counts = {
        "seed_clusters": scalar(con, "SELECT count(*) FROM rep_map WHERE is_seed"),
        "context_clusters": scalar(con, "SELECT count(*) FROM rep_map WHERE NOT is_seed"),
        "renamed_reps": scalar(con, "SELECT count(*) FROM rep_map WHERE new_rep <> orig_rep"),
        "contigs": scalar(con, "SELECT count(*) FROM ctg"),
        "genes": scalar(con, "SELECT count(*) FROM genes_sub"),
    }
    total_abund = scalar(con, f"SELECT count(*) FROM {src['abundances']}")
    total_reps = scalar(con, f"SELECT count(*) FROM {src['cluster_reps']}")
    n_clusters = counts["seed_clusters"] + counts["context_clusters"]
    counts["abundance_rows_estimate"] = int(n_clusters * total_abund / max(total_reps, 1))

    print("Subset size:")
    for name, n in counts.items():
        print(f"  {name:26s} {n:>14,}")
    return counts


def write(con, sql: str, path: Path, order_by: str | None) -> dict:
    """
    Write the result of `sql` to the Parquet file at `path`, sorted by `order_by`.

    Prints and returns the row count and file size, which go into the manifest.
    """
    t0 = time.time()
    order = f" ORDER BY {order_by}" if order_by else ""
    con.execute(f"COPY ({sql}{order}) TO '{path}' ({PARQUET_OPTIONS})")
    n = scalar(con, f"SELECT count(*) FROM read_parquet('{path}')")
    mb = path.stat().st_size / 1e6
    print(f"  {path.name:28s} {n:>14,} rows  {mb:>10.1f} MB  ({time.time() - t0:.0f}s)")
    return {"rows": n, "mb": round(mb, 1)}


def write_tables(con, src: dict, out: Path) -> dict:
    """
    Write every subset table to `out`, with the same file names and columns as the source.

    Rep ids are rewritten through `rep_map` everywhere they appear:
      cluster_reps.Gene_id, genes.Cluster_rep, abundances.Gene_id.
    `SELECT * REPLACE (...)` swaps a column's value but keeps the column's name and
    position, so the schema stays identical. Gene_count is cast back to its source
    type. Returns per-table stats for the manifest.
    """
    gene_count_type = column_type(con, src["cluster_reps"], "Gene_count")
    stats = {}

    # Annotations come from the original rep; only the id and member count change.
    stats["cluster_reps"] = write(
        con,
        f"SELECT r.* REPLACE (m.new_rep AS Gene_id, "
        f"CAST(m.n_genes AS {gene_count_type}) AS Gene_count) "
        f"FROM {src['cluster_reps']} r JOIN rep_map m ON r.Gene_id = m.orig_rep",
        out / FILES["cluster_reps"], "Taxon_id, Gene_id",
    )
    # LEFT JOIN keeps genes with no cluster; their Cluster_rep stays NULL.
    stats["genes"] = write(
        con,
        "SELECT g.* EXCLUDE (_contig, _len) REPLACE (m.new_rep AS Cluster_rep) "
        "FROM genes_sub g LEFT JOIN rep_map m ON g.Cluster_rep = m.orig_rep",
        out / FILES["genes"], "_contig, Start",
    )
    stats["contigs"] = write(
        con,
        f"SELECT * FROM {src['contigs']} WHERE Contig_id IN (SELECT contig FROM ctg)",
        out / FILES["contigs"], "Contig_id",
    )
    stats["samples"] = write(
        con, f"SELECT * FROM {src['samples']}", out / FILES["samples"], "Sample_id",
    )
    stats["taxa"] = write(
        con, f"SELECT * FROM {src['taxa']}", out / FILES["taxa"], '"index"',
    )
    print("  (abundances: full pass over the largest file) ...")
    stats["abundances"] = write(
        con,
        f"SELECT a.* REPLACE (m.new_rep AS Gene_id) "
        f"FROM {src['abundances']} a JOIN rep_map m ON a.Gene_id = m.orig_rep",
        out / FILES["abundances"], "Gene_id, Sample",
    )
    stats["subset_reps"] = write(
        con,
        "SELECT new_rep AS Gene_id, orig_rep, is_seed FROM rep_map",
        out / SUBSET_REPS_FILE, "Gene_id",
    )
    return stats


def run_integrity_checks(con, src: dict, out: Path) -> dict:
    """
    Run consistency checks on the written subset. Every count should be 0.

    Checks:
      genes_without_contig      a gene's contig (from its id) is not in contigs
      genes_without_rep         a gene's Cluster_rep is not in cluster_reps
      reps_not_own_member       a rep is not a gene in its own cluster
      duplicate_reps            a rep id appears more than once in cluster_reps
      gene_count_mismatch       Gene_count differs from the number of kept members
      seed_clusters_incomplete  a seed cluster has fewer members than in the source
      abundance_without_rep     an abundance row's rep is not in cluster_reps
      abundance_without_sample  an abundance row's sample is not in samples
      contigs_without_sample    a contig's sample (from its id) is not in samples
      reps_without_taxon        a rep's Taxon_id is not in taxa

    A non-zero count usually points at the source data, not at this script
    (for example, a gene whose Cluster_rep is missing from cluster_reps).
    """
    p = {k: f"read_parquet('{out / v}')" for k, v in FILES.items()}
    subset_reps = f"read_parquet('{out / SUBSET_REPS_FILE}')"
    member_counts = (
        f"(SELECT Cluster_rep, count(*) AS n FROM {p['genes']} "
        "WHERE Cluster_rep IS NOT NULL GROUP BY Cluster_rep)"
    )
    checks = {
        "genes_without_contig":
            f"SELECT count(*) FROM {p['genes']} g ANTI JOIN {p['contigs']} c "
            f"ON {GENE_TO_CONTIG.format('g.Gene')} = c.Contig_id",
        "genes_without_rep":
            f"SELECT count(*) FROM {p['genes']} g ANTI JOIN {p['cluster_reps']} r "
            "ON g.Cluster_rep = r.Gene_id WHERE g.Cluster_rep IS NOT NULL",
        "reps_not_own_member":
            f"SELECT count(*) FROM {p['cluster_reps']} r ANTI JOIN {p['genes']} g "
            "ON g.Gene = r.Gene_id AND g.Cluster_rep = r.Gene_id",
        "duplicate_reps":
            f"SELECT count(*) - count(DISTINCT Gene_id) FROM {p['cluster_reps']}",
        "gene_count_mismatch":
            f"SELECT count(*) FROM {p['cluster_reps']} r "
            f"LEFT JOIN {member_counts} m ON m.Cluster_rep = r.Gene_id "
            "WHERE r.Gene_count IS DISTINCT FROM coalesce(m.n, 0)",
        # Seeds keep their real ids, so compare with the source Gene_count directly.
        "seed_clusters_incomplete":
            f"SELECT count(*) FROM {subset_reps} s "
            f"JOIN {p['cluster_reps']} r USING (Gene_id) "
            f"JOIN {src['cluster_reps']} o ON o.Gene_id = s.orig_rep "
            "WHERE s.is_seed AND r.Gene_count <> o.Gene_count",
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
        results[name] = scalar(con, sql)
        print(f"  {name:28s} {results[name]:,}")
    return results


def build(con, args) -> None:
    """
    Run the whole pipeline: select seeds, collect genes and contigs, assign reps,
    report the size, then (unless --dry-run) write the tables, check them and
    write manifest.json.
    """
    src = {k: f"read_parquet('{Path(args.src) / v}')" for k, v in FILES.items()}
    out = Path(args.out)

    print("Selecting seed clusters ...")
    n_seed = select_seed_reps(con, src, args)
    print(f"  {n_seed:,} seed clusters")

    print("Collecting contigs and genes (two passes over genes) ...")
    collect_contigs_and_genes(con, src)
    assign_cluster_reps(con)
    counts = report_counts(con, src)

    if args.dry_run:
        print("Dry run: nothing written.")
        return

    out.mkdir(parents=True, exist_ok=True)
    print(f"Writing to {out}/ ...")
    stats = write_tables(con, src, out)
    integrity = run_integrity_checks(con, src, out)

    manifest = {
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "method": "hybrid: seed clusters -> their contigs -> all genes on those contigs",
        "args": vars(args),
        "counts": counts,
        "tables": stats,
        "integrity": integrity,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    total = sum(s["mb"] for s in stats.values())
    print(f"Done: {total:,.0f} MB total. Manifest: {out / 'manifest.json'}")
    if any(integrity.values()):
        print("WARNING: some integrity checks are non-zero; see above.")


def parse_args() -> argparse.Namespace:
    """Define and parse the command-line options."""
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--src", required=True, help="folder holding the mgc.*.parquet files")
    ap.add_argument("--out", default="test_subset", help="output folder")
    ap.add_argument("--fraction", type=float, default=0.00002,
                    help="random fraction of cluster reps to use as seeds (default 0.00002)")
    ap.add_argument("--max-seed-genes", type=int, default=500,
                    help="largest cluster (in member genes) allowed as a random seed (default 500); "
                         "--taxon/--family picks are not limited")
    ap.add_argument("--taxon", action="append", default=[],
                    help="also seed every rep with this taxon name at any rank (repeatable)")
    ap.add_argument("--family", action="append", default=[],
                    help="also seed every rep with this annotation, e.g. K02588 or PF00142 (repeatable)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the subset size and an abundance estimate, then stop without writing")
    ap.add_argument("--memory-limit", default="16GB", help="DuckDB memory limit (default 16GB)")
    ap.add_argument("--threads", type=int, default=0, help="DuckDB threads; 0 = all cores")
    ap.add_argument("--temp-dir", default=None, help="DuckDB spill directory (needs free disk space)")
    return ap.parse_args()


def main() -> None:
    """Configure an in-memory DuckDB connection and build the subset."""
    args = parse_args()
    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{args.memory_limit}'")
    if args.threads:
        con.execute(f"SET threads = {args.threads}")
    if args.temp_dir:
        con.execute(f"SET temp_directory = '{args.temp_dir}'")
    # Output files are sorted explicitly, so DuckDB need not preserve input order.
    con.execute("SET preserve_insertion_order = false")
    build(con, args)


if __name__ == "__main__":
    main()
