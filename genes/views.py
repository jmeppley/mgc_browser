"""Views for the MGC gene-cluster explorer.

Pages read the scientific data through genes/duck.py. Pages that still need
porting from the old ORM version render a placeholder (see NotPortedView), so
that their URLs and the links to them keep working in the meantime.
"""
import csv
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpResponseBadRequest, StreamingHttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View
from django_tables2 import RequestConfig

from . import detail, duck
from . import contig_search, kegg, sample_list
from .rep_search import (RepSearchForm, abundance_export, abundance_row_count, clean_family,
                         clean_pathway, export_rows, rep_table_data)
from .svg import gene_map
from .tables import (ContigGeneTable, ContigTable, MemberTable, PathwayKoTable, RepTable,
                     SampleRepTable, sample_table)


@login_not_required
def about(request):
    """Landing page with links to the main pages."""
    return render(request, "genes/about.html")


class NotPortedView(View):
    """Placeholder for a page that hasn't been ported to DuckDB yet."""

    page = ""

    def get(self, request, *args, **kwargs):
        return render(request, "genes/not_ported.html",
                      {"page": self.page, "args": kwargs}, status=501)


def not_ported(page: str):
    return NotPortedView.as_view(page=page)


# --- gene clusters (cluster reps) ---------------------------------------------

#: Largest search result offered as a CSV download (bigger ones: export jobs).
CSV_EXPORT_LIMIT = 100_000


def rep_search(request):
    """URL: /genes/reps/  Filter cluster reps by function, taxonomy and abundance.

    GET parameters are the form's fields (see genes/rep_search.py), plus
    django-tables2's ``sort`` and ``page``. ``?export=csv`` downloads the whole
    result (in the current sort order) when it has at most CSV_EXPORT_LIMIT rows.
    """
    # The form submits every field; drop the empty ones (and the button) so
    # result URLs are short enough to read, bookmark and share.
    trimmed = {k: v for k, v in request.GET.items() if v.strip() and k != "submit"}
    if len(trimmed) != len(request.GET):
        return redirect(f"{request.path}?{urlencode(trimmed)}" if trimmed else request.path)

    form = RepSearchForm(request.GET or None)
    context = {"form": form, "csv_limit": CSV_EXPORT_LIMIT}
    if form.is_bound and not form.is_valid():
        context["error_message"] = "Please fix the highlighted filters."
        return render(request, "genes/cluster_rep.html", context)

    try:
        data = rep_table_data(form.cleaned_data if form.is_bound else None)
        table = RepTable(data)
        # Taxon and family links keep this search's filters and sort.
        table.link_params = {k: v for k, v in request.GET.items() if k not in ("page", "export")}
        RequestConfig(request, paginate={"per_page": 25}).configure(table)
        count = len(data)
        if request.GET.get("export") == "csv":
            if count > CSV_EXPORT_LIMIT:
                return HttpResponseBadRequest(
                    f"{count:,} gene clusters match; downloads are limited to "
                    f"{CSV_EXPORT_LIMIT:,}. Narrow the search.")
            return csv_response(*export_rows(data), filename=export_filename("reps"))
    except duck.QueryTimeout:
        context["error_message"] = (
            "This search took too long and was stopped. Try adding more filters.")
        return render(request, "genes/cluster_rep.html", context)

    context.update(table=table, count=count,
                   csv_query=query_with(request, export="csv", page=None))
    return render(request, "genes/cluster_rep.html", context)


#: Largest abundance download (rows = reps x samples they occur in). A CSV row is
#: ~75 bytes, so ~750 MB; 5M rows took ~14 s locally. Bigger ones will be export jobs.
ABUNDANCE_EXPORT_ROW_LIMIT = 10_000_000
#: Seconds an abundance download may take, query and streaming included.
ABUNDANCE_EXPORT_TIMEOUT = 600


