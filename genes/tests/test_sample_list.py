"""Tests for the samples list (/genes/samples/), compared with direct queries."""
import csv
import io
import re

import pytest
from django.urls import reverse

from genes import duck
from genes.sample_list import DEFAULT_COLUMNS

pytestmark = pytest.mark.django_db
URL = reverse("genes:samples")


def html_of(response):
    assert response.status_code == 200
    return response.content.decode()


def sample_links(html):
    prefix = reverse("genes:sample_detail", args=["X"]).rsplit("X", 1)[0]
    return re.findall(rf'href="{re.escape(prefix)}([^/"]+)/"', html)


def count_shown(html):
    return int(re.search(r"([\d,]+) samples? found", html).group(1).replace(",", ""))


def headers(html):
    return re.findall(r"<th[^>]*>\s*(?:<a [^>]*>)?([^<]+?)\s*(?:</a>)?\s*</th>", html)


def labels():
    return {r["column_name"]: r for r in duck.query("SELECT * FROM sample_columns")}


IN_SERIES = "omit_from_time_series IS NOT TRUE"


def n_where(where, params=()):
    return duck.scalar(f"SELECT count(*) FROM samples WHERE {where}", list(params))


def test_default_page(admin_client):
    html = html_of(admin_client.get(URL))
    total = n_where(IN_SERIES)
    assert 0 < total < duck.scalar("SELECT count(*) FROM samples")
    assert count_shown(html) == total
    first = duck.query(f"SELECT sample FROM samples WHERE {IN_SERIES} "
                       "ORDER BY sample_id LIMIT 100")
    assert sample_links(html) == [r["sample"] for r in first]
    cols = labels()
    shown = headers(html)
    assert shown[0] == "Sample"
    assert "Depth (m)" in shown and "Gene clusters (count)" in shown
    assert "Depth group (m)" not in shown
    assert "Date (mm/dd/yyyy)" in shown
    date = duck.scalar(f"SELECT collection_date FROM samples WHERE {IN_SERIES} "
                       "ORDER BY sample_id LIMIT 1")
    assert f'<td class="nowrap">{date:%m/%d/%Y}</td>' in html
    assert re.search(r'<td class="nowrap"><a href="[^"]+">', html)
    assert len(shown) == len(DEFAULT_COLUMNS)
    assert f'title="{cols["depth"]["description"]}"' in html


def test_filters_match_sql(admin_client):
    one = duck.query("SELECT cruise, depth_range, filter_size_um, collection_date "
                     "FROM samples WHERE depth_range IS NOT NULL ORDER BY sample_id LIMIT 1")[0]
    cases = [
        ({"cruise": one["cruise"]}, "cruise = ?", [one["cruise"]]),
        ({"depth_range": one["depth_range"]}, "depth_range = ?", [one["depth_range"]]),
        ({"filter_size": one["filter_size_um"]}, "filter_size_um = ?", [one["filter_size_um"]]),
        ({"date_from": "2018-01-01", "date_to": "2019-12-31"},
         "collection_date BETWEEN DATE '2018-01-01' AND DATE '2019-12-31'", []),
        ({"min_depth": 100, "max_depth": 500}, "depth BETWEEN 100 AND 500", []),
        ({}, IN_SERIES, []),
        ({"time_series": "in"}, IN_SERIES, []),
        ({"time_series": "all"}, "TRUE", []),
        ({"time_series": "omitted"}, "omit_from_time_series IS TRUE", []),
        ({"cruise": one["cruise"], "filter_size": one["filter_size_um"]},
         "cruise = ? AND filter_size_um = ?", [one["cruise"], one["filter_size_um"]]),
    ]
    for params, where, values in cases:
        if "time_series" not in params:  # the default: in the time series
            where = f"({where}) AND {IN_SERIES}"
        expected = n_where(where, values)
        assert expected > 0, params
        html = admin_client.get(URL, params).content.decode()
        assert count_shown(html) == expected, params


def test_column_chooser(admin_client):
    html = html_of(admin_client.get(URL, {"cols": ["salinity", "phosphate"]}))
    assert headers(html) == ["Sample", "Salinity (PSS-78)", "Phosphate (µmol/kg)"]
    ticked = {re.search(r'value="([^"]+)"', box).group(1)
              for box in re.findall(r'<input type="checkbox"[^>]*>', html) if " checked" in box}
    assert ticked == {"salinity", "phosphate"}


