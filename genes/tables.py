"""django-tables2 tables for the pages.

Rows are dicts from DuckDB (see genes/duck_table.py), so columns use plain
accessors and ``render_*`` methods build the links.
"""
from __future__ import annotations

from urllib.parse import urlencode

import django_tables2 as tables
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from . import duck
from .units import ABUNDANCE_HELP


def reps_url(**params) -> str:
    """Link to the reps search page with these filters."""
    return f"{reverse('genes:reps')}?{urlencode(params)}"


class DescendingFirstMixin:
    """Clicking an unsorted column's header sorts it descending (largest first),
    except for the ``ascending_first`` columns (ids, dates, cruise, depth)."""

    ascending_first: tuple[str, ...] = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # self.columns wraps this table's own copies of the columns (extra_columns
        # included); self.base_columns would be the class's shared ones.
        for bound in self.columns.iterall():
            bound.column.initial_sort_descending = bound.name not in self.ascending_first


class AbundanceColumnsMixin:
    """Leaves out the ``abundance_columns`` when the release has no abundances
    (built with --no-abundances; their values would all be empty)."""

    abundance_columns: tuple[str, ...] = ()

    def __init__(self, *args, **kwargs):
        if self.abundance_columns and not duck.has_abundance():
            kwargs["exclude"] = (*(kwargs.get("exclude") or ()), *self.abundance_columns)
        super().__init__(*args, **kwargs)


def float_or_blank(value, digits=3):
    return "" if value is None else f"{value:.{digits}g}"


class RepLinksMixin:
    """Renderers for cluster-annotation columns, shared by every table that shows them.

    Columns: ``rep`` (link to the cluster page), ``eggnog_og`` and ``pfam`` (links
    to a filtered search), ``kos`` and ``pathways`` (KEGG pages), ``lineage``
    (each name links to a search on that rank). ``value_*`` give the CSV text.

    ``link_params``: the reps search page sets it to its own filters and sort, so
    a taxon or family link there adds that filter to them instead of starting a
    new search; KOs and pathways then filter too instead of opening their pages.
    """

    link_params: dict[str, str] | None = None

    def search_url(self, **params) -> str:
        return reps_url(**{**(self.link_params or {}), **params})

    def render_rep(self, value):
        return format_html('<a href="{}">{}</a>', reverse("genes:rep_detail", args=[value]),
                           value)

    def render_eggnog_og(self, value):
        return format_html_join(", ", '<a href="{}">{}</a>',
                                ((self.search_url(egg_og__iexact=og), og) for og in value))

    def render_pfam(self, value):
        return format_html_join(", ", '<a href="{}">{}</a>',
                                ((self.search_url(pfam__iexact=p), p) for p in value))

    def render_kos(self, value):
        if self.link_params is not None:
            return format_html_join(
                ", ", '<a href="{}" title="{}">{}</a>',
                ((self.search_url(kegg_ko_set__ko__iexact=k["ko"]), k["symbol"] or "", k["ko"])
                 for k in value))
        return format_html_join(
            ", ", '<a href="{}" title="{}">{}</a>',
            ((reverse("genes:ko_detail", args=[k["ko"]]), k["symbol"] or "", k["ko"])
             for k in value))

    def render_pathways(self, value):
        if self.link_params is not None:
            return format_html_join(
                "; ", '{} (<a href="{}">{}</a>)',
                ((p["name"], self.search_url(kegg_pathway__iexact=p["pathway"]), p["pathway"])
                 for p in value))
        return format_html_join(
            "; ", '{} (<a href="{}">{}</a>)',
            ((p["name"], reverse("genes:ko_path_detail", args=[p["pathway"]]), p["pathway"])
             for p in value))

    def render_lineage(self, value):
        return format_html_join(
            "; ", '<a href="{}">{}</a>',
            ((self.search_url(**{f"taxon__tax_{rank}__iexact": name}), name)
             for rank, name in value))

    def value_kos(self, value):
        return ";".join(k["ko"] for k in value or [])

    def value_pathways(self, value):
        return ";".join(p["pathway"] for p in value or [])

    def value_lineage(self, value):
        return "; ".join(name for _rank, name in value or [])


