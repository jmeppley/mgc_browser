"""The samples list: filter the release's samples and choose which columns to show.

``samples`` is tiny (1,409 rows, 0.1 MB), so every query here is fast. Column
names in SQL always come from ``sample_columns`` (the release's own list),
never from the URL: the form only accepts names in that list.
"""
from __future__ import annotations

from typing import Any

from crispy_forms.helper import FormHelper
from crispy_forms.layout import HTML, Div, Layout, Submit
from django import forms

from . import duck
from .duck_table import DuckTableData

#: Shown when the URL doesn't choose columns, in this order. Other columns,
#: when chosen, follow in the release's column order.
DEFAULT_COLUMNS = ["sample", "collection_date", "cruise", "depth", "pre_filter_size_um",
                   "filter_size_um", "clean_reads", "contig_count", "gene_count", "n_clusters"]

#: Columns not shown anywhere (list, chooser, CSV, sample page). They are listed
#: under `drop_columns` in release_build/sample_metadata.yaml, so the next build
#: leaves them out; this keeps them hidden in releases built before that.
HIDDEN_COLUMNS = {"bioproject_accession", "geo_loc_name", "env_medium", "env_local_scale",
                  "env_broad_scale", "organism"}

#: Dates in the table (the CSV keeps ISO yyyy-mm-dd). Matches the US-locale
#: date inputs; the browser draws those in the viewer's own locale.
DATE_FORMAT = "%m/%d/%Y"
DATE_FORMAT_LABEL = "mm/dd/yyyy"

#: Names for the size fractions (filter pore size in µm).
SIZE_FRACTIONS = {0.2: "cellular", 0.02: "viral"}

#: The sample filter fields (everything in the form but the columns).
FILTER_FIELDS = ["cruise", "depth_range", "filter_size", "time_series", "date_from", "date_to",
                 "min_depth", "max_depth"]

# The default is "in" (samples in the time series). "All" needs a non-empty
# value: the view drops empty fields from the URL, which would mean the default.
TIME_SERIES_DEFAULT = "in"
TIME_SERIES_CHOICES = [("in", "Included"), ("all", "All Samples"), ("omitted", "Omitted")]


def sample_columns() -> list[dict]:
    """The release's sample columns (name, label, units, description), in display
    order: the default columns first, then the rest in the release's order."""
    rows = [c for c in duck.query("SELECT column_name, display_name, units, description "
                                  "FROM sample_columns ORDER BY position")
            if c["column_name"] not in HIDDEN_COLUMNS]
    dates = {r["column_name"] for r in duck.query(
        "SELECT column_name FROM (DESCRIBE samples) WHERE column_type = 'DATE'")}
    for c in rows:
        c["is_date"] = c["column_name"] in dates
        if c["is_date"]:
            c["units"] = DATE_FORMAT_LABEL  # how the table shows them
    rank = {name: i for i, name in enumerate(DEFAULT_COLUMNS)}
    return sorted(rows, key=lambda c: rank.get(c["column_name"], len(rank)))


def column_label(col: dict) -> str:
    return f"{col['display_name']} ({col['units']})" if col["units"] else col["display_name"]


def _choices(sql: str, label=str) -> list[tuple[str, str]]:
    return [("", "Any")] + [(str(v), label(v)) for (v,) in duck.query_rows(sql)[1]
                            if v is not None]


def _size_label(value: float) -> str:
    name = SIZE_FRACTIONS.get(value)
    return f"{value:g} µm ({name})" if name else f"{value:g} µm"