def test_unknown_column_is_a_form_error(admin_client):
    html = html_of(admin_client.get(URL, {"cols": 'temp"; DROP'}))
    assert "Please fix the highlighted filters." in html


@pytest.mark.parametrize("sort,direction", [("depth", "ASC"), ("-depth", "DESC")])
def test_sort(admin_client, sort, direction):
    html = html_of(admin_client.get(URL, {"sort": sort}))
    expected = duck.query(f"SELECT sample FROM samples WHERE {IN_SERIES} "
                          f"ORDER BY depth {direction} NULLS LAST, "
                          "sample_id LIMIT 100")
    assert sample_links(html) == [r["sample"] for r in expected]


def test_unknown_sort_is_ignored(admin_client):
    assert sample_links(html_of(admin_client.get(URL, {"sort": "salinity"}))) == \
        sample_links(html_of(admin_client.get(URL)))


def test_empty_fields_are_stripped_keeping_columns(admin_client):
    response = admin_client.get(URL + "?cruise=&cols=temp&cols=ph&submit=Apply")
    assert response.status_code == 302
    assert response["Location"].endswith("?cols=temp&cols=ph")


def test_csv_has_every_column_and_filtered_row(admin_client):
    response = admin_client.get(URL, {"time_series": "omitted", "sort": "-depth",
                                      "export": "csv"})
    rows = list(csv.DictReader(io.StringIO(b"".join(response.streaming_content).decode())))
    names = [r["column_name"] for r in duck.query(
        "SELECT column_name FROM sample_columns ORDER BY position")]
    assert list(rows[0]) == names
    expected = duck.query("SELECT sample FROM samples WHERE omit_from_time_series "
                          "ORDER BY depth DESC NULLS LAST, sample_id")
    assert [r["sample"] for r in rows] == [r["sample"] for r in expected]
    assert response["Content-Disposition"].endswith('.samples.csv"')


def test_hidden_columns_are_nowhere(admin_client):
    from genes.sample_list import HIDDEN_COLUMNS
    html = html_of(admin_client.get(URL))
    for name in HIDDEN_COLUMNS:
        assert f'value="{name}"' not in html
    response = admin_client.get(URL, {"export": "csv"})
    header = b"".join(response.streaming_content).decode().splitlines()[0].split(",")
    assert not HIDDEN_COLUMNS & set(header)
    html = html_of(admin_client.get(URL, {"cols": "organism"}))
    assert "Please fix the highlighted filters." in html


def test_depth_choices_are_single_depths(admin_client):
    from genes.sample_list import SampleFilterForm
    values = [v for v, _ in SampleFilterForm().fields["depth_range"].choices if v]
    assert values and all(v.isdigit() for v in values)
    assert values == sorted(values, key=int)


@pytest.mark.parametrize("params", [{}, {"cruise": 0}, {"time_series": ""}])
def test_time_series_defaults_to_included(admin_client, params):
    if "cruise" in params:
        params = {"cruise": duck.scalar("SELECT min(cruise) FROM samples")}
    response = admin_client.get(URL, params, follow=True)
    html = html_of(response)
    selected = re.findall(r'<option value="([^"]*)"[^>]*selected[^>]*>([^<]+)</option>', html)
    assert ("in", "Included") in selected


def test_all_samples_survives_the_empty_field_redirect(admin_client):
    response = admin_client.get(URL + "?time_series=all&cruise=")
    assert response["Location"].endswith("?time_series=all")
    assert count_shown(html_of(admin_client.get(URL, {"time_series": "all"}))) == \
        duck.scalar("SELECT count(*) FROM samples")


def test_samples_group_opens_only_when_filtering(admin_client):
    for params in ({}, {"time_series": "in"}):
        closed = html_of(admin_client.get(URL, params))
        assert '<details class="filter_group"><summary>Samples</summary>' in closed
    html = html_of(admin_client.get(URL, {"time_series": "omitted"}))
    assert '<details class="filter_group" open><summary>Samples</summary>' in html
    assert 'value="Apply Filters"' in html


def test_sorting_starts_descending_except_ids_dates_cruise_depth(admin_client):
    from genes.tests.test_rep_search import sort_links
    links = sort_links(admin_client.get(URL).content.decode())
    by_field = {sort.lstrip("-"): sort for sort in links.values()}
    for field in ("sample", "collection_date", "cruise", "depth"):
        assert by_field[field] == field
    for field in ("clean_reads", "contig_count", "n_clusters", "filter_size_um"):
        assert by_field[field] == f"-{field}"
