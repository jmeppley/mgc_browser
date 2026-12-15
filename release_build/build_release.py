#!/usr/bin/env python3
"""
Build an immutable, versioned MGC data release from the raw mgc.*.parquet files.

The web app reads only the release folder this script writes. The folder is
self-contained: it holds every table the browser needs, sorted for the question
each one answers, plus the KEGG and sample-column metadata from the YAML files
next to this script. Later the same folder can be copied to S3; DuckDB reads it
there with the same SQL.

Inputs
------
  --src folder with mgc.samples / contigs / genes / cluster_reps / taxa /
        abundances .parquet (the full data, or a subset from make_test_subset.py),
        or the public Dataverse download (doi:10.7910/DVN/YTD1HS, fetched by
        download_dataverse.py), which splits contigs, genes and abundances into
        several files and stores abundance wide (one column per sample).
        With --no-abundances the abundance files aren't needed (nor read): the
        release then has no abundance tables, and the abundance statistics in
        reps (n_samples, mean/max_abundance) are NULL; see build()
  kegg_metadata.yaml    KO symbols and definitions, pathway names, KO->pathway links
  sample_metadata.yaml  display name, units and description of each sample column

Release tables (one Parquet file each)
--------------------------------------
  table                  sorted by                  answers
  samples                sample_id                  sample metadata browsing (+ n_clusters)
  sample_columns         position                   labels/units for sample columns
  taxa                   taxon_id (= lineage order) taxonomy, names, lineage, rep_id range
  reps                   rep_id (= lineage order)   filter reps; rep stats; annotations
  rep_lookup             rep (string)               rep string id -> rep_id
  rep_families           family, rep_id             reps with a given function
  contigs                contig (= contig_id)       contig details; contig string -> id
  genes_by_contig        contig_id, start           genes along a contig
  genes_by_rep           rep_id, contig_id          contigs holding a cluster member
  contig_families        family, contig_id          contigs with function A AND B
  abundance_by_rep       rep_id, sample_id          abundance export for a rep search *
  abundance_by_sample    sample_id, abundance_rank  reps in one sample, by abundance *
  kegg_ko                ko                         KO symbol and definition
  kegg_pathway           pathway                    pathway name
  kegg_ko_pathway        ko, pathway                KO <-> pathway links
  manifest.json          -                          version, layout, sources, row counts, checks
  * not built with --no-abundances (manifest "abundances": false); nor is
    samples.n_clusters

Key design points
-----------------
* Integer surrogate keys (sample_id, taxon_id, rep_id, contig_id) keep the big
  tables small and joins fast. They may change between releases, so URLs and
  saved searches should use the string ids (rep, contig, Sample_id) and look
  the integers up through rep_lookup / contigs / samples.
* Taxa come from several taxonomies that disagree on eukaryote names (e.g.
  Bacillariophyta is a phylum in RefSeq but a class-level group under Ochrophyta
  in EukZoo). Each rep's taxonomy is inferred from its source database: GTDB for
  Bacteria and Archaea, otherwise from `top hit DB` via TAXONOMY_BY_DB (RefSeq,
  EukZoo, ALOHA_vir). A source taxon used by reps from two taxonomies (common
  for higher taxa) becomes one release taxon per taxonomy, with its own taxon_id.
  Names are only unique within a taxonomy, so taxon filters must match on
  (taxonomy, lineage).
* taxon_id and rep_id follow lineage order: taxonomy, then domain, phylum, ...,
  species. So all reps under one taxon form a contiguous rep_id range.
  taxa.rep_id_min/max give that range for each taxon; a subtree is the min/max
  over its taxa (within one taxonomy).
* contig_id follows the string order of the contig id, so contigs.parquet is
  sorted both ways and serves as the contig lookup table.
* Gene ids are not stored: gene id = contig || '_' || gene_no. The build checks
  that this holds for every gene.
* Function annotations come from the columns named in FAMILY_SOURCES. Each cell
  is split on , ; | or whitespace, and prefixes like "ko:" are stripped, so
  "K02031,ko:K02032" becomes [K02031, K02032]. Other annotation columns
  (KEGG, PFAM, BiGG_Reaction) are left out of the release.
* GC values are stored as percentages, as in the source files.

Usage
-----
  pip install duckdb pyyaml
  python release_build/build_release.py --src test/test_data --version test \\
      --out test/test_release
  python release_build/build_release.py --src /data/mgc/parquet --version 3.1 \\
      --out /data/mgc/releases/3.1 --temp-dir /scratch/duckdb_tmp

The release is written to <out>.partial and renamed to <out> only when every
table is written, so a failed build never leaves a half-finished release behind.
"""
# Lets the "str | None" type hints work on Python 3.9 as well.
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import duckdb
import yaml

HERE = Path(__file__).resolve().parent
KEGG_METADATA_YAML = HERE / "kegg_metadata.yaml"
SAMPLE_METADATA_YAML = HERE / "sample_metadata.yaml"

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------
# Raw input files, found anywhere under --src.
SOURCE_FILES = {
    "samples": "mgc.samples.parquet",
    "contigs": "mgc.contigs.parquet",
    "taxa": "mgc.taxa.parquet",
    "genes": "mgc.genes.parquet",
    "abundances": "mgc.abundances.parquet",
    "cluster_reps": "mgc.cluster_reps.parquet",
}
# The public Dataverse download (doi:10.7910/DVN/YTD1HS) splits the big tables
# into several files (in contigs/, genes/ and abundances/ subfolders). Contig and
# gene files have the same columns as the single files. Abundance files are wide:
# Gene_id plus one FLOAT column per sample, NULL where the rep has no abundance.
SPLIT_SOURCE_FILES = {
    "contigs": "mgc.contigs.*.parquet",
    "genes": "mgc.genes.*.parquet",
    "abundances": "mgc.abundance_*.parquet",
}

# Function annotations kept in the release: release name -> source column in
# mgc.cluster_reps. Each becomes a list column in `reps` and a `source` value in
# rep_families / contig_families. KEGG and PFAM come from the EggNOG columns;
# the separate KEGG, PFAM and BiGG_Reaction columns are not used.
FAMILY_SOURCES = {
    "kegg": "EggNOG_KEGG",
    "pfam": "EggNOG_PFAM",
    "tigrfam": "TIGRFAM",
    "eggnog_og": "EggNOG_OG",
    "cazy": "CAZy",
}
# Annotation cells hold several values separated by any of these characters.
FAMILY_SEPARATOR_REGEX = r"[,;|\s]+"
# Database prefixes to strip from each value (e.g. "ko:K02032" -> "K02032").
FAMILY_PREFIX_REGEX = r"^[A-Za-z]+:"