def rep_abundances(request):
    """URL: /genes/rep_abundances/  CSV of the per-sample abundances (Sample, Cluster,
    Abundance) of a reps search's clusters; takes the reps search's GET parameters.

    Up to CSV_EXPORT_LIMIT clusters (as for the reps CSV) and
    ABUNDANCE_EXPORT_ROW_LIMIT rows. Rows are streamed, so memory stays small.
    404 if the release has no abundances (built with --no-abundances).
    """
    if not duck.has_abundance():
        raise Http404("This copy of the catalog was built without abundances.")
    form = RepSearchForm(request.GET or None)
    if form.is_bound and not form.is_valid():
        return HttpResponseBadRequest("Invalid search filters.")
    cleaned = form.cleaned_data if form.is_bound else None
    try:
        count = len(rep_table_data(cleaned))
        if count > CSV_EXPORT_LIMIT:
            return HttpResponseBadRequest(
                f"{count:,} gene clusters match; abundance downloads are limited to "
                f"{CSV_EXPORT_LIMIT:,} clusters. Narrow the search.")
        n_rows = abundance_row_count(cleaned)
        if n_rows > ABUNDANCE_EXPORT_ROW_LIMIT:
            return HttpResponseBadRequest(
                f"These {count:,} gene clusters have {n_rows:,} abundance values; downloads "
                f"are limited to {ABUNDANCE_EXPORT_ROW_LIMIT:,}. Narrow the search.")
        export = abundance_export(cleaned)
        if export is None:
            columns, rows = ["Sample", "Cluster", "Abundance"], iter(())
        else:
            columns, rows = duck.stream_rows(*export, timeout=ABUNDANCE_EXPORT_TIMEOUT)
    except duck.QueryTimeout:
        return render(request, "genes/cluster_rep.html",
                      {"form": form, "csv_limit": CSV_EXPORT_LIMIT,
                       "error_message": "This download took too long and was stopped. "
                                        "Try adding more filters."})
    return csv_response(columns, rows, filename=export_filename("abundances"))


def samples(request):
    """URL: /genes/samples/  The release's samples: filters, column chooser, CSV.

    ``?export=csv`` downloads every column of the filtered samples (at most a
    few thousand rows, so no cap).
    """
    # Drop empty fields (and the button), keeping repeated values (cols).
    pairs = [(k, v) for k, values in request.GET.lists() for v in values]
    trimmed = [(k, v) for k, v in pairs if v.strip() and k != "submit"]
    if len(trimmed) != len(pairs):
        return redirect(f"{request.path}?{urlencode(trimmed)}" if trimmed else request.path)

    try:
        form = sample_list.SampleFilterForm(request.GET or None)
        context = {"form": form}
        if form.is_bound and not form.is_valid():
            context["error_message"] = "Please fix the highlighted filters."
            return render(request, "contigs/samples.html", context)
        cleaned = form.cleaned_data if form.is_bound else None
        columns = form.shown_columns() if form.is_bound else [
            c for c in form.columns if c["column_name"] in sample_list.DEFAULT_COLUMNS]
        data = sample_list.sample_table_data(cleaned, columns)
        table = sample_table(data, columns)
        RequestConfig(request, paginate={"per_page": 100}).configure(table)
        if request.GET.get("export") == "csv":
            return csv_response(*sample_list.export_rows(data),
                                filename=export_filename("samples"))
        context.update(table=table, count=len(data),
                       csv_query=query_with(request, export="csv", page=None))
    except duck.QueryTimeout:
        context = {"error_message": TIMEOUT_MESSAGE}
    return render(request, "contigs/samples.html", context)