class SampleFilterForm(forms.Form):
    """Sample filters (all optional, ANDed) and the columns to show."""

    cruise = forms.TypedChoiceField(label="HOT cruise", required=False, coerce=int,
                                    empty_value=None)
    depth_range = forms.ChoiceField(label="Depth (m)", required=False)
    filter_size = forms.TypedChoiceField(label="Size fraction", required=False, coerce=float,
                                         empty_value=None)
    time_series = forms.ChoiceField(label="Time series", required=False,
                                    choices=TIME_SERIES_CHOICES)
    date_from = forms.DateField(label="Date from", required=False,
                                widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(label="Date to", required=False,
                              widget=forms.DateInput(attrs={"type": "date"}))
    min_depth = forms.IntegerField(label="Min. depth (m)", required=False, min_value=0)
    max_depth = forms.IntegerField(label="Max. depth (m)", required=False, min_value=0)
    cols = forms.MultipleChoiceField(label="", required=False,
                                     widget=forms.CheckboxSelectMultiple)

    def __init__(self, data=None, *args, **kwargs):
        self.columns = sample_columns()
        available = {c["column_name"] for c in self.columns}
        # Defaults the release has (no n_clusters in a release without abundances).
        defaults = [c for c in DEFAULT_COLUMNS[1:] if c in available]  # sample is always shown
        # Without a column choice in the URL, show (and tick) the defaults.
        if data is not None and "cols" not in data:
            data = data.copy()
            data.setlist("cols", defaults)
        # Filters other than the defaults are in use: open the Samples group.
        filtering = data is not None and any(
            data.get(f) and not (f == "time_series" and data.get(f) == TIME_SERIES_DEFAULT)
            for f in FILTER_FIELDS)
        if data is not None and not data.get("time_series"):
            data = data.copy()
            data["time_series"] = TIME_SERIES_DEFAULT
        super().__init__(data, *args, **kwargs)
        self.fields["cols"].choices = [(c["column_name"], column_label(c))
                                       for c in self.columns if c["column_name"] != "sample"]
        self.fields["cols"].initial = defaults
        self.fields["time_series"].initial = TIME_SERIES_DEFAULT
        self.fields["cruise"].choices = _choices(
            "SELECT DISTINCT cruise FROM samples ORDER BY cruise")
        # Depth groups that are a single depth; ranges like "100-150" are left out.
        self.fields["depth_range"].choices = _choices(
            "SELECT DISTINCT depth_range FROM samples "
            "WHERE TRY_CAST(depth_range AS INTEGER) IS NOT NULL "
            "ORDER BY TRY_CAST(depth_range AS INTEGER)")
        self.fields["filter_size"].choices = _choices(
            "SELECT DISTINCT filter_size_um FROM samples ORDER BY filter_size_um DESC",
            _size_label)
        # The sample filters start closed, unless one is in use (so it shows).
        self.helper = FormHelper()
        self.helper.form_method = "GET"
        self.helper.form_class = "sample_filters"
        self.helper.layout = Layout(
            Submit("submit", "Apply Filters"),
            HTML(f'<details class="filter_group"{" open" if filtering else ""}>'
                 '<summary>Samples</summary>'),
            Div("cruise", "depth_range", "filter_size", "time_series", css_class="field_row"),
            Div("date_from", "date_to", "min_depth", "max_depth", css_class="field_row"),
            HTML("</details>"),
            HTML('<details class="filter_group"><summary>Columns</summary>'),
            "cols",
            HTML("</details>"),
        )

    def shown_columns(self) -> list[dict]:
        """The columns to show, sample first, in display order."""
        chosen = set(self.cleaned_data.get("cols") or DEFAULT_COLUMNS) | {"sample"}
        return [c for c in self.columns if c["column_name"] in chosen]


def _quoted(name: str) -> str:
    return 's."' + name.replace('"', '""') + '"'


def sample_filter(cleaned: dict[str, Any] | None) -> tuple[str, list]:
    """WHERE clause (or "") and its parameters for the form's filters."""
    cleaned = cleaned or {}
    terms, params = [], []
    simple = [("cruise", "s.cruise = ?"), ("depth_range", "s.depth_range = ?"),
              ("filter_size", "s.filter_size_um = ?"),
              ("date_from", "s.collection_date >= ?"), ("date_to", "s.collection_date <= ?"),
              ("min_depth", "s.depth >= ?"), ("max_depth", "s.depth <= ?")]
    for field, sql in simple:
        value = cleaned.get(field)
        if value not in (None, ""):
            terms.append(sql)
            params.append(value)
    time_series = cleaned.get("time_series") or TIME_SERIES_DEFAULT
    if time_series == "in":
        terms.append("s.omit_from_time_series IS NOT TRUE")
    elif time_series == "omitted":
        terms.append("s.omit_from_time_series IS TRUE")
    return (f"WHERE {' AND '.join(terms)}" if terms else ""), params


def sample_table_data(cleaned: dict[str, Any] | None, columns: list[dict]) -> DuckTableData:
    """The filtered samples with the given columns, sortable by any of them."""
    where, params = sample_filter(cleaned)
    names = [c["column_name"] for c in columns]
    return DuckTableData(
        from_sql=f"FROM samples s {where}",
        columns=", ".join(["s.sample_id"] + [_quoted(n) for n in names if n != "sample_id"]),
        params=params,
        orderable={n: _quoted(n) for n in names},
        default_order="s.sample_id",
        tiebreak="s.sample_id",
    )


def export_rows(data: DuckTableData) -> tuple[list[str], list[tuple]]:
    """Every column of the filtered samples, in the table's current order."""
    names = [c["column_name"] for c in duck.query(
        "SELECT column_name FROM sample_columns ORDER BY position")
        if c["column_name"] not in HIDDEN_COLUMNS]
    select = ", ".join(_quoted(n) for n in names)
    return duck.query_rows(f"SELECT {select} {data.from_sql} {data.order_clause()}",
                           data.params)