def list_column(name: str, **kwargs) -> tables.Column:
    return tables.Column(verbose_name=name, orderable=False, empty_values=([], None), **kwargs)


def strand(value) -> str:
    return "+" if value else "\u2212"


class RepTable(AbundanceColumnsMixin, DescendingFirstMixin, RepLinksMixin, tables.Table):
    """Cluster reps matching a search (genes/rep_search.py)."""

    ascending_first = ("rep",)
    abundance_columns = ("n_samples", "mean_abundance", "max_abundance")

    rep = tables.Column(verbose_name="Gene cluster")
    gene_count = tables.Column(verbose_name="Members")
    n_samples = tables.Column(verbose_name="Samples")
    mean_abundance = tables.Column(verbose_name="Mean abundance",
                                   attrs={"th": {"title": ABUNDANCE_HELP["mean"]}})
    max_abundance = tables.Column(verbose_name="Max abundance",
                                  attrs={"th": {"title": ABUNDANCE_HELP["max"]}})
    eggnog_og = tables.Column(verbose_name="EggNOG OG", orderable=False)
    eggnog_desc = tables.Column(verbose_name="EggNOG description", orderable=False)
    kos = tables.Column(verbose_name="KEGG KOs", orderable=False, empty_values=([], None))
    pathways = tables.Column(verbose_name="KEGG pathways", orderable=False,
                             empty_values=([], None))
    pfam = tables.Column(verbose_name="Pfam", orderable=False)
    lineage = tables.Column(verbose_name="Lineage", orderable=False, empty_values=([], None))
    top_hit_db = tables.Column(verbose_name="Top hit DB", orderable=False)
    top_hit_score = tables.Column(verbose_name="Top hit score")

    class Meta:
        attrs = {"class": "table table-condensed rep_table"}
        empty_text = "No gene clusters match these filters."

    def render_mean_abundance(self, value):
        return float_or_blank(value)

    def render_max_abundance(self, value):
        return float_or_blank(value)


class GroupedHeaderMixin:
    """Adds a header row above the column headers that groups neighbouring columns.

    ``column_groups`` maps column name -> group label; runs of columns with the
    same label share one cell (blank for ungrouped columns). Rendered by
    genes/templates/genes/grouped_table.html.
    """

    column_groups: dict[str, str] = {}

    def header_groups(self) -> list[tuple[str, int]]:
        groups: list[list] = []
        for column in self.columns:
            label = self.column_groups.get(column.name, "")
            if groups and groups[-1][0] == label:
                groups[-1][1] += 1
            else:
                groups.append([label, 1])
        return [(label, span) for label, span in groups]


class MemberTable(GroupedHeaderMixin, tables.Table):
    """Member genes of one gene cluster (genes/detail.py rep_members_data)."""

    sample = tables.Column(verbose_name="Sample")
    contig = tables.Column(verbose_name="Contig")
    gene_no = tables.Column(verbose_name="Gene #")
    start = tables.Column(verbose_name="Start")
    end = tables.Column(verbose_name="End")
    fwd_strand = tables.Column(verbose_name="Strand")
    gene_length = tables.Column(verbose_name="Length (bp)")
    gc_pct = tables.Column(verbose_name="GC %")
    contig_length = tables.Column(verbose_name="Length (bp)")
    contig_gc_pct = tables.Column(verbose_name="GC %")
    contig_gene_count = tables.Column(verbose_name="Gene count")

    column_groups = {
        "sample": "Name", "contig": "Name", "gene_no": "Name",
        "start": "Location", "end": "Location", "fwd_strand": "Location",
        "gene_length": "Gene", "gc_pct": "Gene",
        "contig_length": "Contig", "contig_gc_pct": "Contig", "contig_gene_count": "Contig",
    }

    class Meta:
        orderable = False
        template_name = "genes/grouped_table.html"
        attrs = {"class": "table table-condensed grouped-table"}
        empty_text = "No member genes."

    def render_gene_no(self, value, record):
        if record["is_rep"]:
            return format_html("{} <span class=\"label label-info\">rep</span>", value)
        return value

    def render_sample(self, value):
        return format_html('<a href="{}">{}</a>',
                           reverse("genes:sample_detail", args=[value]), value)

    def render_contig(self, value, record):
        """Link to the contig, showing only its c### suffix (the sample is its own column)."""
        short = value[len(record["sample"]) + 1:] \
            if record["sample"] and value.startswith(record["sample"] + "_") else value
        return format_html('<a href="{}" title="{}">{}</a>',
                           reverse("genes:contig_detail", args=[value]), value, short)

    def render_fwd_strand(self, value):
        return strand(value)

    def render_gc_pct(self, value):
        return f"{value:.1f}"

    def render_contig_gc_pct(self, value):
        return f"{value:.1f}"


