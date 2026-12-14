"""Search for contigs by the functions their genes carry (function A AND B).

``ContigSearchForm`` reads up to ``N_SLOTS`` function slots (``fN_source``,
``fN_family``) plus contig filters; ``contig_table_data`` turns them into a
DuckTableData over ``contigs c``. With no filters it lists every contig.

How it uses the release layout (see docs/architecture.md, "Serving layout"):

- ``contig_families`` lists each contig once per family carried by any of its
  genes' clusters, sorted by family, so each slot is one small range of the
  file. The slots are INTERSECTed.
- Which genes carry a family ("carriers") come from ``rep_families`` (the reps
  with the family) joined to their members: ``genes_by_rep`` for the whole
  result (the gene-distance filter), ``genes_by_contig`` for one page of
  contigs (the matching-genes column).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from crispy_forms.helper import FormHelper
from crispy_forms.layout import HTML, Div, Layout, Submit
from django import forms
from django_tables2.utils import OrderBy

from . import duck
from .duck_table import DuckTableData
from .rep_search import clean_family, info_label

N_SLOTS = 4

# rep_families / contig_families ``source`` -> label (the release's FAMILY_SOURCES)
SOURCES = [("kegg", "KEGG KO"), ("pfam", "Pfam"), ("tigrfam", "TIGRFAM"),
           ("eggnog_og", "EggNOG OG"), ("cazy", "CAZy")]
SOURCE_LABELS = dict(SOURCES)

CONTIG_FIELDS = ["min_length", "min_genes", "max_distance"]


def slot_fields(n: int) -> tuple[str, str]:
    return f"f{n}_source", f"f{n}_family"


@dataclass
class Slot:
    """One function slot. ``family`` is the id as stored in the release, or None
    if no gene cluster carries the id that was given (``given``)."""
    n: int
    source: str
    given: str
    family: str | None

    @property
    def label(self) -> str:
        return self.family or self.given

    @property
    def source_label(self) -> str:
        return SOURCE_LABELS[self.source]


@dataclass
class ContigSearch:
    """The cleaned search."""
    slots: list[Slot] = field(default_factory=list)
    min_length: int | None = None
    min_genes: int | None = None
    max_distance: int | None = None

    @property
    def unknown(self) -> list[Slot]:
        return [s for s in self.slots if s.family is None]


def resolve_family(source: str, family: str) -> str | None:
    """The family id as stored: an exact match (one range of the sorted file),
    else a case-insensitive one (e.g. "abc_tran" -> "ABC_tran"); None if no
    gene cluster carries it."""
    if duck.scalar("SELECT 1 FROM contig_families WHERE source = ? AND family = ? LIMIT 1",
                   [source, family]):
        return family
    return duck.scalar("SELECT min(family) FROM rep_families "
                       "WHERE source = ? AND lower(family) = lower(?)", [source, family])


class ContigSearchForm(forms.Form):
    """Function slots (the contig must carry all of them) and contig filters,
    all optional."""

    min_length = forms.IntegerField(label="Min. length (bp)", required=False, min_value=0)
    min_genes = forms.IntegerField(label="Min. genes", required=False, min_value=0)
    max_distance = forms.IntegerField(
        label=info_label("Max. gene distance",
                         "With two or more functions: all of them lie within this many genes "
                         "of each other (0 = on the same gene)."),
        required=False, min_value=0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        slot_rows = []
        for n in range(1, N_SLOTS + 1):
            source, family = slot_fields(n)
            self.fields[source] = forms.ChoiceField(
                label="", choices=[("", "type")] + SOURCES, required=False)
            self.fields[family] = forms.CharField(
                label="", required=False,
                widget=forms.TextInput(attrs={"placeholder": "id, e.g. K02031"
                                              if n == 1 else "id"}))
            slot_rows.append(Div(HTML(f'<span class="slot_no">{n}</span>'),
                                 source, family, css_class="function_slot"))
        data = self.data if self.is_bound else {}
        contig_open = any(data.get(f) for f in CONTIG_FIELDS)
        self.helper = FormHelper()
        self.helper.form_method = "GET"
        self.helper.form_class = "sample_filters"
        self.helper.layout = Layout(
            Submit("submit", "Apply Filters"),
            HTML('<details class="filter_group" open><summary>Functions</summary>'),
            *slot_rows,
            HTML("</details>"),
            HTML(f'<details class="filter_group"{" open" if contig_open else ""}>'
                 "<summary>Contig</summary>"),
            Div(*CONTIG_FIELDS, css_class="field_row"),
            HTML("</details>"),
        )

    def clean(self):
        cleaned = super().clean()
        slots = []
        for n in range(1, N_SLOTS + 1):
            source_f, family_f = slot_fields(n)
            source = cleaned.get(source_f) or ""
            given = clean_family(cleaned.get(family_f) or "")
            if not given and not source:
                continue
            if not given:
                self.add_error(family_f, "Enter an id for this type.")
                continue
            if not source:
                self.add_error(source_f, "Choose the type of this id.")
                continue
            if source == "kegg":
                given = given.upper()
            slots.append(Slot(n=n, source=source, given=given, family=None))
        cleaned["slots"] = slots
        return cleaned

    def search(self) -> ContigSearch:
        """The cleaned search, with family ids resolved (queries the release)."""
        slots = self.cleaned_data["slots"] if self.is_bound else []
        for slot in slots:
            slot.family = resolve_family(slot.source, slot.given)
        cleaned = self.cleaned_data if self.is_bound else {}
        return ContigSearch(slots=slots, min_length=cleaned.get("min_length"),
                            min_genes=cleaned.get("min_genes"),
                            max_distance=cleaned.get("max_distance"))


def legacy_params(og_list: str) -> list[tuple[str, str]]:
    """The old page's ``contig_ogs_filter=COG1,COG2`` (contigs with all of these
    EggNOG OGs) as slot parameters."""
    ogs = [og.strip() for og in og_list.split(",") if og.strip()][:N_SLOTS]
    params = []
    for n, og in enumerate(ogs, 1):
        params += [(f"f{n}_source", "eggnog_og"), (f"f{n}_family", og)]
    return params


# --- SQL ------------------------------------------------------------------------

def matches_sql(search: ContigSearch) -> tuple[str, list]:
    """The contig_ids carrying every slot's family (all resolved)."""
    sql = " INTERSECT ".join(
        "SELECT contig_id FROM contig_families WHERE source = ? AND family = ?"
        for _ in search.slots)
    return sql, [v for s in search.slots for v in (s.source, s.family)]


