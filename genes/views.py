"""Views for the MGC gene-cluster explorer.

Pages read the scientific data through genes/duck.py. Pages that still need
porting from the old ORM version render a placeholder (see NotPortedView), so
that their URLs and the links to them keep working in the meantime.
"""
import csv
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import HttpResponseBadRequest, StreamingHttpResponse
from django.shortcuts import redirect, render
from django.views import View
from django_tables2 import RequestConfig

from . import duck
from .rep_search import RepSearchForm, export_rows, rep_table_data
from .tables import RepTable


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


# --- helpers ------------------------------------------------------------------

def export_filename(what: str, ext: str = "csv") -> str:
    """e.g. aloha.3.1.0.reps.csv"""
    return f"{settings.CATALOG_NAME}.{duck.release().get('version', '')}.{what}.{ext}".lower()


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