TAXON_RANKS = ["domain", "phylum", "class", "order", "family", "genus", "species"]
RANK_ABBREVIATIONS = {rank: rank[0] for rank in TAXON_RANKS}  # d, p, c, o, f, g, s

# Which taxonomy a rep's taxon belongs to. Bacteria and Archaea are always GTDB.
# Other reps are assigned by their `top hit DB`: eukaryote and viral RefSeq hits
# come through GTRSDB. A database not listed here is used under its own name
# (and reported in the build notes).
PROKARYOTE_TAXONOMY = "GTDB"
PROKARYOTE_DOMAINS = ["Bacteria", "Archaea"]
TAXONOMY_BY_DB = {
    "GTRSDB": "RefSeq",
    "EukZoo": "EukZoo",
    "ALOHA_vir": "ALOHA_vir",
}
# Placeholder rank names ("Incertae sedis", "Uncertain", ...). They legitimately
# occur under many parents, so the duplicate-name notes ignore them; the app
# should never match taxa on them alone.
PLACEHOLDER_NAME_REGEX = r"incertae|uncertain|unclassified"

# Sample columns stored with floating-point noise (0.020000000000000004);
# rounded to this many decimals in the release.
ROUND_SAMPLE_COLUMNS = {"filter_size_um": 4, "pre_filter_size_um": 4}

# ID conventions (the raw files have no explicit foreign-key columns for these):
#   gene   "X_c12_3" lies on contig "X_c12" and is gene number 3 on it
#   contig "X_c12"   comes from sample "X"
GENE_TO_CONTIG = "regexp_extract({}, '^(.*)_[0-9]+$', 1)"
GENE_TO_NUMBER = "regexp_extract({}, '_([0-9]+)$', 1)"
CONTIG_TO_SAMPLE = "regexp_extract({}, '^(.*)_c[0-9]+$', 1)"

# Parquet V2 encodings (DELTA_BINARY_PACKED for integers, BYTE_STREAM_SPLIT for
# floats): abundance_rank (1, 2, 3, ... per sample) shrinks from ~1.7 bytes/row
# to almost nothing and rep_id lists get smaller too; reads are as fast or faster.
PARQUET_OPTIONS = ("FORMAT parquet, COMPRESSION zstd, PARQUET_VERSION V2, "
                   "ROW_GROUP_SIZE {row_group_size}")
ROW_GROUP_SIZE = 122_880
# The two ~9B-row abundance tables use bigger row groups: with 122,880 rows each
# had ~75,000 row groups, a ~22 MB footer that every query had to search
# (~75 MB of cache per web worker, ~0.2 s per query). A lookup (one sample's
# page, one rep's samples) then reads one ~1M-row group, a few MB.
ABUNDANCE_ROW_GROUP_SIZE = 1_048_576
MAX_DEFAULT_THREADS = 16
# --------------------------------------------------------------------------


# ---- small helpers ---------------------------------------------------------

def q(name: str) -> str:
    """Quote an SQL identifier (needed for names like "order", "index" or "top hit")."""
    return '"' + name.replace('"', '""') + '"'


def scalar(con: duckdb.DuckDBPyConnection, sql: str):
    """Run a query that returns a single value and return that value."""
    return con.execute(sql).fetchone()[0]


class Release:
    """
    Paths and bookkeeping for the release being written.

    `table(name)` gives the read_parquet(...) expression for a table already
    written, so later steps read earlier outputs from disk instead of holding
    them in memory. `stats` collects row counts and sizes for the manifest.
    """

    def __init__(self, folder: Path):
        self.folder = folder
        self.stats: dict = {}

    def path(self, name: str) -> Path:
        """Path of release table `name`."""
        return self.folder / f"{name}.parquet"

    def table(self, name: str) -> str:
        """SQL expression that reads release table `name`."""
        return f"read_parquet('{self.path(name)}')"

    def write(self, con, name: str, sql: str, order_by: str | None,
              row_group_size: int = ROW_GROUP_SIZE) -> None:
        """
        Write the result of `sql`, sorted by `order_by`, as release table `name`.

        `order_by` refers to output column names: the query is wrapped in an
        outer SELECT, so joins inside `sql` can't make a sort key ambiguous.
        Prints and records the row count, file size and time taken.
        """
        t0 = time.time()
        path = self.path(name)
        order = f" ORDER BY {order_by}" if order_by else ""
        options = PARQUET_OPTIONS.format(row_group_size=row_group_size)
        con.execute(f"COPY (SELECT * FROM ({sql}){order}) TO '{path}' ({options})")
        n = scalar(con, f"SELECT count(*) FROM {self.table(name)}")
        mb = path.stat().st_size / 1e6
        secs = time.time() - t0
        print(f"  {path.name:30s} {n:>15,} rows {mb:>10.1f} MB  ({secs:.0f}s)")
        self.stats[name] = {"rows": n, "mb": round(mb, 1), "seconds": round(secs, 1)}


def load_yaml(path: Path) -> dict:
    """Load a YAML file, using the fast C loader when PyYAML was built with it."""
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    with open(path) as handle:
        return yaml.load(handle, Loader=loader)


def define_macros(con) -> None:
    """
    Create the SQL macro split_families(cell) used by several steps.

    split_families turns one annotation cell into a sorted, de-duplicated list of
    values: it splits on FAMILY_SEPARATOR_REGEX, strips FAMILY_PREFIX_REGEX from
    each value and drops empty strings. An empty or NULL cell gives NULL.
    """
    con.execute(f"""
        CREATE OR REPLACE TEMP MACRO split_families(cell) AS (
            WITH parts AS (
                SELECT list_sort(list_distinct(list_filter(
                    list_transform(
                        regexp_split_to_array(coalesce(cell, ''), '{FAMILY_SEPARATOR_REGEX}'),
                        lambda x: regexp_replace(x, '{FAMILY_PREFIX_REGEX}', '')
                    ),
                    lambda x: x <> ''
                ))) AS vals
            )
            SELECT CASE WHEN len(vals) = 0 THEN NULL ELSE vals END FROM parts
        )
    """)


# ---- build steps (in the order they run) -----------------------------------