def contigs(request):
    """URL: /genes/contigs/  Contigs carrying functions A AND B, with contig
    filters (see genes/contig_search.py); every contig when nothing is filtered. ``?export=csv`` downloads the
    result (up to CSV_EXPORT_LIMIT contigs) with the matching genes. The old
    page's ``contig_ogs_filter=COG1,COG2`` redirects to the equivalent slots.
    """
    pairs = [(k, v) for k, values in request.GET.lists() for v in values]
    if "contig_ogs_filter" in request.GET:
        pairs = [(k, v) for k, v in pairs if k != "contig_ogs_filter"] + \
            contig_search.legacy_params(request.GET["contig_ogs_filter"])
        return redirect(f"{request.path}?{urlencode(pairs)}" if pairs else request.path)
    trimmed = [(k, v) for k, v in pairs if v.strip() and k != "submit"]
    if len(trimmed) != len(pairs):
        return redirect(f"{request.path}?{urlencode(trimmed)}" if trimmed else request.path)

    form = contig_search.ContigSearchForm(request.GET or None)
    context = {"form": form, "csv_limit": CSV_EXPORT_LIMIT}
    if form.is_bound and not form.is_valid():
        context["error_message"] = "Please fix the highlighted filters."
        return render(request, "contigs/index.html", context)
    try:
        search = form.search()
        data = contig_search.contig_table_data(search)
        table = ContigTable(data, exclude=[] if search.slots else ["matches"])
        RequestConfig(request, paginate={"per_page": 25}).configure(table)
        count = len(data)
        if request.GET.get("export") == "csv":
            if count > CSV_EXPORT_LIMIT:
                return HttpResponseBadRequest(
                    f"{count:,} contigs match; downloads are limited to "
                    f"{CSV_EXPORT_LIMIT:,}. Narrow the search.")
            return csv_response(*contig_search.export_rows(data, search),
                                filename=export_filename("contigs"))
    except duck.QueryTimeout:
        context["error_message"] = (
            "This search took too long and was stopped. Try adding more filters.")
        return render(request, "contigs/index.html", context)
    context.update(table=table, count=count, unknown=search.unknown,
                   csv_query=query_with(request, export="csv", page=None))
    return render(request, "contigs/index.html", context)


# --- KEGG KO and pathway pages ---------------------------------------------------

def _cluster_table(request, filters: dict, what: str):
    """The reps search's table for ``filters`` (search field -> value), with the
    context for the count, CSV and "Refine in search" links. Returns (context,
    response): response is the CSV download if one was asked for."""
    data = rep_table_data(filters)
    table = RepTable(data)
    RequestConfig(request, paginate={"per_page": 25}).configure(table)
    count = len(data)
    context = {"table": table, "count": count, "csv_limit": CSV_EXPORT_LIMIT,
               "csv_query": query_with(request, export="csv", page=None),
               "search_url": f"{reverse('genes:reps')}?{urlencode(filters)}"}
    if request.GET.get("export") == "csv":
        if count > CSV_EXPORT_LIMIT:
            return context, HttpResponseBadRequest(
                f"{count:,} gene clusters match; downloads are limited to "
                f"{CSV_EXPORT_LIMIT:,}. Use the reps search to narrow them.")
        return context, csv_response(*export_rows(data), filename=export_filename(what))
    return context, None


def ko_detail(request, ko):
    """URL: /genes/ko/<ko>/  A KEGG KO: names, pathways and its gene clusters."""
    canonical = clean_family(ko).upper()
    if canonical != ko:
        return redirect("genes:ko_detail", canonical)
    context = {"ko_id": ko}
    try:
        context["ko"] = _or_404(kegg.ko_detail(ko), "KEGG KO")
        tables_context, response = _cluster_table(
            request, {"kegg_ko_set__ko__iexact": ko}, f"ko.{ko}")
        if response:
            return response
        context.update(tables_context)
    except duck.QueryTimeout:
        context["error_message"] = TIMEOUT_MESSAGE
    return render(request, "genes/ko.html", context)


def pathway_detail(request, pathway):
    """URL: /genes/path/<pathway>/  A KEGG pathway: its KOs (with cluster counts)
    and the gene clusters carrying any of them. map/path: ids redirect to ko ids."""
    canonical = clean_pathway(pathway)
    if canonical != pathway:
        return redirect("genes:ko_path_detail", canonical)
    context = {"pathway_id": pathway}
    try:
        info = _or_404(kegg.pathway_detail(pathway), "KEGG pathway")
        context["pathway"] = info
        ko_table = PathwayKoTable(kegg.pathway_kos_data(pathway, info["n_kos"]))
        RequestConfig(request, paginate={"per_page": 20}).configure(ko_table)
        tables_context, response = _cluster_table(
            request, {"kegg_pathway__iexact": pathway}, f"pathway.{pathway}")
        if response:
            return response
        context.update(tables_context, ko_table=ko_table)
    except duck.QueryTimeout:
        context["error_message"] = TIMEOUT_MESSAGE
    return render(request, "genes/ko_path.html", context)


# --- detail pages ---------------------------------------------------------------

def _or_404(value, what: str):
    if value is None:
        raise Http404(f"{what} not found in this release")
    return value


TIMEOUT_MESSAGE = "This page took too long to load and was stopped."


