"""Queries for the detail pages: one gene cluster, one contig, one sample.

Every lookup is by integer id on a table sorted by that id (see CLAUDE.md,
"Serving layout"), so each reads only a row group or two:

- cluster:  ``reps`` (rep_id), members from ``genes_by_rep`` (rep_id, contig_id)
- contig:   ``contigs`` (contig_id), genes from ``genes_by_contig`` (contig_id, start)
- sample:   ``samples`` + ``sample_columns``, clusters from ``abundance_by_sample``
            (sample_id, abundance desc)

Contig and sample fields for a page of cluster members, and cluster
annotations for a contig's genes or a sample's clusters, are looked up for the
rows shown only (``rep_rows``, ``_member_context``).
"""
from __future__ import annotations

import datetime
from functools import lru_cache
from typing import Any

from . import duck
from .duck_table import DuckTableData
from .rep_search import REP_COLUMNS, enrich_reps, rep_rows


def _in_list(values) -> tuple[str, list]:
    ids = sorted({int(v) for v in values if v is not None})
    return ", ".join("?" * len(ids)), ids


def gene_id(contig: str, gene_no: int) -> str:
    """Gene ids aren't stored: gene id = contig || '_' || gene_no."""
    return f"{contig}_{gene_no}"


# --- gene cluster -------------------------------------------------------------

def rep_detail(rep_id: int) -> dict[str, Any] | None:
    """The cluster rep's row with lineage, KOs and pathways (see enrich_reps)."""
    rows = duck.query(f"SELECT {REP_COLUMNS} FROM reps r WHERE r.rep_id = ?", [rep_id])
    return enrich_reps(rows)[0] if rows else None


def _member_context(rows: list[dict], rep: str) -> list[dict]:
    """Add contig and sample fields to a page of cluster members."""
    marks, ids = _in_list(r["contig_id"] for r in rows)
    contigs = {}
    if ids:
        contigs = {c["contig_id"]: c for c in duck.query(
            "SELECT c.contig_id, c.contig, c.length, c.gc_pct, c.gene_count, "
            "s.sample FROM contigs c JOIN samples s USING (sample_id) "
            f"WHERE c.contig_id IN ({marks})", ids)}
    for row in rows:
        contig = contigs.get(row["contig_id"], {})
        row["contig"] = contig.get("contig")
        row["sample"] = contig.get("sample")
        row["contig_length"] = contig.get("length")
        row["contig_gc_pct"] = contig.get("gc_pct")
        row["contig_gene_count"] = contig.get("gene_count")
        row["gene"] = gene_id(row["contig"], row["gene_no"]) if row["contig"] else None
        row["gene_length"] = abs(row["end"] - row["start"]) + 1
        row["is_rep"] = row["gene"] == rep
    return rows


def rep_members_data(rep_id: int, rep: str) -> DuckTableData:
    """The cluster's member genes in stored order (contig, gene number)."""
    return DuckTableData(
        from_sql="FROM genes_by_rep g WHERE g.rep_id = ?",
        columns='g.contig_id, g.gene_no, g.start, g."end", g.fwd_strand, g.gc_pct',
        params=[rep_id],
        default_order="g.contig_id, g.gene_no",
        enrich=lambda rows: _member_context(rows, rep),
    )


MEMBER_EXPORT_COLUMNS = [
    ("gene", "c.contig || '_' || g.gene_no"), ("sample", "s.sample"), ("contig", "c.contig"),
    ("start", "g.start"), ("end", 'g."end"'),
    ("strand", "CASE WHEN g.fwd_strand THEN '+' ELSE '-' END"),
    ("gene_length", 'abs(g."end"::BIGINT - g.start::BIGINT) + 1'), ("gc_pct", "g.gc_pct"),
    ("contig_length", "c.length"), ("contig_gc_pct", "c.gc_pct"),
    ("contig_gene_count", "c.gene_count"),
]


def member_export_rows(rep_id: int) -> tuple[list[str], list[tuple]]:
    """All members of a cluster with their contig and sample, for a CSV download."""
    select = ", ".join(f"{expr} AS {name}" for name, expr in MEMBER_EXPORT_COLUMNS)
    return duck.query_rows(
        f"SELECT {select} FROM genes_by_rep g "
        "JOIN contigs c ON c.contig_id = g.contig_id "
        "JOIN samples s ON s.sample_id = c.sample_id "
        "WHERE g.rep_id = ? ORDER BY g.contig_id, g.gene_no", [rep_id])


# --- contig -------------------------------------------------------------------

def contig_detail(contig_id: int) -> dict[str, Any] | None:
    rows = duck.query(
        "SELECT c.contig_id, c.contig, c.length, c.gene_count, c.gc_pct, c.coverage, "
        "c.coverage_per_bn_reads, s.sample, s.cruise, s.depth, s.collection_date, "
        "s.filter_size_um FROM contigs c JOIN samples s USING (sample_id) "
        "WHERE c.contig_id = ?", [contig_id])
    return rows[0] if rows else None


