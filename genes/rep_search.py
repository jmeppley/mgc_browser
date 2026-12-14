"""Search for cluster reps by function, taxonomy and abundance.

``RepSearchForm`` reads the GET parameters; ``build_rep_filter`` turns the
cleaned values into a SQL WHERE clause over ``reps r`` with bound parameters;
``rep_table_data`` wraps that in a DuckTableData for the reps table.

The GET parameter names are the ones the old (ORM) page used, e.g.
``egg_og__iexact`` or ``taxon__tax_genus__iexact``, so existing links and
bookmarks keep working.

How each filter uses the release layout (see docs/architecture.md, "Serving layout"):

- Function families: ``rep_families`` is sorted by family, so an exact match
  on the stored id reads only the row groups holding that family.
- Taxon: one box (``taxon``) matches a name at any rank: exactly (ignoring
  case) if some taxon has that name, else as a substring (GTDB names carry
  suffixes, e.g. "Prochlorococcus" -> "Prochlorococcus_A"). The old per-rank
  fields (``taxon__tax_<rank>__iexact|icontains``, used by lineage links) still
  work and are shown only when a URL sets them. All are matched on the small
  ``taxa`` table first. A taxon's reps are a
  contiguous rep_id range (``rep_id_min``..``rep_id_max``) and ``reps`` is
  sorted by rep_id, so a few ``BETWEEN`` ranges skip most of the file.
- KEGG pathway: the reps with any of the pathway's KOs (``kegg_ko_pathway``),
  matched on ``rep_families`` like a KO.
- Description and abundance thresholds: plain conditions on ``reps``.
"""
from __future__ import annotations

import re
from typing import Any

from crispy_forms.helper import FormHelper
from crispy_forms.layout import Div, Layout, Submit
from django import forms
from django.utils.html import format_html

from . import duck
from .duck_table import DuckTableData
from .units import ABUNDANCE_HELP

RANKS = ["domain", "phylum", "class", "order", "family", "genus", "species"]
# quoted, because "order" is an SQL keyword
RANK_COLUMNS = ", ".join(f'"{rank}"' for rank in RANKS)

# GET name -> rep_families.source (exact match on the family id)
FAMILY_FILTERS = {
    "egg_og__iexact": ("eggnog_og", "EggNOG OG"),
    "kegg_ko_set__ko__iexact": ("kegg", "KEGG KO"),
    "pfam__iexact": ("pfam", "Pfam"),
    "tigrfam__iexact": ("tigrfam", "TIGRFAM"),
    "cazy__iexact": ("cazy", "CAZy"),
}
# Pfam ids are mixed-case names (e.g. "Pribosyltran"); if the exact match finds
# nothing, these sources fall back to a case-insensitive match.
CASE_INSENSITIVE_FALLBACK = {"pfam"}

# Same prefix rule as the release build (FAMILY_PREFIX_REGEX): "ko:K00001" -> "K00001"
FAMILY_PREFIX = re.compile(r"^[A-Za-z]+:")

# Up to this many rep_id ranges are ORed as BETWEENs; more use a taxon_id join.
MAX_RANGES = 100

ABUNDANCE_FILTERS = {
    "min_samples": "r.n_samples >= ?",
    "min_mean_abundance": "r.mean_abundance >= ?",
    "min_max_abundance": "r.max_abundance >= ?",
}


def info_label(label: str, explanation: str) -> str:
    """A field label with an info icon whose tooltip gives the explanation
    (instead of help text under the field, which is hard to read on grey)."""
    return format_html('{} <span class="glyphicon glyphicon-info-sign info_icon" tabindex="0" '
                       'title="{}" aria-label="{}"></span>', label, explanation, explanation)


def taxon_field(rank: str, lookup: str) -> str:
    return f"taxon__tax_{rank}__{lookup}"