class ContigGeneTable(AbundanceColumnsMixin, RepLinksMixin, tables.Table):
    """Genes on one contig with their clusters (genes/detail.py contig_genes)."""

    abundance_columns = ("n_samples",)

    gene_no = tables.Column(verbose_name="Gene")
    start = tables.Column(verbose_name="Start")
    end = tables.Column(verbose_name="End")
    fwd_strand = tables.Column(verbose_name="Strand")
    gc_pct = tables.Column(verbose_name="GC %")
    rep = tables.Column(verbose_name="Gene cluster")
    gene_count = tables.Column(verbose_name="Cluster members")
    n_samples = tables.Column(verbose_name="Samples")
    eggnog_og = list_column("EggNOG OG")
    eggnog_desc = tables.Column(verbose_name="EggNOG description", orderable=False)
    kos = list_column("KEGG KOs")
    pfam = list_column("Pfam")
    lineage = list_column("Lineage")

    class Meta:
        attrs = {"class": "table table-condensed"}
        empty_text = "No genes on this contig."

    def render_rep(self, value, record):
        link = super().render_rep(value)
        if record["is_rep"]:
            return format_html("{} <span class=\"label label-info\">this gene</span>", link)
        return link

    def render_fwd_strand(self, value):
        return strand(value)

    def render_gc_pct(self, value):
        return f"{value:.1f}"


class SampleRepTable(RepLinksMixin, tables.Table):
    """Gene clusters found in one sample (genes/detail.py sample_reps_data)."""

    rep = tables.Column(verbose_name="Gene cluster", orderable=False)
    abundance = tables.Column(verbose_name="Abundance",
                              attrs={"th": {"title": ABUNDANCE_HELP["abundance"]}})
    gene_count = tables.Column(verbose_name="Members", orderable=False)
    n_samples = tables.Column(verbose_name="Samples", orderable=False)
    eggnog_og = list_column("EggNOG OG")
    eggnog_desc = tables.Column(verbose_name="EggNOG description", orderable=False)
    kos = list_column("KEGG KOs")
    lineage = list_column("Lineage")

    class Meta:
        attrs = {"class": "table table-condensed"}
        empty_text = "No gene clusters found in this sample."

    def render_abundance(self, value):
        return float_or_blank(value, 4)


class MetadataColumn(tables.Column):
    """A sample metadata value, formatted like on the sample page."""

    def render(self, value):
        from .detail import format_value
        return format_value(value)


class DateColumn(tables.Column):
    """A date as mm/dd/yyyy (see sample_list.DATE_FORMAT), never wrapped."""

    def render(self, value):
        from .sample_list import DATE_FORMAT
        return value.strftime(DATE_FORMAT)


class SampleTable(DescendingFirstMixin, tables.Table):
    """The samples list. Only the sample column is fixed; the view adds the
    chosen metadata columns with ``extra_columns`` (see ``sample_table``)."""

    ascending_first = ("sample", "collection_date", "cruise", "depth")

    # nowrap: the dashes in sample ids would otherwise be where the table wraps.
    sample = tables.Column(verbose_name="Sample", attrs={"td": {"class": "nowrap"}})

    class Meta:
        attrs = {"class": "table table-condensed"}
        empty_text = "No samples match these filters."

    def render_sample(self, value):
        return format_html('<a href="{}">{}</a>', reverse("genes:sample_detail", args=[value]),
                           value)