def build_samples(con, src: dict, rel: Release, sample_meta: dict) -> list[str]:
    """
    Write `samples` and `sample_columns`. Returns warnings about the YAML.

    samples: every source column except the YAML's `drop_columns`, plus integer
    sample_id (1-based, in Sample_id order). Column names are lower-cased, and Sample_id becomes `sample` so it
    can't clash with sample_id (DuckDB names are case-insensitive). Columns with
    a `type` in sample_metadata.yaml are cast to it (e.g. collection_date ->
    DATE), and ROUND_SAMPLE_COLUMNS are rounded.

    sample_columns: one row per sample column, in source order, with the release
    column name, the source column name, and the YAML's display_name, units and
    description.
    """
    all_cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src['samples']}").fetchall()]
    yaml_cols = sample_meta.get("columns", {})
    # drop_columns names may be given in release (lower-case) or source case.
    drop = {c.lower() for c in sample_meta.get("drop_columns", [])}
    # Columns in the YAML's order, then any it doesn't describe in source order:
    # the original files and the Dataverse download order them differently.
    yaml_order = {c: i for i, c in enumerate(yaml_cols)}
    source_cols = sorted((c for c in all_cols if c.lower() not in drop),
                         key=lambda c: (yaml_order.get(c, len(yaml_order)), all_cols.index(c)))

    warnings = []
    for col in sorted(drop - {c.lower() for c in all_cols}):
        warnings.append(f"{SAMPLE_METADATA_YAML.name} drops {col!r}, which is not in the samples file")
    for col in source_cols:
        if col not in yaml_cols:
            warnings.append(f"sample column {col!r} is not described in {SAMPLE_METADATA_YAML.name}")
    for col in yaml_cols:
        if col not in all_cols:
            warnings.append(f"{SAMPLE_METADATA_YAML.name} describes {col!r}, which is not in the samples file")

    def release_name(col: str) -> str:
        return "sample" if col == "Sample_id" else col.lower()

    select = []
    for col in source_cols:
        expr = q(col)
        cast_to = yaml_cols.get(col, {}).get("type")
        if cast_to:
            expr = f"CAST({expr} AS {cast_to})"
        if col in ROUND_SAMPLE_COLUMNS:
            expr = f"round({expr}, {ROUND_SAMPLE_COLUMNS[col]})"
        select.append(f"{expr} AS {q(release_name(col))}")

    rel.write(
        con, "samples",
        f"SELECT row_number() OVER (ORDER BY Sample_id)::SMALLINT AS sample_id, "
        f"{', '.join(select)} FROM {src['samples']}",
        "sample_id",
    )

    rows = [
        (i, release_name(col), col,
         yaml_cols.get(col, {}).get("display_name", col),
         yaml_cols.get(col, {}).get("units", ""),
         yaml_cols.get(col, {}).get("description", ""))
        for i, col in enumerate(source_cols)
    ]
    columns = list(zip(*rows))
    # COPY can't take query parameters, so stage the rows in a temp table first.
    con.execute(
        "CREATE TEMP TABLE sample_columns AS SELECT "
        "unnest($1::INTEGER[]) AS position, unnest($2::VARCHAR[]) AS column_name, "
        "unnest($3::VARCHAR[]) AS source_column, unnest($4::VARCHAR[]) AS display_name, "
        "unnest($5::VARCHAR[]) AS units, unnest($6::VARCHAR[]) AS description",
        [list(c) for c in columns],
    )
    rel.write(con, "sample_columns", "SELECT * FROM sample_columns", "position")
    return warnings


def taxonomy_sql(domain: str, db: str) -> str:
    """
    SQL expression giving the taxonomy of a rep from its taxon's `domain` and
    its `top hit DB` (both passed as SQL expressions). See TAXONOMY_BY_DB.
    """
    domains = ", ".join(f"'{d}'" for d in PROKARYOTE_DOMAINS)
    by_db = " ".join(f"WHEN {db} = '{k}' THEN '{v}'" for k, v in TAXONOMY_BY_DB.items())
    return (f"CASE WHEN {domain} IN ({domains}) THEN '{PROKARYOTE_TAXONOMY}' "
            f"{by_db} ELSE {db} END")


def assign_taxa(con, src: dict) -> None:
    """
    Create temp table `taxon_keys`: one row per (source taxon, taxonomy) pair.

    Columns: taxon_id (the release id), source_taxon_id (mgc.taxa "index"),
    taxonomy, and the seven rank columns.

    Pairs come from the reps: each rep's taxonomy is taxonomy_sql(domain, top hit
    DB). A source taxon used by reps from two taxonomies gives two rows. Source
    taxa no rep uses are kept once, with taxonomy GTDB for prokaryotes and NULL
    otherwise (there is no rep to infer it from).

    taxon_id is 1-based and follows lineage order: taxonomy, then domain, ...,
    species (NULL ranks last within their parent), then the source id. Taxa
    without a taxonomy sort last.
    """
    rank_cols = ", ".join(f"t.{q(rank)}" for rank in TAXON_RANKS)
    lineage_order = ", ".join(f"t.{q(rank)} NULLS LAST" for rank in TAXON_RANKS)
    domains = ", ".join(f"'{d}'" for d in PROKARYOTE_DOMAINS)
    con.execute(f"""
        CREATE TEMP TABLE taxon_keys AS
        WITH used AS (
            SELECT DISTINCT r.Taxon_id AS source_taxon_id,
                   {taxonomy_sql('t.domain', 'r."top hit DB"')} AS taxonomy
            FROM {src['cluster_reps']} r JOIN {src['taxa']} t ON r.Taxon_id = t."index"
        ),
        unused AS (
            SELECT t."index" AS source_taxon_id,
                   CASE WHEN t.domain IN ({domains}) THEN '{PROKARYOTE_TAXONOMY}' END AS taxonomy
            FROM {src['taxa']} t ANTI JOIN used u ON u.source_taxon_id = t."index"
        ),
        pairs AS (SELECT * FROM used UNION ALL SELECT * FROM unused)
        SELECT row_number() OVER (
                   ORDER BY p.taxonomy NULLS LAST, {lineage_order}, p.source_taxon_id
               )::INTEGER AS taxon_id,
               p.source_taxon_id::INTEGER AS source_taxon_id, p.taxonomy, {rank_cols}
        FROM pairs p JOIN {src['taxa']} t ON t."index" = p.source_taxon_id
    """)


def assign_rep_ids(con, src: dict, rel: Release) -> None:
    """
    Write `rep_lookup(rep, rep_id, taxon_id)`, sorted by the rep string.

    Each rep is matched to its release taxon in `taxon_keys` by (source taxon,
    taxonomy). rep_id is 1-based and ordered by taxon_id, then the rep string.
    Since taxon_id follows lineage order, the reps of any taxon (and of any
    whole subtree within a taxonomy) have consecutive rep_ids. Reps with no
    taxon come after all others.
    """
    rep_taxonomy = taxonomy_sql("t.domain", 'r."top hit DB"')
    rel.write(
        con, "rep_lookup",
        f"SELECT r.Gene_id AS rep, "
        f"row_number() OVER (ORDER BY k.taxon_id NULLS LAST, r.Gene_id)::INTEGER AS rep_id, "
        f"k.taxon_id "
        f"FROM {src['cluster_reps']} r "
        f"LEFT JOIN {src['taxa']} t ON r.Taxon_id = t.\"index\" "
        f"LEFT JOIN taxon_keys k ON k.source_taxon_id = r.Taxon_id "
        f"AND k.taxonomy IS NOT DISTINCT FROM {rep_taxonomy}",
        "rep",
    )