def _slot_values(slots: list[Slot]) -> tuple[str, list]:
    """A VALUES list (slot, source, family) for joining families to their slots."""
    return (", ".join("(?, ?, ?)" for _ in slots),
            [v for s in slots for v in (s.n, s.source, s.family)])


def carriers_sql(slots: list[Slot], contigs_sql: str, by_contig: bool) -> tuple[str, list]:
    """(contig_id, gene_no, slot) for each gene carrying a slot's family on the
    contigs ``contigs_sql`` selects (it adds no parameters of its own here; the
    caller appends them). ``by_contig`` reads genes_by_contig (best for a few
    contigs), otherwise genes_by_rep (best for all the matches of a family)."""
    values, params = _slot_values(slots)
    genes = "genes_by_contig" if by_contig else "genes_by_rep"
    return (f"SELECT g.contig_id, g.gene_no, s.slot FROM {genes} g "
            f"JOIN rep_families f USING (rep_id) "
            f"JOIN (VALUES {values}) s(slot, source, family) "
            f"ON f.source = s.source AND f.family = s.family "
            f"WHERE g.contig_id IN ({contigs_sql})", params)


def near_sql(search: ContigSearch, matches: str, match_params: list) -> tuple[str, list]:
    """The matches where some window of gene numbers [a, a + max_distance] holds
    a carrier of every slot (one gene carrying two families counts)."""
    carriers, params = carriers_sql(search.slots, matches, by_contig=False)
    return (f"WITH carriers AS ({carriers}) "
            "SELECT a.contig_id FROM carriers a JOIN carriers b "
            "ON b.contig_id = a.contig_id AND b.gene_no BETWEEN a.gene_no AND a.gene_no + ? "
            "GROUP BY a.contig_id, a.gene_no HAVING count(DISTINCT b.slot) = ?",
            params + match_params + [search.max_distance, len(search.slots)])


def contig_where(search: ContigSearch) -> tuple[str, list] | None:
    """WHERE clause (or "" for every contig) over ``contigs c``; None if nothing
    can match (an id no gene cluster carries)."""
    if search.unknown:
        return None
    conditions, params = [], []
    if search.slots:
        matches, params = matches_sql(search)
        conditions.append(f"c.contig_id IN ({matches})")
        params = list(params)
    if search.min_length is not None:
        conditions.append("c.length >= ?")
        params.append(search.min_length)
    if search.min_genes is not None:
        conditions.append("c.gene_count >= ?")
        params.append(search.min_genes)
    if search.max_distance is not None and len(search.slots) > 1:
        near, near_params = near_sql(search, *matches_sql(search))
        conditions.append(f"c.contig_id IN ({near})")
        params += near_params
    return ("WHERE " + " AND ".join(conditions)) if conditions else "", params


CONTIG_COLUMNS = ("c.contig_id, c.contig, c.sample_id, c.length, c.gene_count, c.gc_pct, "
                  "c.coverage_per_bn_reads")

CONTIG_ORDERABLE = {
    "contig": "c.contig_id",
    "length": "c.length",
    "gene_count": "c.gene_count",
    "gc_pct": "c.gc_pct",
    "coverage_per_bn_reads": "c.coverage_per_bn_reads",
}