def contig_genes(contig_id: int, contig: str) -> list[dict]:
    """All genes on the contig in start order, each with its cluster's annotations.

    Contigs carry at most a few thousand genes and the gene map needs all of
    them, so this returns a list (the table pages and sorts it in memory).
    """
    genes = duck.query(
        'SELECT gene_no, start, "end", fwd_strand, gc_pct, rep_id FROM genes_by_contig '
        "WHERE contig_id = ? ORDER BY start, gene_no", [contig_id])
    reps = rep_rows(g["rep_id"] for g in genes)
    for gene in genes:
        rep = reps.get(gene["rep_id"], {})
        gene["gene"] = gene_id(contig, gene["gene_no"])
        for field in ("rep", "gene_count", "n_samples", "eggnog_desc", "taxonomy"):
            gene[field] = rep.get(field)
        for field in ("eggnog_og", "pfam", "kos", "pathways", "lineage", "kegg"):
            gene[field] = rep.get(field) or []
        gene["is_rep"] = gene["gene"] == gene["rep"]
    return genes


CONTIG_GENE_EXPORT_COLUMNS = ["gene", "gene_no", "start", "end", "strand", "gc_pct", "rep",
                              "gene_count", "n_samples", "eggnog_og", "eggnog_desc", "kegg",
                              "pfam", "lineage"]


def contig_gene_export_rows(genes: list[dict]) -> tuple[list[str], list[tuple]]:
    def cell(gene, name):
        if name == "strand":
            return "+" if gene["fwd_strand"] else "-"
        if name == "lineage":
            return "; ".join(n for _rank, n in gene["lineage"])
        value = gene[name]
        return ";".join(value) if isinstance(value, list) else value
    return CONTIG_GENE_EXPORT_COLUMNS, [
        tuple(cell(g, n) for n in CONTIG_GENE_EXPORT_COLUMNS) for g in genes]


# --- sample -------------------------------------------------------------------

def format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return f"{value:,}"
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return str(value)


def sample_detail(sample_id: int) -> dict[str, Any] | None:
    """The sample row plus ``metadata``: its non-empty values with labels and units."""
    rows = duck.query("SELECT * FROM samples WHERE sample_id = ?", [sample_id])
    if not rows:
        return None
    sample = rows[0]
    metadata = []
    for col in duck.query("SELECT column_name, display_name, units, description "
                          "FROM sample_columns ORDER BY position"):
        value = sample.get(col["column_name"])
        if value is None or value == "":
            continue
        metadata.append({"column": col["column_name"], "label": col["display_name"],
                         "units": col["units"] or "", "description": col["description"] or "",
                         "value": format_value(value)})
    sample["metadata"] = metadata
    return sample


def _add_reps(rows: list[dict]) -> list[dict]:
    reps = rep_rows(r["rep_id"] for r in rows)
    for row in rows:
        rep = reps.get(row["rep_id"], {})
        for field in ("rep", "gene_count", "n_samples", "eggnog_desc"):
            row[field] = rep.get(field)
        for field in ("eggnog_og", "kos", "lineage"):
            row[field] = rep.get(field) or []
    return rows


@lru_cache(maxsize=None)
def sample_rows(sample_id: int) -> tuple[int, int]:
    """(first file row, row count) of a sample in abundance_by_sample, per process.

    The file is sorted by sample, so a sample's rows are one contiguous run.
    Finding it reads every row of the sample (up to ~18M on the full release,
    ~1.7 s), so it's done once; the release is read-only.
    """
    first, last, count = duck.query_rows(
        "SELECT min(file_row_number), max(file_row_number), count(*) "
        "FROM abundance_by_sample_rows WHERE sample_id = ?", [sample_id])[1][0]
    if count and last - first + 1 != count:
        raise RuntimeError(f"abundance_by_sample rows for sample_id {sample_id} "
                           "are not contiguous; was the release sorted by sample?")
    return (int(first or 0), int(count))


duck.on_reset(sample_rows.cache_clear)


class SampleRepsData(DuckTableData):
    """A sample's clusters. In the stored order (abundance desc, rep_id) a page
    is a row-number range of the sample's run in the file, so it reads only the
    row groups holding those rows. Sorting by abundance ascending falls back to
    an ORDER BY over all the sample's rows (~2 s for the largest sample)."""

    def __init__(self, sample_id: int):
        self.first_row, count = sample_rows(sample_id)
        super().__init__(
            from_sql="FROM abundance_by_sample a WHERE a.sample_id = ?",
            columns="a.rep_id, a.abundance",
            params=[sample_id],
            orderable={"abundance": "a.abundance"},
            default_order="a.abundance DESC",
            tiebreak="a.rep_id",
            enrich=_add_reps,
            count=count,
        )

    def page_sql(self) -> str:
        if self._order_sql:
            return super().page_sql()
        return ("SELECT a.rep_id, a.abundance FROM abundance_by_sample_rows a "
                "WHERE a.file_row_number BETWEEN ? AND ? ORDER BY a.file_row_number")

    def fetch(self, offset: int, limit: int) -> list[dict]:
        if self._order_sql:
            return super().fetch(offset, limit)
        limit = min(int(limit), len(self) - int(offset))
        if self.empty or limit <= 0:
            return []
        lo = self.first_row + int(offset)
        rows = duck.query(self.page_sql(), [lo, lo + limit - 1])
        return self.enrich(rows) if self.enrich else rows


def sample_reps_data(sample_id: int) -> SampleRepsData:
    """The clusters found in a sample, most abundant first (the stored order)."""
    return SampleRepsData(sample_id)