def build_contigs(con, src: dict, rel: Release) -> None:
    """
    Write `contigs`: one row per contig, with contig_id in contig-string order.

    Because contig_id follows the string order, the file is sorted by both, and
    serves as the lookup from contig string to contig_id. sample_id comes from
    the contig id's prefix. Columns are renamed for the app: Q2Q3 -> coverage,
    Q2Q3_norm -> coverage_per_bn_reads (coverage per 1e9 clean reads), GC -> gc_pct.
    """
    sample_of_contig = CONTIG_TO_SAMPLE.format("c.Contig_id")
    rel.write(
        con, "contigs",
        f"SELECT row_number() OVER (ORDER BY c.Contig_id)::INTEGER AS contig_id, "
        f"c.Contig_id AS contig, s.sample_id, c.Length AS length, c.Gene_count AS gene_count, "
        f"c.GC AS gc_pct, c.Q2Q3 AS coverage, c.Q2Q3_norm AS coverage_per_bn_reads "
        f"FROM {src['contigs']} c "
        f"LEFT JOIN {rel.table('samples')} s ON {sample_of_contig} = s.sample",
        "contig_id",
    )


def build_genes(con, src: dict, rel: Release) -> None:
    """
    Write `genes_by_contig` and `genes_by_rep`.

    Each gene gets its contig_id (joined on the contig string from the gene id),
    its gene_no (the trailing number of the gene id) and its rep_id. Genes whose
    contig is missing from contigs are dropped (counted in the checks); genes
    whose rep is unknown keep a NULL rep_id. genes_by_rep is the same data
    re-sorted, without genes that have no rep.
    """
    contig_of_gene = GENE_TO_CONTIG.format("g.Gene")
    gene_no = GENE_TO_NUMBER.format("g.Gene")
    rel.write(
        con, "genes_by_contig",
        f"SELECT c.contig_id, {gene_no}::INTEGER AS gene_no, g.Start AS start, g.\"End\" AS \"end\", "
        f"g.Fwd_Strand AS fwd_strand, g.GC AS gc_pct, r.rep_id "
        f"FROM {src['genes']} g "
        f"JOIN {rel.table('contigs')} c ON c.contig = {contig_of_gene} "
        f"LEFT JOIN {rel.table('rep_lookup')} r ON r.rep = g.Cluster_rep",
        "contig_id, start, gene_no",
    )
    rel.write(
        con, "genes_by_rep",
        f"SELECT rep_id, contig_id, gene_no, start, \"end\", fwd_strand, gc_pct "
        f"FROM {rel.table('genes_by_contig')} WHERE rep_id IS NOT NULL",
        "rep_id, contig_id, gene_no",
    )


def build_abundance(con, src: dict, rel: Release, wide_parts: list[str]) -> None:
    """
    Write `abundance_by_rep` (rep_id, sample_id, abundance) and
    `abundance_by_sample` (sample_id, abundance_rank, rep_id, abundance).

    Abundance is stored as FLOAT (float32), sparse as in the source: only the
    rows present in the source file. Rows whose rep or sample is unknown are
    dropped (counted in the checks). abundance_by_sample is the same data
    sorted by sample, highest abundance first (ties by rep_id), with
    abundance_rank = 1, 2, 3, ... within each sample. A page of a sample's
    reps is then `WHERE sample_id = ? AND abundance_rank BETWEEN ? AND ?`,
    which row-group statistics narrow to the groups holding it (a LIMIT/OFFSET
    has to read or sort all of a sample's rows: up to ~18M).

    On the full data (~9B rows) these two sorts are the most expensive part of
    the build; give DuckDB a --temp-dir with plenty of free space.

    Wide (Dataverse) abundance files are first converted one at a time
    (`wide_parts`, from source_exprs) into unsorted (rep_id, sample_id,
    abundance) Parquet files in <release>.partial/_abundance_staging, which
    are deleted afterwards.
    """
    def ids(source: str) -> str:
        return (f"SELECT r.rep_id, s.sample_id, a.abundance::FLOAT AS abundance "
                f"FROM {source} a "
                f"JOIN {rel.table('rep_lookup')} r ON r.rep = a.Gene_id "
                f"JOIN {rel.table('samples')} s ON s.sample = a.Sample")

    staging = rel.folder / "_abundance_staging"
    if wide_parts:
        staging.mkdir()
        t0 = time.time()
        for i, part in enumerate(wide_parts):
            con.execute(f"COPY ({ids(f'({part})')}) TO '{staging / f'part_{i:03d}.parquet'}' "
                        "(FORMAT parquet, COMPRESSION zstd)")
        print(f"  staged {len(wide_parts)} wide abundance files ({time.time() - t0:.0f}s)")
        by_rep = f"SELECT * FROM read_parquet('{staging}/*.parquet')"
    else:
        by_rep = ids(src["abundances"])
    rel.write(con, "abundance_by_rep", by_rep, "rep_id, sample_id",
              row_group_size=ABUNDANCE_ROW_GROUP_SIZE)
    if wide_parts:
        shutil.rmtree(staging)
    rel.write(
        con, "abundance_by_sample",
        f"SELECT sample_id, row_number() OVER (PARTITION BY sample_id "
        f"ORDER BY abundance DESC, rep_id)::INTEGER AS abundance_rank, rep_id, abundance "
        f"FROM {rel.table('abundance_by_rep')}",
        "sample_id, abundance_rank",
        row_group_size=ABUNDANCE_ROW_GROUP_SIZE,
    )


def add_sample_counts(con, rel: Release, sample_meta: dict) -> None:
    """
    Add derived columns to `samples` once abundance is written, and describe
    them in `sample_columns` (labels from `derived_columns` in the YAML):

      n_clusters   rows of the sample in abundance_by_sample (clusters with
                   abundance), so the sample page needn't count up to ~18M rows
    """
    derived = sample_meta.get("derived_columns", {})
    con.execute(f"CREATE TEMP TABLE samples_base AS SELECT * FROM {rel.table('samples')}")
    con.execute(f"CREATE TEMP TABLE sample_columns_base AS "
                f"SELECT * FROM {rel.table('sample_columns')}")
    rel.write(
        con, "samples",
        "SELECT s.*, coalesce(a.n, 0)::INTEGER AS n_clusters FROM samples_base s "
        f"LEFT JOIN (SELECT sample_id, count(*) AS n FROM {rel.table('abundance_by_sample')} "
        "GROUP BY sample_id) a USING (sample_id)",
        "sample_id",
    )
    meta = derived.get("n_clusters", {})
    con.execute(
        "INSERT INTO sample_columns_base SELECT (SELECT max(position) + 1 FROM "
        "sample_columns_base), 'n_clusters', NULL, ?, ?, ?",
        [meta.get("display_name", "n_clusters"), meta.get("units", ""),
         meta.get("description", "")])
    rel.write(con, "sample_columns", "SELECT * FROM sample_columns_base", "position")


