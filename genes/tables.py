"""django-tables2 tables for the pages.

Rows are dicts from DuckDB (see genes/duck_table.py), so columns use plain
accessors and ``render_*`` methods build the links.
"""
from __future__ import annotations

from urllib.parse import urlencode

import django_tables2 as tables
from django.urls import reverse
from django.utils.html import format_html, format_html_join


def reps_url(**params) -> str:
    """Link to the reps search page with these filters."""
    return f"{reverse('genes:reps')}?{urlencode(params)}"


def float_or_blank(value, digits=3):
    return "" if value is None else f"{value:.{digits}g}"


class RepTable(tables.Table):
    """Cluster reps matching a search (genes/rep_search.py)."""

    rep = tables.Column(verbose_name="Gene cluster")
    gene_count = tables.Column(verbose_name="Members")
    n_samples = tables.Column(verbose_name="Samples")
    mean_abundance = tables.Column(verbose_name="Mean abundance")
    max_abundance = tables.Column(verbose_name="Max abundance")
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

    def render_rep(self, value):
        return format_html('<a href="{}">{}</a>', reverse("genes:rep_detail", args=[value]),
                           value)

    def render_mean_abundance(self, value):
        return float_or_blank(value)

    def render_max_abundance(self, value):
        return float_or_blank(value)

    def render_eggnog_og(self, value):
        return format_html_join(", ", '<a href="{}">{}</a>',
                                ((reps_url(egg_og__iexact=og), og) for og in value))

    def render_pfam(self, value):
        return format_html_join(", ", '<a href="{}">{}</a>',
                                ((reps_url(pfam__iexact=p), p) for p in value))

    def render_kos(self, value):
        return format_html_join(
            ", ", '<a href="{}" title="{}">{}</a>',
            ((reverse("genes:ko_detail", args=[k["ko"]]), k["symbol"] or "", k["ko"])
             for k in value))

    def render_pathways(self, value):
        return format_html_join(
            "; ", '{} (<a href="{}">{}</a>)',
            ((p["name"], reverse("genes:ko_path_detail", args=[p["pathway"]]), p["pathway"])
             for p in value))

    def render_lineage(self, value):
        return format_html_join(
            "; ", '<a href="{}">{}</a>',
            ((reps_url(**{f"taxon__tax_{rank}__iexact": name}), name)
             for rank, name in value))

    def value_kos(self, value):
        return ";".join(k["ko"] for k in value or [])

    def value_pathways(self, value):
        return ";".join(p["pathway"] for p in value or [])

    def value_lineage(self, value):
        return "; ".join(name for _rank, name in value or [])