def rep_detail(request, rep):
    """URL: /genes/gene/<rep>/  One gene cluster: annotations and member genes.

    ``?export=members`` downloads all members (up to CSV_EXPORT_LIMIT).
    """
    rep_id = _or_404(duck.rep_id(rep), "Gene cluster")
    context = {"rep_id_str": rep, "csv_limit": CSV_EXPORT_LIMIT}
    try:
        context["rep"] = _or_404(detail.rep_detail(rep_id), "Gene cluster")
        data = detail.rep_members_data(rep_id, rep)
        count = len(data)
        if request.GET.get("export") == "members":
            if count > CSV_EXPORT_LIMIT:
                return HttpResponseBadRequest(
                    f"This cluster has {count:,} members; downloads are limited to "
                    f"{CSV_EXPORT_LIMIT:,}.")
            return csv_response(*detail.member_export_rows(rep_id),
                                filename=export_filename(f"{rep}.members"))
        table = MemberTable(data)
        RequestConfig(request, paginate={"per_page": 25}).configure(table)
        context.update(table=table, count=count,
                       csv_query=query_with(request, export="members", page=None))
    except duck.QueryTimeout:
        context["error_message"] = TIMEOUT_MESSAGE
    return render(request, "genes/detail.html", context)


def contig_detail(request, contig):
    """URL: /genes/contig/<contig>/  One contig: its sample, a gene map and its genes.

    ``?export=genes`` downloads the gene table.
    """
    contig_id = _or_404(duck.contig_id(contig), "Contig")
    context = {}
    try:
        info = _or_404(detail.contig_detail(contig_id), "Contig")
        genes = detail.contig_genes(contig_id, contig)
        if request.GET.get("export") == "genes":
            return csv_response(*detail.contig_gene_export_rows(genes),
                                filename=export_filename(f"{contig}.genes"))
        table = ContigGeneTable(genes)
        RequestConfig(request, paginate={"per_page": 100}).configure(table)
        context.update(
            contig=info, table=table, n_genes=len(genes),
            gene_map=gene_map(info["length"], genes,
                              href=lambda g: reverse("genes:rep_detail", args=[g["rep"]])
                              if g["rep"] else ""),
            csv_query=query_with(request, export="genes", page=None))
    except duck.QueryTimeout:
        context.update(contig={"contig": contig}, error_message=TIMEOUT_MESSAGE)
    return render(request, "contigs/detail.html", context)


def sample_detail(request, sample):
    """URL: /genes/sample/<sample>/  One sample: metadata and the clusters found in it."""
    sample_id = _or_404(duck.sample_id(sample), "Sample")
    context = {}
    try:
        context["sample"] = _or_404(detail.sample_detail(sample_id), "Sample")
        if duck.has_abundance():  # else no abundance_by_sample (--no-abundances)
            data = detail.sample_reps_data(sample_id, context["sample"]["n_clusters"])
            table = SampleRepTable(data)
            RequestConfig(request, paginate={"per_page": 25}).configure(table)
            context.update(table=table, count=len(data))
    except duck.QueryTimeout:
        context.setdefault("sample", {"sample": sample, "metadata": []})
        context["error_message"] = TIMEOUT_MESSAGE
    return render(request, "contigs/sample.html", context)


# --- helpers ------------------------------------------------------------------

def export_filename(what: str, ext: str = "csv") -> str:
    """e.g. aloha.3.1.0.reps.csv (``what`` keeps its case: it may hold an id)."""
    return f"{settings.CATALOG_NAME.lower()}.{duck.release().get('version', '')}.{what}.{ext}"


def query_with(request, **changes) -> str:
    """The request's query string with some parameters changed (None removes one)."""
    params = request.GET.copy()
    for key, value in changes.items():
        if value is None:
            params.pop(key, None)
        else:
            params[key] = value
    return params.urlencode()


class _Echo:
    """File-like object whose write() returns the value, for streaming csv.writer."""

    def write(self, value):
        return value


def csv_response(columns, rows, filename: str) -> StreamingHttpResponse:
    writer = csv.writer(_Echo())

    def lines():
        yield writer.writerow(columns)
        for row in rows:
            yield writer.writerow(row)

    response = StreamingHttpResponse(lines(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