def build_reps(con, src: dict, rel: Release, abundances: bool = True) -> None:
    """
    Write `reps`: one row per cluster rep, sorted by rep_id (lineage order).

    Columns:
      rep_id, rep, taxon_id, gene_count   identity and cluster size (from source)
      n_samples                           samples with abundance > 0
      mean_abundance, max_abundance       over those samples (NULL if none)
      <family lists>                      one list column per FAMILY_SOURCES entry
      eggnog_desc                         EggNOG free-text description
      top_hit, top_hit_pct_id, top_hit_score, top_hit_db
    The abundance statistics replace the per-row queries the old app ran.
    Without abundances they are NULL (same columns, so the app's SQL is the same).
    """
    family_cols = ", ".join(
        f"split_families(c.{q(source)}) AS {name}" for name, source in FAMILY_SOURCES.items()
    )
    stats = (f"""
            SELECT rep_id,
                   count(*) FILTER (WHERE abundance > 0)::INTEGER AS n_samples,
                   avg(abundance) FILTER (WHERE abundance > 0)::FLOAT AS mean_abundance,
                   max(abundance)::FLOAT AS max_abundance
            FROM {rel.table('abundance_by_rep')}
            GROUP BY rep_id""" if abundances else
             "SELECT NULL::INTEGER AS rep_id, NULL::INTEGER AS n_samples, "
             "NULL::FLOAT AS mean_abundance, NULL::FLOAT AS max_abundance WHERE false")
    n_samples = "coalesce(s.n_samples, 0)" if abundances else "s.n_samples"
    rel.write(
        con, "reps",
        f"""
        WITH stats AS ({stats}
        )
        SELECT l.rep_id, l.rep, l.taxon_id, c.Gene_count AS gene_count,
               {n_samples} AS n_samples, s.mean_abundance, s.max_abundance,
               {family_cols},
               c.EggNOG_Desc AS eggnog_desc,
               c."top hit" AS top_hit, c."top hit pct ID" AS top_hit_pct_id,
               c."top hit score" AS top_hit_score, c."top hit DB" AS top_hit_db
        FROM {src['cluster_reps']} c
        JOIN {rel.table('rep_lookup')} l ON l.rep = c.Gene_id
        LEFT JOIN stats s ON s.rep_id = l.rep_id
        """,
        "rep_id",
    )


def build_families(con, rel: Release) -> None:
    """
    Write `rep_families(family, source, rep_id)` and `contig_families(family, source, contig_id)`.

    rep_families unnests the family list columns of `reps`; `source` is the
    FAMILY_SOURCES name (kegg, pfam, ...). contig_families lists each contig once
    per family carried by any of its genes. Both are sorted by family, so
    "contigs with function A AND B" reads two small ranges and intersects them.

    contig_families joins ~490M genes to their reps' families and removes
    duplicates. Done on the family names, that needed ~16 GB of memory on the
    full data; so each (family, source) gets an integer id first, the
    de-duplication runs on (id, contig_id) integers into a staging file, and
    only the final sorted write turns the ids back into names (less than half
    the memory). Sorted by family, source, contig_id: the
    app looks up (source, family) pairs, and a few names (e.g. GH3) occur
    under two sources.
    """
    unions = " UNION ALL ".join(
        f"SELECT unnest({name}) AS family, '{name}' AS source, rep_id "
        f"FROM {rel.table('reps')} WHERE {name} IS NOT NULL"
        for name in FAMILY_SOURCES
    )
    rel.write(con, "rep_families", unions, "family, rep_id")
    con.execute(
        "CREATE OR REPLACE TEMP TABLE family_ids AS SELECT "
        "row_number() OVER (ORDER BY family, source)::INTEGER AS family_id, family, source "
        f"FROM (SELECT DISTINCT family, source FROM {rel.table('rep_families')})")
    pairs = rel.folder / "_contig_family_ids.parquet"
    con.execute(
        "COPY (SELECT DISTINCT x.family_id, g.contig_id "
        f"FROM {rel.table('genes_by_rep')} g JOIN "
        f"(SELECT r.rep_id, i.family_id FROM {rel.table('rep_families')} r "
        "JOIN family_ids i USING (family, source)) x USING (rep_id)) "
        f"TO '{pairs}' ({PARQUET_OPTIONS.format(row_group_size=ROW_GROUP_SIZE)})")
    rel.write(
        con, "contig_families",
        f"SELECT i.family, i.source, p.contig_id FROM read_parquet('{pairs}') p "
        "JOIN family_ids i USING (family_id)",
        "family, source, contig_id",
    )
    pairs.unlink()


def build_taxa(con, rel: Release) -> None:
    """
    Write `taxa`: one row per release taxon (see assign_taxa), with its taxonomy,
    lineage string and its reps' rep_id range.

    Columns: taxon_id, taxonomy, source_taxon_id (the "index" in mgc.taxa), the
    seven ranks, lineage, rep_id_min, rep_id_max, n_reps.

    lineage is "d__X; p__Y; ..." with empty ranks left out (the format the old
    app displayed). rep_id_min / rep_id_max / n_reps cover reps assigned to
    exactly this taxon; they are NULL / 0 for taxa with no reps. To get a whole
    subtree (e.g. every rep in a genus, at any species), take the min and max
    over the matching taxa in one taxonomy: lineage order makes that range
    contiguous.
    """
    lineage = ", ".join(
        f"CASE WHEN k.{q(rank)} IS NOT NULL THEN '{RANK_ABBREVIATIONS[rank]}__' || k.{q(rank)} END"
        for rank in TAXON_RANKS
    )
    ranks = ", ".join(f"k.{q(rank)}" for rank in TAXON_RANKS)
    rel.write(
        con, "taxa",
        f"""
        WITH ranges AS (
            SELECT taxon_id, min(rep_id) AS rep_id_min, max(rep_id) AS rep_id_max,
                   count(*)::INTEGER AS n_reps
            FROM {rel.table('rep_lookup')} WHERE taxon_id IS NOT NULL GROUP BY taxon_id
        )
        SELECT k.taxon_id, k.taxonomy, k.source_taxon_id, {ranks},
               concat_ws('; ', {lineage}) AS lineage,
               r.rep_id_min, r.rep_id_max, coalesce(r.n_reps, 0) AS n_reps
        FROM taxon_keys k LEFT JOIN ranges r USING (taxon_id)
        """,
        "taxon_id",
    )