class RepSearchForm(forms.Form):
    """The search form; every field is optional and all filters are ANDed."""

    egg_og__iexact = forms.CharField(label="EggNOG OG", required=False)
    egg_desc__icontains = forms.CharField(label="EggNOG description contains", required=False)
    kegg_ko_set__ko__iexact = forms.CharField(label="KEGG KO", required=False)
    pfam__iexact = forms.CharField(label="Pfam", required=False)
    tigrfam__iexact = forms.CharField(label="TIGRFAM", required=False)
    cazy__iexact = forms.CharField(label="CAZy", required=False)
    kegg_pathway__iexact = forms.CharField(label="KEGG pathway", required=False)
    taxon = forms.CharField(
        label=info_label("Taxon (any rank)",
                         "A taxon name at any rank, ignoring case. If no taxon has exactly "
                         "this name, matches names containing it (e.g. GTDB's suffixed "
                         "names like Prochlorococcus_A)."),
        required=False)

    min_samples = forms.IntegerField(label="Min. samples", required=False, min_value=0)
    min_mean_abundance = forms.FloatField(
        label=info_label("Min. mean abundance", ABUNDANCE_HELP["mean"]), required=False,
        min_value=0)
    min_max_abundance = forms.FloatField(
        label=info_label("Min. max abundance", ABUNDANCE_HELP["max"]), required=False,
        min_value=0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        abundances = duck.has_abundance()
        if not abundances:  # release built with --no-abundances
            for name in ABUNDANCE_FILTERS:
                del self.fields[name]
        # Taxon ranks: an exact and a "contains" field per rank, accepted from
        # URLs (lineage links, the old page). The "taxon" box replaces them in
        # the form; an exact rank field is shown only when the URL sets it.
        for rank in RANKS:
            name = taxon_field(rank, "iexact")
            self.fields[name] = forms.CharField(
                label=rank.capitalize(), required=False,
                widget=forms.TextInput if self.data.get(name) else forms.HiddenInput)
            self.fields[taxon_field(rank, "icontains")] = forms.CharField(
                label=f"{rank.capitalize()} contains", required=False,
                widget=forms.HiddenInput)
        self.helper = FormHelper()
        self.helper.form_method = "GET"
        self.helper.layout = Layout(
            Submit("submit", "Apply Filter"),
            Div(*FAMILY_FILTERS, "kegg_pathway__iexact", "egg_desc__icontains",
                css_class="field_row"),
            Div("taxon", *[taxon_field(r, "iexact") for r in reversed(RANKS)],
                css_class="field_row"),
            *([Div(*ABUNDANCE_FILTERS, css_class="field_row")] if abundances else []),
            *[taxon_field(r, "icontains") for r in RANKS],
        )

    def clean(self):
        cleaned = super().clean()
        for name, value in cleaned.items():
            if isinstance(value, str):
                cleaned[name] = value.strip()
        return cleaned

    def has_filters(self) -> bool:
        return any(v not in (None, "") for v in self.cleaned_data.values())


def clean_family(value: str) -> str:
    return FAMILY_PREFIX.sub("", value.strip())


def clean_pathway(value: str) -> str:
    """A KEGG pathway id as the release stores it: "path:map00010" or
    "map00010" -> "ko00010" (the old pages used map ids)."""
    value = value.strip().lower()
    value = value[5:] if value.startswith("path:") else value
    return "ko" + value[3:] if value.startswith("map") else value


def pathway_condition(pathway: str) -> tuple[str, list]:
    """Condition: the rep has any KO of this pathway."""
    return ("r.rep_id IN (SELECT rep_id FROM rep_families WHERE source = 'kegg' AND family IN "
            "(SELECT ko FROM kegg_ko_pathway WHERE pathway = ?))", [pathway])


def family_condition(source: str, family: str) -> tuple[str, list]:
    """Condition: the rep has this family in this source."""
    if source in CASE_INSENSITIVE_FALLBACK and not duck.scalar(
            "SELECT 1 FROM rep_families WHERE family = ? AND source = ? LIMIT 1",
            [family, source]):
        return ("r.rep_id IN (SELECT rep_id FROM rep_families "
                "WHERE lower(family) = lower(?) AND source = ?)", [family, source])
    return ("r.rep_id IN (SELECT rep_id FROM rep_families "
            "WHERE family = ? AND source = ?)", [family, source])


ANY_RANK = "any"


def taxa_where(rank_filters: list[tuple[str, str, str]]) -> tuple[str, list]:
    """SQL condition on ``taxa`` for (rank, lookup, value) filters, all ANDed.
    Rank ``ANY_RANK`` matches the value at any rank."""
    conditions, params = [], []
    for rank, lookup, value in rank_filters:
        # ranks come from RANKS, never from the request
        columns = [f'"{r}"' for r in (RANKS if rank == ANY_RANK else [rank])]
        if lookup == "iexact":
            terms = [f"lower({c}) = lower(?)" for c in columns]
        else:
            terms = [f"contains(lower({c}), lower(?))" for c in columns]
        conditions.append(f"({' OR '.join(terms)})")
        params += [value] * len(columns)
    return " AND ".join(conditions), params


def any_rank_filter(value: str) -> tuple[str, str, str]:
    """The ``taxon`` box: an exact name at any rank if some taxon (with reps)
    has it, else names containing it."""
    where, params = taxa_where([(ANY_RANK, "iexact", value)])
    exact = duck.scalar(f"SELECT 1 FROM taxa WHERE n_reps > 0 AND {where} LIMIT 1", params)
    return ANY_RANK, "iexact" if exact else "icontains", value


def taxon_ranges(rank_filters: list[tuple[str, str, str]]) -> list[tuple[int, int]]:
    """rep_id ranges of the taxa matching every (rank, lookup, value) filter.

    Adjacent or overlapping ranges are merged. Taxa with no reps are skipped.
    """
    where, params = taxa_where(rank_filters)
    rows = duck.query_rows(
        f"SELECT rep_id_min, rep_id_max FROM taxa WHERE n_reps > 0 AND {where} "
        "ORDER BY rep_id_min", params)[1]
    merged: list[list[int]] = []
    for lo, hi in rows:
        if merged and lo <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return [(lo, hi) for lo, hi in merged]


def taxon_condition(rank_filters: list[tuple[str, str, str]]) -> tuple[str, list] | None:
    """Condition for the taxon filters, or None if no taxon matches."""
    ranges = taxon_ranges(rank_filters)
    if not ranges:
        return None
    if len(ranges) <= MAX_RANGES:
        sql = " OR ".join("r.rep_id BETWEEN ? AND ?" for _ in ranges)
        return f"({sql})", [v for lo_hi in ranges for v in lo_hi]
    # Many ranges: semi-join on taxon_id instead (scans reps.taxon_id).
    where, params = taxa_where(rank_filters)
    return f"r.taxon_id IN (SELECT taxon_id FROM taxa WHERE {where})", params


def build_rep_filter(cleaned: dict[str, Any]) -> tuple[str, list] | None:
    """WHERE clause (possibly "") and params over ``reps r``; None = no rep can match."""
    conditions, params = [], []

    for name, (source, _label) in FAMILY_FILTERS.items():
        value = cleaned.get(name)
        if value:
            sql, p = family_condition(source, clean_family(value))
            conditions.append(sql)
            params += p

    if cleaned.get("kegg_pathway__iexact"):
        sql, p = pathway_condition(clean_pathway(cleaned["kegg_pathway__iexact"]))
        conditions.append(sql)
        params += p

    if cleaned.get("egg_desc__icontains"):
        conditions.append("r.eggnog_desc ILIKE '%' || ? || '%'")
        params.append(cleaned["egg_desc__icontains"])

    rank_filters = [(rank, lookup, cleaned[taxon_field(rank, lookup)])
                    for rank in RANKS for lookup in ("iexact", "icontains")
                    if cleaned.get(taxon_field(rank, lookup))]
    if cleaned.get("taxon"):
        rank_filters.append(any_rank_filter(cleaned["taxon"]))
    if rank_filters:
        taxon = taxon_condition(rank_filters)
        if taxon is None:
            return None
        conditions.append(taxon[0])
        params += taxon[1]

    for name, sql in ABUNDANCE_FILTERS.items():
        if cleaned.get(name) is not None:
            conditions.append(sql)
            params.append(cleaned[name])

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    return where, params


# --- the reps table's data ----------------------------------------------------

REP_COLUMNS = ("r.rep_id, r.rep, r.taxon_id, r.gene_count, r.n_samples, r.mean_abundance, "
               "r.max_abundance, r.kegg, r.pfam, r.tigrfam, r.eggnog_og, r.cazy, "
               "r.eggnog_desc, r.top_hit, r.top_hit_pct_id, r.top_hit_score, r.top_hit_db")

REP_ORDERABLE = {
    "rep": "r.rep",
    "gene_count": "r.gene_count",
    "n_samples": "r.n_samples",
    "mean_abundance": "r.mean_abundance",
    "max_abundance": "r.max_abundance",
    "top_hit_score": "r.top_hit_score",
}


def enrich_reps(rows: list[dict]) -> list[dict]:
    """Add lineage (with taxonomy) and KEGG KO/pathway details for one page of reps."""
    taxon_ids = sorted({r["taxon_id"] for r in rows if r["taxon_id"] is not None})
    taxa = {}
    if taxon_ids:
        marks = ", ".join("?" * len(taxon_ids))
        for t in duck.query(f"SELECT taxon_id, taxonomy, {RANK_COLUMNS} "
                            f"FROM taxa WHERE taxon_id IN ({marks})", taxon_ids):
            taxa[t["taxon_id"]] = t

    kos = sorted({ko for r in rows for ko in (r["kegg"] or [])})
    ko_info: dict[str, dict] = {ko: {"ko": ko, "symbol": None, "pathways": []} for ko in kos}
    if kos:
        marks = ", ".join("?" * len(kos))
        for k in duck.query(f"SELECT ko, symbol FROM kegg_ko WHERE ko IN ({marks})", kos):
            ko_info[k["ko"]]["symbol"] = k["symbol"]
        for p in duck.query(
                "SELECT kp.ko, p.pathway, p.name FROM kegg_ko_pathway kp "
                f"JOIN kegg_pathway p USING (pathway) WHERE kp.ko IN ({marks}) "
                "ORDER BY p.pathway", kos):
            ko_info[p["ko"]]["pathways"].append({"pathway": p["pathway"], "name": p["name"]})

    for row in rows:
        taxon = taxa.get(row["taxon_id"])
        row["taxonomy"] = taxon["taxonomy"] if taxon else None
        row["lineage"] = [(rank, taxon[rank]) for rank in RANKS if taxon[rank]] if taxon else []
        row["kos"] = [ko_info[ko] for ko in (row["kegg"] or [])]
        seen, pathways = set(), []
        for ko in row["kos"]:
            for p in ko["pathways"]:
                if p["pathway"] not in seen:
                    seen.add(p["pathway"])
                    pathways.append(p)
        row["pathways"] = pathways
    return rows


def rep_rows(rep_ids) -> dict[int, dict]:
    """Rows of ``reps`` (with lineage, KOs and pathways) for these rep_ids, by rep_id.

    For pages that list genes or abundances and show their clusters' annotations.
    """
    ids = sorted({int(i) for i in rep_ids if i is not None})
    if not ids:
        return {}
    marks = ", ".join("?" * len(ids))
    rows = duck.query(f"SELECT {REP_COLUMNS} FROM reps r WHERE r.rep_id IN ({marks})", ids)
    return {r["rep_id"]: r for r in enrich_reps(rows)}


class AllRepsData(DuckTableData):
    """Every rep (no filters). rep_id is 1..n (the build numbers reps with
    row_number in lineage order) and ``reps`` is sorted by it, so an unsorted page
    is a ``rep_id BETWEEN`` range (a row group or two), even the last page of 63M.
    Sorted pages use DuckTableData's key-first fetch. The count comes from the
    release manifest."""

    def __init__(self, **kwargs):
        super().__init__(count=duck.release()["tables"]["reps"]["rows"], **kwargs)

    def fetch(self, offset: int, limit: int) -> list[dict]:
        if self._order_sql or limit <= 0:
            return super().fetch(offset, limit)
        rows = duck.query(f"SELECT {self.columns} FROM reps r WHERE r.rep_id BETWEEN ? AND ? "
                          "ORDER BY r.rep_id", [offset + 1, offset + limit])
        return self.enrich(rows)


def rep_table_data(cleaned: dict[str, Any] | None) -> DuckTableData:
    """Table data for the reps matching the search (all reps if ``cleaned`` is empty)."""
    built = build_rep_filter(cleaned or {})
    where, params = built if built is not None else ("", [])
    data_class = AllRepsData if built == ("", []) else DuckTableData
    return data_class(
        from_sql=f"FROM reps r {where}",
        columns=REP_COLUMNS,
        params=params,
        orderable=REP_ORDERABLE,
        default_order="r.rep_id",
        tiebreak="r.rep_id",
        enrich=enrich_reps,
        empty=built is None,
        key="r.rep_id",
        key_from="FROM reps r",
    )


# --- CSV export -----------------------------------------------------------------

EXPORT_COLUMNS = [
    ("rep", "r.rep"), ("gene_count", "r.gene_count"), ("n_samples", "r.n_samples"),
    ("mean_abundance", "r.mean_abundance"), ("max_abundance", "r.max_abundance"),
    ("eggnog_og", "array_to_string(r.eggnog_og, ';')"), ("eggnog_desc", "r.eggnog_desc"),
    ("kegg", "array_to_string(r.kegg, ';')"), ("pfam", "array_to_string(r.pfam, ';')"),
    ("tigrfam", "array_to_string(r.tigrfam, ';')"), ("cazy", "array_to_string(r.cazy, ';')"),
    ("taxonomy", "t.taxonomy"), ("lineage", "t.lineage"),
    ("top_hit", "r.top_hit"), ("top_hit_pct_id", "r.top_hit_pct_id"),
    ("top_hit_score", "r.top_hit_score"), ("top_hit_db", "r.top_hit_db"),
]


#: Left out of the CSV when the release has no abundances (they'd be empty).
ABUNDANCE_EXPORT_COLUMNS = {"n_samples", "mean_abundance", "max_abundance"}


def export_rows(data: DuckTableData) -> tuple[list[str], list[tuple]]:
    """All rows of a rep search, in the table's current order, for a CSV download."""
    if data.empty:
        return [name for name, _ in EXPORT_COLUMNS
                if duck.has_abundance() or name not in ABUNDANCE_EXPORT_COLUMNS], []
    columns = [(name, expr) for name, expr in EXPORT_COLUMNS
               if duck.has_abundance() or name not in ABUNDANCE_EXPORT_COLUMNS]
    select = ", ".join(f"{expr} AS {name}" for name, expr in columns)
    from_sql = data.from_sql.replace("FROM reps r", "FROM reps r "
                                     "LEFT JOIN taxa t ON t.taxon_id = r.taxon_id", 1)
    return duck.query_rows(f"SELECT {select} {from_sql} {data.order_clause()}", data.params)


# --- abundance download -----------------------------------------------------------

def abundance_export(cleaned: dict[str, Any] | None) -> tuple[str, list] | None:
    """SQL and params for the per-sample abundances of a search's reps (one row per
    rep and sample where the rep has abundance), or None when no rep can match.

    Columns and headers follow the old site's download: Sample, Cluster, Abundance.
    The rows come in rep_id (= lineage) then sample_id order, which is the order of
    ``abundance_by_rep``. Abundance is float32; as text it reads as stored
    (0.1, not 0.10000000149).
    """
    built = build_rep_filter(cleaned or {})
    if built is None:
        return None
    where, params = built
    sql = (f"WITH m AS (SELECT r.rep_id, r.rep FROM reps r {where}) "
           "SELECT s.sample AS Sample, m.rep AS Cluster, a.abundance::VARCHAR AS Abundance "
           "FROM abundance_by_rep a JOIN m USING (rep_id) JOIN samples s USING (sample_id) "
           "ORDER BY a.rep_id, a.sample_id")
    return sql, params


def abundance_row_count(cleaned: dict[str, Any] | None) -> int:
    """Rows abundance_export would give: the reps' n_samples (abundance rows per rep)."""
    built = build_rep_filter(cleaned or {})
    if built is None:
        return 0
    where, params = built
    return int(duck.scalar(f"SELECT coalesce(sum(r.n_samples), 0) FROM reps r {where}", params))