def matching_genes(search: ContigSearch, contig_ids) -> dict[int, dict[int, list[int]]]:
    """contig_id -> slot number -> gene numbers carrying that slot's family."""
    ids = sorted({int(i) for i in contig_ids})
    has = search.slots
    if not ids or not has:
        return {}
    if len(ids) <= 1000:  # a page: constants let DuckDB skip row groups
        contigs_sql, id_params = ", ".join("?" * len(ids)), ids
    else:  # an export
        contigs_sql, id_params = "SELECT unnest(?::INTEGER[])", [ids]
    sql, params = carriers_sql(has, contigs_sql, by_contig=True)
    found: dict[int, dict[int, list[int]]] = {}
    for contig_id, gene_no, slot in duck.query_rows(
            f"{sql} ORDER BY g.contig_id, s.slot, g.gene_no", params + id_params)[1]:
        found.setdefault(contig_id, {}).setdefault(slot, []).append(gene_no)
    return found


def enrich_contigs(search: ContigSearch):
    """The per-page hook: sample names and, per slot, the matching genes
    (``matches``: a list of (slot, gene numbers))."""
    def enrich(rows: list[dict]) -> list[dict]:
        sample_ids = sorted({r["sample_id"] for r in rows if r["sample_id"] is not None})
        samples = {}
        if sample_ids:
            marks = ", ".join("?" * len(sample_ids))
            samples = {s["sample_id"]: s["sample"] for s in duck.query(
                f"SELECT sample_id, sample FROM samples WHERE sample_id IN ({marks})",
                sample_ids)}
        genes = matching_genes(search, [r["contig_id"] for r in rows])
        for row in rows:
            row["sample"] = samples.get(row["sample_id"])
            found = genes.get(row["contig_id"], {})
            row["matches"] = [(s, found.get(s.n, [])) for s in search.slots]
        return rows
    return enrich


class AllContigsData(DuckTableData):
    """Every contig (no filters). contig_id is 1..n in contig order and the file
    is sorted by it, so a page in contig order is a ``contig_id BETWEEN`` range
    (a row group or two) instead of an ORDER BY ... OFFSET over every contig.
    The count comes from the release manifest."""

    def __init__(self, **kwargs):
        super().__init__(count=duck.release()["tables"]["contigs"]["rows"], **kwargs)
        self.descending = False  # by contig_id; None: sorted by another column

    def order_by(self, aliases) -> None:
        super().order_by(aliases)
        orders = [OrderBy(a) for a in aliases if OrderBy(a).bare in self.orderable]
        self.descending = (False if not orders else orders[0].is_descending
                           if orders[0].bare == "contig" else None)

    def fetch(self, offset: int, limit: int) -> list[dict]:
        if self.descending is None or limit <= 0:
            return super().fetch(offset, limit)
        n = len(self)
        first, last = ((n - offset - limit + 1, n - offset) if self.descending
                       else (offset + 1, offset + limit))
        rows = duck.query(f"SELECT {self.columns} FROM contigs c WHERE c.contig_id BETWEEN ? AND ? "
                          f"ORDER BY c.contig_id {'DESC' if self.descending else 'ASC'}",
                          [first, last])
        return self.enrich(rows)


def contig_table_data(search: ContigSearch) -> DuckTableData:
    built = contig_where(search)
    where, params = built if built is not None else ("", [])
    data_class = AllContigsData if built == ("", []) else DuckTableData
    return data_class(
        from_sql=f"FROM contigs c {where}",
        columns=CONTIG_COLUMNS,
        params=params,
        orderable=CONTIG_ORDERABLE,
        default_order="c.contig_id",
        tiebreak="c.contig_id",
        enrich=enrich_contigs(search),
        empty=built is None,
        key="c.contig_id",
        key_from="FROM contigs c",
    )


# --- CSV export -----------------------------------------------------------------

EXPORT_COLUMNS = ["contig", "sample", "length", "gene_count", "gc_pct", "coverage_per_bn_reads"]


def export_rows(data: DuckTableData, search: ContigSearch) -> tuple[list[str], list[tuple]]:
    """Every matching contig in the table's order, with one column per slot
    listing the gene numbers that carry its family (";"-separated)."""
    columns = EXPORT_COLUMNS + [f"{s.label}_genes" for s in search.slots]
    if data.empty:
        return columns, []
    rows = data.enrich(duck.query(data.sql(), data.params))
    return columns, [
        tuple(row[c] for c in EXPORT_COLUMNS)
        + tuple(";".join(map(str, genes)) for _slot, genes in row["matches"])
        for row in rows]


def search_params(source: str, family: str) -> dict[str, str]:
    """Query parameters for contigs carrying one family (links from other pages)."""
    return {"f1_source": source, "f1_family": family}