def build_kegg(con, rel: Release, kegg: dict) -> None:
    """
    Write kegg_ko(ko, symbol, definition), kegg_pathway(pathway, name) and
    kegg_ko_pathway(ko, pathway) from kegg_metadata.yaml.

    The YAML has four mappings: ko_defs (KO -> definition), ko_names
    (KO -> gene symbols), ko_pathways (KO -> list of pathways, which may repeat)
    and pathway_names (pathway -> name). Repeated KO->pathway links are dropped.
    """
    defs, names = kegg.get("ko_defs", {}), kegg.get("ko_names", {})
    kos = sorted(set(defs) | set(names))
    con.execute(
        "CREATE TEMP TABLE kegg_ko AS SELECT unnest($1::VARCHAR[]) AS ko, "
        "unnest($2::VARCHAR[]) AS symbol, unnest($3::VARCHAR[]) AS definition",
        [kos, [names.get(k) for k in kos], [defs.get(k) for k in kos]],
    )
    pathways = kegg.get("pathway_names", {})
    con.execute(
        "CREATE TEMP TABLE kegg_pathway AS SELECT unnest($1::VARCHAR[]) AS pathway, "
        "unnest($2::VARCHAR[]) AS name",
        [list(pathways), list(pathways.values())],
    )
    links = sorted({(ko, p) for ko, ps in kegg.get("ko_pathways", {}).items() for p in (ps or [])})
    con.execute(
        "CREATE TEMP TABLE kegg_ko_pathway AS SELECT unnest($1::VARCHAR[]) AS ko, "
        "unnest($2::VARCHAR[]) AS pathway",
        [[ko for ko, _ in links], [p for _, p in links]],
    )
    rel.write(con, "kegg_ko", "SELECT * FROM kegg_ko", "ko")
    rel.write(con, "kegg_pathway", "SELECT * FROM kegg_pathway", "pathway")
    rel.write(con, "kegg_ko_pathway", "SELECT * FROM kegg_ko_pathway", "ko, pathway")


# ---- checks and manifest ----------------------------------------------------

def run_checks(con, src: dict, rel: Release, sources: dict,
               abundances: bool = True) -> tuple[dict, dict]:
    """
    Run consistency checks on the written release.

    Returns two dicts of counts:
      errors  - should be 0; non-zero means the release is inconsistent and
                something in the source data or this script needs fixing.
      notes   - facts about the source data that the app has to cope with
                (e.g. reps without a taxon); any value is acceptable.

    `sources` is source_stats(): source row counts, so the checks needn't
    count (or unpivot) the source abundances again. Without abundances the
    checks and notes about them are left out.
    """
    t = rel.table
    gene_no_text = GENE_TO_NUMBER.format("Gene")
    errors_sql = {
        # every source gene made it into genes_by_contig (i.e. its contig exists)
        "genes_dropped_no_contig":
            f"SELECT {sources['genes']['rows']} - (SELECT count(*) FROM {t('genes_by_contig')})",
        # gene id = contig || '_' || gene_no must hold (no leading zeros etc.)
        "gene_ids_not_reconstructable":
            f"SELECT count(*) FROM {src['genes']} "
            f"WHERE {gene_no_text} <> CAST(TRY_CAST({gene_no_text} AS INTEGER) AS VARCHAR) "
            f"OR {gene_no_text} = ''",
        "genes_with_unknown_rep":
            f"SELECT count(*) FROM {src['genes']} g ANTI JOIN {t('rep_lookup')} r ON r.rep = g.Cluster_rep "
            "WHERE g.Cluster_rep IS NOT NULL",
        # ids must be unique (duplicates multiply every join on them)
        "duplicate_rep_ids":
            f"SELECT count(*) - count(DISTINCT rep) FROM {t('rep_lookup')}",
        "duplicate_contig_ids":
            f"SELECT count(*) - count(DISTINCT contig) FROM {t('contigs')}",
        "duplicate_gene_ids":
            f"SELECT count(*) - count(DISTINCT Gene) FROM {src['genes']}",
        "contigs_without_sample":
            f"SELECT count(*) FROM {t('contigs')} WHERE sample_id IS NULL",
        # a source Taxon_id that is missing from mgc.taxa (the rep loses its taxon)
        "reps_with_unknown_taxon":
            f"SELECT count(*) FROM {src['cluster_reps']} r ANTI JOIN {src['taxa']} x "
            "ON x.\"index\" = r.Taxon_id WHERE r.Taxon_id IS NOT NULL",
        # every rep with a source taxon must have found its release taxon
        "reps_without_release_taxon":
            f"SELECT (SELECT count(*) FROM {src['cluster_reps']} r SEMI JOIN {src['taxa']} x "
            f"ON x.\"index\" = r.Taxon_id) - (SELECT count(taxon_id) FROM {t('reps')})",
        # lineage ordering must give each taxon a contiguous rep_id range
        "taxa_with_noncontiguous_reps":
            f"SELECT count(*) FROM {t('taxa')} WHERE n_reps > 0 AND n_reps <> rep_id_max - rep_id_min + 1",
        "rep_gene_count_mismatch":
            f"SELECT count(*) FROM {t('reps')} r LEFT JOIN "
            f"(SELECT rep_id, count(*) AS n FROM {t('genes_by_rep')} GROUP BY rep_id) g USING (rep_id) "
            "WHERE r.gene_count IS DISTINCT FROM coalesce(g.n, 0)",
    }
    notes_sql = {
        "reps_without_taxon": f"SELECT count(*) FROM {t('reps')} WHERE taxon_id IS NULL",
        "kegg_kos_without_metadata":
            f"SELECT count(DISTINCT family) FROM {t('rep_families')} f ANTI JOIN {t('kegg_ko')} k "
            "ON k.ko = f.family WHERE f.source = 'kegg'",
    }
    known_taxonomies = ", ".join(
        f"'{x}'" for x in [PROKARYOTE_TAXONOMY, *TAXONOMY_BY_DB.values()]
    )
    notes_sql.update({
        # unused non-prokaryote taxa: no rep to infer a taxonomy from
        "taxa_without_taxonomy": f"SELECT count(*) FROM {t('taxa')} WHERE taxonomy IS NULL",
        # source taxa split into one release taxon per taxonomy
        "source_taxa_in_several_taxonomies":
            f"SELECT count(*) FROM (SELECT source_taxon_id FROM {t('taxa')} "
            "GROUP BY 1 HAVING count(*) > 1)",
        # taxa from a `top hit DB` missing from TAXONOMY_BY_DB
        "taxa_from_unlisted_databases":
            f"SELECT count(*) FROM {t('taxa')} WHERE taxonomy NOT IN ({known_taxonomies})",
    })
    # Names used at a rank under more than one parent within one taxonomy (e.g.
    # the same genus name in two families), ignoring placeholder names and taxa
    # without a taxonomy (unused taxa from several sources). Should be rare;
    # taxon filters by name must then pick the right lineage.
    for i, rank in enumerate(TAXON_RANKS[1:], start=1):
        parent = ", ".join(q(r) for r in TAXON_RANKS[:i])
        notes_sql[f"{rank}_names_with_several_parents"] = (
            f"SELECT count(*) FROM (SELECT taxonomy, {q(rank)} FROM {t('taxa')} "
            f"WHERE {q(rank)} IS NOT NULL AND taxonomy IS NOT NULL "
            f"AND NOT regexp_matches(lower({q(rank)}), '{PLACEHOLDER_NAME_REGEX}') "
            f"GROUP BY taxonomy, {q(rank)} HAVING count(DISTINCT ({parent})) > 1)"
        )
    for name in FAMILY_SOURCES:
        notes_sql[f"distinct_{name}_families"] = (
            f"SELECT count(DISTINCT family) FROM {t('rep_families')} WHERE source = '{name}'"
        )

    if abundances:
        errors_sql.update({
            "abundance_rows_dropped":
                f"SELECT {sources['abundances']['rows']} - (SELECT count(*) FROM {t('abundance_by_rep')})",
            # abundance_rank must run 1..n within each sample, and n = samples.n_clusters
            "sample_ranks_not_1_to_n":
                f"SELECT count(*) FROM (SELECT sample_id, count(*) AS n, min(abundance_rank) AS lo, "
                f"max(abundance_rank) AS hi FROM {t('abundance_by_sample')} GROUP BY sample_id) a "
                f"FULL JOIN {t('samples')} s USING (sample_id) "
                "WHERE coalesce(a.n, 0) <> s.n_clusters OR (a.n > 0 AND (a.lo <> 1 OR a.hi <> a.n))",
        })
        notes_sql.update({
            "reps_without_abundance": f"SELECT count(*) FROM {t('reps')} WHERE n_samples = 0",
            "samples_without_abundance":
                f"SELECT count(*) FROM {t('samples')} s ANTI JOIN "
                f"(SELECT DISTINCT sample_id FROM {t('abundance_by_sample')}) a USING (sample_id)",
        })
    errors = {name: scalar(con, sql) for name, sql in errors_sql.items()}
    notes = {name: scalar(con, sql) for name, sql in notes_sql.items()}
    print("Checks (should all be 0):")
    for name, n in errors.items():
        print(f"  {name:36s} {n:>12,}")
    print("Notes about the data:")
    for name, n in notes.items():
        print(f"  {name:36s} {n:>12,}")
    return errors, notes