def sample_table(data, columns) -> SampleTable:
    """A SampleTable showing ``columns`` (rows of sample_columns, sample first)."""
    from .sample_list import column_label
    extra = [(c["column_name"], (DateColumn if c.get("is_date") else MetadataColumn)(
                verbose_name=column_label(c),
                attrs={"th": {"title": c["description"] or ""},
                       "td": {"class": "nowrap"} if c.get("is_date") else {}}))
             for c in columns if c["column_name"] != "sample"]
    return SampleTable(data, extra_columns=extra)


class PathwayKoTable(tables.Table):
    """The KOs of one KEGG pathway with their cluster counts (genes/kegg.py).
    Its own URL prefix, so it pages and sorts apart from the clusters table."""

    ko = tables.Column(verbose_name="KO")
    symbol = tables.Column(verbose_name="Symbol", orderable=False)
    definition = tables.Column(verbose_name="Definition", orderable=False)
    n_clusters = tables.Column(verbose_name="Gene clusters")

    class Meta:
        attrs = {"class": "table table-condensed"}
        empty_text = "This pathway has no KOs."
        prefix = "ko-"

    def render_ko(self, value):
        return format_html('<a href="{}">{}</a>', reverse("genes:ko_detail", args=[value]),
                           value)

    def render_n_clusters(self, value, record):
        if not value:
            return "0"
        return format_html('<a href="{}">{}</a>',
                           reps_url(kegg_ko_set__ko__iexact=record["ko"]), f"{value:,}")


class ContigTable(DescendingFirstMixin, tables.Table):
    """Contigs carrying a set of functions (genes/contig_search.py)."""

    ascending_first = ("contig",)

    sample = tables.Column(verbose_name="Sample", orderable=False,
                           attrs={"td": {"class": "nowrap"}})
    contig = tables.Column(verbose_name="Contig", attrs={"td": {"class": "nowrap"}})
    length = tables.Column(verbose_name="Length (bp)")
    gene_count = tables.Column(verbose_name="Genes")
    gc_pct = tables.Column(verbose_name="GC %")
    coverage_per_bn_reads = tables.Column(verbose_name="Coverage (per bn reads)")
    matches = tables.Column(verbose_name="Matching genes", orderable=False,
                            empty_values=([], None))

    class Meta:
        attrs = {"class": "table table-condensed"}
        empty_text = "No contigs carry these functions."

    def render_sample(self, value):
        return format_html('<a href="{}">{}</a>', reverse("genes:sample_detail", args=[value]),
                           value)

    def render_contig(self, value, record):
        """Link to the contig, showing only its c### suffix (the sample is its own column)."""
        sample = record["sample"]
        short = value[len(sample) + 1:] if sample and value.startswith(sample + "_") else value
        return format_html('<a href="{}" title="{}">{}</a>',
                           reverse("genes:contig_detail", args=[value]), value, short)

    def render_length(self, value):
        return f"{value:,}"

    def render_gc_pct(self, value):
        return f"{value:.1f}"

    def render_coverage_per_bn_reads(self, value):
        return float_or_blank(value)

    def render_matches(self, value):
        """e.g. ABC_tran: 3, 7 · COG1028: 4, each family linked to its clusters."""
        from .contig_search import SOURCE_LABELS
        return format_html_join(
            mark_safe(" &middot; "), '<a href="{}" title="{}">{}</a>: {}',
            ((reps_url(**{FAMILY_SEARCH_FIELDS[slot.source]: slot.family}),
              SOURCE_LABELS[slot.source], slot.family, ", ".join(map(str, genes)))
             for slot, genes in value))


def _family_search_fields() -> dict[str, str]:
    """contig_families source -> the reps search field for it."""
    from .rep_search import FAMILY_FILTERS
    return {source: name for name, (source, _label) in FAMILY_FILTERS.items()}


FAMILY_SEARCH_FIELDS = _family_search_fields()