def find_sources(src_dir: Path, abundances: bool = True) -> dict[str, list[Path]]:
    """
    Find each source table's files under src_dir (searching subfolders too):
    the single file (SOURCE_FILES) or, for the tables the Dataverse download
    splits, its pieces (SPLIT_SOURCE_FILES). Exactly one of the two must exist.
    With abundances=False the abundance files are neither needed nor returned.
    """
    files = {}
    for name, single in SOURCE_FILES.items():
        if name == "abundances" and not abundances:
            continue
        whole = sorted(src_dir.rglob(single))
        split = sorted(src_dir.rglob(SPLIT_SOURCE_FILES[name])) if name in SPLIT_SOURCE_FILES else []
        if whole and split:
            raise SystemExit(f"{src_dir} has both {single} and split {name} files; keep one set")
        if len(whole) > 1:
            raise SystemExit(f"{src_dir} has several {single}: {', '.join(map(str, whole))}")
        if not whole and not split:
            raise SystemExit(f"no {single} under {src_dir}"
                             + (f" (nor {SPLIT_SOURCE_FILES[name]})" if name in SPLIT_SOURCE_FILES else "")
                             + ("; to build a release without abundances, add --no-abundances"
                                if name == "abundances" else ""))
        files[name] = whole or split
    return files


def sql_list(paths: list[Path]) -> str:
    """A DuckDB list literal of file paths."""
    return "[" + ", ".join("'" + str(p).replace("'", "''") + "'" for p in paths) + "]"


def wide_abundance_samples(con, paths: list[Path]) -> dict[Path, list[str]]:
    """Sample columns of each wide abundance file; a sample may be in only one file."""
    samples, seen = {}, {}
    for path in paths:
        cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({sql_list([path])})").fetchall()]
        if "Gene_id" not in cols:
            raise SystemExit(f"{path} has no Gene_id column")
        samples[path] = [c for c in cols if c != "Gene_id"]
        for sample in samples[path]:
            if sample in seen:
                raise SystemExit(f"sample {sample} is in both {seen[sample]} and {path}")
            seen[sample] = path
    return samples


def source_exprs(con, files: dict[str, list[Path]]) -> tuple[dict[str, str], list[str]]:
    """
    SQL for each source table, used as `FROM {src[name]}`, and, for wide
    abundance files, one query per file. Wide files are unpivoted to the long
    form (Gene_id, Sample, abundance), dropping NULLs, so the rest of the build
    doesn't care which download it came from. build_abundance reads them one
    file at a time (unpivoting all at once ran out of memory).
    """
    src = {name: f"read_parquet({sql_list(paths)})" for name, paths in files.items()}
    if "abundances" in files and files["abundances"][0].name != SOURCE_FILES["abundances"]:
        parts = [
            f"SELECT Gene_id, Sample, abundance FROM (UNPIVOT (SELECT * FROM read_parquet({sql_list([path])})) "
            f"ON {', '.join(q(c) for c in cols)} INTO NAME Sample VALUE abundance)"
            for path, cols in wide_abundance_samples(con, files["abundances"]).items() if cols
        ]
        src["abundances"] = "(" + " UNION ALL ".join(parts) + ")"
        return src, parts
    return src, []


def source_stats(con, files: dict[str, list[Path]], src: dict) -> dict:
    """
    Files and row counts of each source table, from Parquet metadata, so cheap.
    For wide abundance files the rows are the non-NULL sample values, from the
    column statistics (or counted, if a file has no null counts).
    """
    stats = {}
    for name, paths in files.items():
        listed = sql_list(paths)
        rows = None
        if name == "abundances" and paths[0].name != SOURCE_FILES["abundances"]:
            rows = scalar(con, f"SELECT CASE WHEN count(stats_null_count) = count(*) "
                               f"THEN sum(row_group_num_rows - stats_null_count) END "
                               f"FROM parquet_metadata({listed}) WHERE path_in_schema <> 'Gene_id'")
        if rows is None:
            rows = scalar(con, f"SELECT count(*) FROM {src[name]}")
        stats[name] = {"files": [str(p.resolve()) for p in paths], "rows": int(rows)}
    return stats


# ---- driver ----------------------------------------------------------------

# Version of the release's layout: its tables, columns and sort orders as the
# web app reads them. Bump it when a change here would break an app that
# expects the old layout (a new or renamed table or column the app relies on),
# and set genes/duck.py's MIN/MAX_RELEASE_LAYOUT to match. Not the data version
# (--version), which changes only when the scientific content does.
# Layout 2: the abundance tables are optional (manifest "abundances"; without
# them reps' abundance statistics are NULL and samples has no n_clusters).
RELEASE_LAYOUT = 2
REPO = Path(__file__).resolve().parent.parent


def app_provenance() -> dict:
    """The app version (VERSION file) and git commit of the code doing the build."""
    info = {"app_version": (REPO / "VERSION").read_text().strip()}
    try:
        def git(*cmd):
            return subprocess.run(["git", *cmd], cwd=REPO, capture_output=True, text=True,
                                  check=True).stdout.strip()
        commit = git("rev-parse", "--short", "HEAD")
        info["git_commit"] = commit + ("-dirty" if git("status", "--porcelain", "--untracked-files=no") else "")
    except (OSError, subprocess.CalledProcessError):
        info["git_commit"] = None
    return info


def build(con, args) -> None:
    """
    Build the release into <out>.partial, check it, write manifest.json, then
    rename it to <out>. Refuses to replace an existing <out> unless --overwrite.
    """
    out = Path(args.out)
    if out.exists() and not args.overwrite:
        raise SystemExit(f"{out} already exists; releases are immutable (use --overwrite to replace it)")
    partial = out.with_name(out.name + ".partial")
    if partial.exists():
        shutil.rmtree(partial)  # left over from a failed build
    partial.mkdir(parents=True)

    t0 = time.time()
    abundances = not args.no_abundances
    files = find_sources(Path(args.src), abundances)
    src, wide_parts = source_exprs(con, files)
    sources = source_stats(con, files, src)
    for name, info in sources.items():
        print(f"  source {name:13s} {len(info['files']):3d} file(s) {info['rows']:>15,} rows")
    rel = Release(partial)
    define_macros(con)

    print("Loading metadata YAML ...")
    sample_meta = load_yaml(SAMPLE_METADATA_YAML)
    kegg = load_yaml(KEGG_METADATA_YAML)

    print(f"Writing release {args.version} to {partial}/ ...")
    warnings = build_samples(con, src, rel, sample_meta)
    assign_taxa(con, src)
    assign_rep_ids(con, src, rel)
    build_contigs(con, src, rel)
    build_genes(con, src, rel)
    if abundances:
        build_abundance(con, src, rel, wide_parts)
        add_sample_counts(con, rel, sample_meta)
    else:
        print("  no abundances (--no-abundances): abundance tables and statistics left out")
    build_reps(con, src, rel, abundances)
    build_families(con, rel)
    build_taxa(con, rel)
    build_kegg(con, rel, kegg)

    errors, notes = run_checks(con, src, rel, sources, abundances)
    for w in warnings:
        print(f"WARNING: {w}")

    manifest = {
        "version": args.version,
        "layout": RELEASE_LAYOUT,
        "abundances": abundances,
        **app_provenance(),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "build_seconds": round(time.time() - t0),
        "duckdb_version": duckdb.__version__,
        "sources": sources,
        "family_sources": FAMILY_SOURCES,
        "tables": rel.stats,
        "checks": errors,
        "notes": notes,
        "warnings": warnings,
    }
    (partial / "manifest.json").write_text(json.dumps(manifest, indent=2))

    if out.exists():
        shutil.rmtree(out)
    partial.rename(out)
    total = sum(s["mb"] for s in rel.stats.values())
    print(f"Done: release {args.version} at {out} ({total:,.0f} MB, {time.time() - t0:.0f}s)")
    if any(errors.values()):
        print("WARNING: some checks are non-zero; see above and manifest.json.")


def available_cpus() -> int:
    """
    Return the number of CPUs this process is allowed to use.

    os.cpu_count() reports every core on the machine, even when a scheduler or
    `taskset` has restricted the process to a few of them. Use the restricted
    count where Python can see it:
      * os.process_cpu_count() (Python 3.13+), which honours the CPU affinity mask;
      * os.sched_getaffinity(0) on Linux with older Pythons (e.g. Slurm, taskset);
      * os.cpu_count() otherwise (macOS has no affinity masks).
    None of these see container CPU quotas (docker --cpus); use --threads there.
    """
    if hasattr(os, "process_cpu_count"):
        n = os.process_cpu_count()
    elif hasattr(os, "sched_getaffinity"):
        n = len(os.sched_getaffinity(0))
    else:
        n = os.cpu_count()
    return n or 1


def parse_args() -> argparse.Namespace:
    """Define and parse the command-line options."""
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--src", required=True, help="folder holding the mgc.*.parquet files")
    ap.add_argument("--version", required=True, help="release version label, e.g. 3.1 or test")
    ap.add_argument("--out", required=True, help="release folder to create")
    ap.add_argument("--overwrite", action="store_true", help="replace --out if it already exists")
    ap.add_argument("--no-abundances", action="store_true",
                    help="build without the abundance files (much smaller and faster; no "
                         "abundance export, statistics or per-sample cluster lists)")
    ap.add_argument("--memory-limit", default="16GB", help="DuckDB memory limit (default 16GB)")
    ap.add_argument("--threads", type=int, default=None,
                    help=f"DuckDB threads (default: CPUs available to this process, "
                         f"at most {MAX_DEFAULT_THREADS})")
    ap.add_argument("--temp-dir", default=None,
                    help="DuckDB spill directory; needs lots of free space for the full data")
    return ap.parse_args()


def main() -> None:
    """Configure an in-memory DuckDB connection and build the release."""
    args = parse_args()
    threads = args.threads or min(available_cpus(), MAX_DEFAULT_THREADS)
    print(f"Using {threads} DuckDB threads, memory limit {args.memory_limit}")
    con = duckdb.connect()
    con.execute(f"SET memory_limit = '{args.memory_limit}'")
    con.execute(f"SET threads = {threads}")
    if args.temp_dir:
        con.execute(f"SET temp_directory = '{args.temp_dir}'")
    # Every output is sorted explicitly, so DuckDB need not preserve input order.
    con.execute("SET preserve_insertion_order = false")
    build(con, args)


if __name__ == "__main__":
    main()
