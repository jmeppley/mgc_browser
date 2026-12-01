"""Tests for the gene-cluster (reps) search: filters, sorting, paging, export.

Each filter's result is compared with an independent query written directly
against the release tables, so the tests check the filter logic rather than
repeat it.
"""
import csv
import io
import re

import pytest
from django.urls import reverse

from genes import duck, views
from genes.rep_search import build_rep_filter, rep_table_data

pytestmark = pytest.mark.django_db
URL = reverse("genes:reps")


# --- helpers ----------------------------------------------------------------

def search_ids(**filters):
    """rep strings matched by build_rep_filter for these cleaned values."""
    data = rep_table_data(filters)
    return {r["rep"] for r in data.fetch(0, len(data))}


def expected(sql, params=()):
    return {r[0] for r in duck.query_rows(f"SELECT r.rep FROM reps r {sql}", list(params))[1]}


def family_reps(source, family):
    return expected("JOIN rep_families f USING (rep_id) WHERE f.source = ? AND f.family = ?",
                    [source, family])


def common_family(source):
    """The family with the most reps in this source (so tests have something to find)."""
    return duck.scalar("SELECT family FROM rep_families WHERE source = ? "
                       "GROUP BY family ORDER BY count(*) DESC, family LIMIT 1", [source])


def page_reps(response):
    return re.findall(r'href="/genes/gene/([^/]+)/"', response.content.decode())


def page_count(response):
    m = re.search(r"([\d,]+) gene clusters? found", response.content.decode())
    return int(m.group(1).replace(",", ""))


# --- filters ------------------------------------------------------------------

def test_no_filter_returns_every_rep_in_rep_id_order():
    data = rep_table_data({})
    assert len(data) == duck.scalar("SELECT count(*) FROM reps")
    ids = [r["rep_id"] for r in data.fetch(0, 50)]
    assert ids == sorted(ids)


@pytest.mark.parametrize("field,source", [
    ("kegg_ko_set__ko__iexact", "kegg"), ("egg_og__iexact", "eggnog_og"),
    ("pfam__iexact", "pfam"), ("tigrfam__iexact", "tigrfam"), ("cazy__iexact", "cazy"),
])
def test_family_filters(field, source):
    family = common_family(source)
    found = search_ids(**{field: family})
    assert found and found == family_reps(source, family)


def test_ko_prefix_is_stripped():
    ko = common_family("kegg")
    assert search_ids(kegg_ko_set__ko__iexact=f"ko:{ko}") == family_reps("kegg", ko)


def test_pfam_falls_back_to_case_insensitive():
    pfam = duck.scalar("SELECT family FROM rep_families WHERE source = 'pfam' "
                       "AND family <> upper(family) LIMIT 1")
    assert search_ids(pfam__iexact=pfam.upper()) == family_reps("pfam", pfam)


def test_unknown_family_matches_nothing():
    assert search_ids(kegg_ko_set__ko__iexact="K99999") == set()


def test_description_contains_is_case_insensitive():
    found = search_ids(egg_desc__icontains="KINASE")
    assert found and found == expected("WHERE lower(r.eggnog_desc) LIKE '%kinase%'")


def taxa_join(where):
    return f"JOIN taxa t ON t.taxon_id = r.taxon_id WHERE {where}"


def test_genus_exact():
    genus = duck.scalar("SELECT t.genus FROM reps r JOIN taxa t USING (taxon_id) "
                        "WHERE t.genus IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC LIMIT 1")
    found = search_ids(taxon__tax_genus__iexact=genus.lower())
    assert found and found == expected(taxa_join("lower(t.genus) = lower(?)"), [genus])


def test_phylum_contains_and_combined_ranks():
    found = search_ids(taxon__tax_phylum__icontains="PSEUDOMONAD")
    assert found and found == expected(taxa_join("contains(lower(t.phylum), 'pseudomonad')"))
    gamma = search_ids(taxon__tax_phylum__icontains="pseudomonad",
                       taxon__tax_class__iexact="gammaproteobacteria")
    assert gamma == expected(taxa_join("contains(lower(t.phylum), 'pseudomonad') "
                                       "AND t.class = 'Gammaproteobacteria'"))
    assert gamma and gamma <= found
    # ranks that contradict each other match nothing
    assert not search_ids(taxon__tax_phylum__iexact="Poribacteria",
                          taxon__tax_class__iexact="Gammaproteobacteria")


RANKS_SQL = ["domain", "phylum", "class", '"order"', "family", "genus", "species"]


def any_rank(test):
    """taxa condition: ``test`` (with {c} for the column) holds at some rank."""
    return "(" + " OR ".join(test.format(c=f"t.{c}") for c in RANKS_SQL) + ")"


@pytest.mark.parametrize("rank", ["phylum", "class", "family", "genus"])
def test_taxon_box_matches_any_rank_exactly(rank):
    name = duck.scalar(f'SELECT t."{rank}" FROM reps r JOIN taxa t USING (taxon_id) '
                       f'WHERE t."{rank}" IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC LIMIT 1')
    found = search_ids(taxon=name.upper())
    assert found and found == expected(taxa_join(any_rank("lower({c}) = lower(?)")),
                                       [name] * 7)
    assert search_ids(**{f"taxon__tax_{rank}__iexact": name}) <= found


def test_taxon_box_falls_back_to_contains():
    # a GTDB-style suffixed name, searched without its suffix
    genus = duck.scalar("SELECT genus FROM taxa WHERE n_reps > 0 AND regexp_matches(genus, "
                        "'^[A-Za-z]+_[A-Z]$') ORDER BY genus LIMIT 1")
    stem = genus.split("_")[0]
    exact = expected(taxa_join(any_rank("lower({c}) = lower(?)")), [stem] * 7)
    found = search_ids(taxon=stem)
    if exact:  # the stem is a taxon of its own: exact match wins
        assert found == exact
    else:
        assert found == expected(taxa_join(any_rank("contains(lower({c}), lower(?))")),
                                 [stem] * 7)
        assert expected(taxa_join("t.genus = ?"), [genus]) <= found


def test_taxon_box_ands_with_rank_fields_and_unknown_matches_nothing():
    row = duck.query("SELECT t.phylum, t.class FROM reps r JOIN taxa t USING (taxon_id) "
                     "WHERE t.class IS NOT NULL GROUP BY ALL ORDER BY count(*) DESC LIMIT 1")[0]
    assert search_ids(taxon=row["class"], taxon__tax_phylum__iexact=row["phylum"]) == \
        expected(taxa_join("t.class = ? AND t.phylum = ?"), [row["class"], row["phylum"]])
    assert build_rep_filter({"taxon": "Nosuchtaxonanywhere"}) is None


def test_form_shows_taxon_box_and_only_rank_fields_in_the_url(admin_client):
    html = admin_client.get(URL).content.decode()
    assert 'name="taxon"' in html
    assert re.search(r'Taxon \(any rank\) <span class="glyphicon glyphicon-info-sign info_icon" '
                     r'tabindex="0" title="A taxon name at any rank', html)
    assert "help" not in re.search(r'name="taxon".*?</div>\s*</div>', html, re.S).group(0)
    assert re.search(r'<input type="hidden" name="taxon__tax_genus__iexact"', html)
    html = admin_client.get(URL, {"taxon__tax_genus__iexact": "X"}).content.decode()
    assert re.search(r'<input type="text" name="taxon__tax_genus__iexact"[^>]*value="X"', html)
    assert re.search(r'<input type="hidden" name="taxon__tax_class__iexact"', html)


def test_many_taxon_ranges_use_taxon_join(monkeypatch):
    monkeypatch.setattr("genes.rep_search.MAX_RANGES", 0)
    assert search_ids(taxon__tax_domain__iexact="Bacteria") == \
        expected(taxa_join("t.domain = 'Bacteria'"))


def test_unknown_taxon_matches_nothing_without_querying_reps():
    assert build_rep_filter({"taxon__tax_genus__iexact": "Nosuchgenus"}) is None
    assert len(rep_table_data({"taxon__tax_genus__iexact": "Nosuchgenus"})) == 0


def test_abundance_thresholds_and_combined_filters():
    found = search_ids(min_samples=100, min_max_abundance=1.0)
    assert found and found == expected("WHERE r.n_samples >= 100 AND r.max_abundance >= 1.0")
    pfam = common_family("pfam")
    combined = search_ids(pfam__iexact=pfam, min_samples=100)
    assert combined == family_reps("pfam", pfam) & expected("WHERE r.n_samples >= 100")


# --- the page -------------------------------------------------------------------

def test_page_shows_count_and_first_25(admin_client):
    response = admin_client.get(URL)
    assert response.status_code == 200
    assert page_count(response) == duck.scalar("SELECT count(*) FROM reps")
    assert page_reps(response) == [r["rep"] for r in rep_table_data({}).fetch(0, 25)]


def test_old_style_links_still_work(admin_client):
    og = common_family("eggnog_og")
    response = admin_client.get(URL, {"egg_og__iexact": og})
    assert page_count(response) == len(family_reps("eggnog_og", og))


@pytest.mark.parametrize("column", ["gene_count", "n_samples", "mean_abundance",
                                    "max_abundance", "top_hit_score", "rep"])
@pytest.mark.parametrize("descending", [False, True])
def test_sorting(admin_client, column, descending):
    response = admin_client.get(URL, {"sort": ("-" if descending else "") + column})
    shown = page_reps(response)
    order = "DESC" if descending else "ASC"
    assert shown == [r[0] for r in duck.query_rows(
        f"SELECT rep FROM reps ORDER BY {column} {order} NULLS LAST, rep_id LIMIT 25")[1]]


@pytest.mark.parametrize("sort", ["-n_samples", "gene_count", "-top_hit_score", ""])
def test_two_step_pages_match_one_step(sort):
    """The key-first page fetch returns exactly what the plain query would."""
    data = rep_table_data({"pfam__iexact": common_family("pfam")})
    if sort:
        data.order_by([sort])
    for offset in (0, 7):
        plain = duck.query(f"{data.sql()} LIMIT ? OFFSET ?", data.params + [10, offset])
        assert [r["rep"] for r in data.fetch(offset, 10)] == [r["rep"] for r in plain]
    assert ("IN (SELECT r.rep_id" in data.page_sql()) == bool(sort)


def test_unfiltered_pages_are_rep_id_ranges():
    from genes.rep_search import AllRepsData
    data = rep_table_data({})
    assert isinstance(data, AllRepsData)
    assert not isinstance(rep_table_data({"min_samples": 0}), AllRepsData)
    n = duck.scalar("SELECT count(*) FROM reps")
    assert len(data) == n == duck.scalar("SELECT max(rep_id) FROM reps")
    for offset in (0, 7, n - 3):
        plain = duck.query(f"{data.sql()} LIMIT ? OFFSET ?", [3, offset])
        page = data.fetch(offset, 3)
        assert [r["rep"] for r in page] == [r["rep"] for r in plain]
        assert all("lineage" in r for r in page)  # enriched like other pages
    data.order_by(["-n_samples"])
    assert [r["rep"] for r in data.fetch(0, 3)] == [r[0] for r in duck.query_rows(
        "SELECT rep FROM reps ORDER BY n_samples DESC NULLS LAST, rep_id LIMIT 3")[1]]


def test_deep_pages_fetch_keys_first(monkeypatch):
    """Past DEEP_ROWS the default order also fetches keys first (DuckDB's top-N
    stops early only for shallow pages), and the rows are the same."""
    from genes.duck_table import DuckTableData
    monkeypatch.setattr(DuckTableData, "DEEP_ROWS", 5)
    data = rep_table_data({"min_samples": 0})  # filtered: not AllRepsData
    seen = []
    real_query = duck.query
    monkeypatch.setattr(duck, "query", lambda sql, *a, **k: seen.append(sql) or real_query(sql, *a, **k))
    for offset in (0, 7, len(data) - 3):
        plain = real_query(f"{data.sql()} LIMIT ? OFFSET ?", data.params + [3, offset])
        assert [r["rep"] for r in data.fetch(offset, 3)] == [r["rep"] for r in plain]
    page_queries = [q for q in seen if "LIMIT ? OFFSET ?" in q]
    assert ["IN (SELECT r.rep_id" in q for q in page_queries] == [False, True, True]


def test_unknown_sort_is_ignored(admin_client):
    response = admin_client.get(URL, {"sort": "rep_id; DROP TABLE reps"})
    assert response.status_code == 200
    assert page_reps(response) == [r["rep"] for r in rep_table_data({}).fetch(0, 25)]


def test_page_two_continues_page_one(admin_client):
    first = page_reps(admin_client.get(URL, {"sort": "-n_samples"}))
    second = page_reps(admin_client.get(URL, {"sort": "-n_samples", "page": 2}))
    expected_50 = [r[0] for r in duck.query_rows(
        "SELECT rep FROM reps ORDER BY n_samples DESC NULLS LAST, rep_id LIMIT 50")[1]]
    assert first + second == expected_50


@pytest.mark.parametrize("field", ["egg_og__iexact", "egg_desc__icontains",
                                   "kegg_ko_set__ko__iexact", "pfam__iexact",
                                   "taxon__tax_genus__iexact", "taxon__tax_species__icontains"])
def test_injection_strings_are_harmless(admin_client, field):
    response = admin_client.get(URL, {field: "x' OR '1'='1"})
    assert response.status_code == 200
    assert page_count(response) == 0


def test_invalid_number_shows_form_error(admin_client):
    response = admin_client.get(URL, {"min_samples": "lots"})
    assert response.status_code == 200
    assert b"fix the highlighted filters" in response.content


def test_links_add_a_filter_and_keep_the_search(admin_client):
    """Taxon, OG, Pfam, KO and pathway links on the reps page add their filter to
    the current filters and sort (the page number is dropped)."""
    from urllib.parse import parse_qs, urlparse
    rep = duck.query("SELECT r.rep, t.genus, r.kegg[1] AS ko, r.eggnog_og[1] AS og "
                     "FROM reps r JOIN taxa t USING (taxon_id) "
                     "WHERE t.genus IS NOT NULL AND len(r.kegg) > 0 AND len(r.eggnog_og) > 0 "
                     "AND r.kegg[1] IN (SELECT ko FROM kegg_ko_pathway) LIMIT 1")[0]
    pathway = duck.scalar("SELECT pathway FROM kegg_ko_pathway WHERE ko = ? LIMIT 1", [rep["ko"]])
    search = {"kegg_ko_set__ko__iexact": rep["ko"], "min_samples": "0", "sort": "-n_samples"}
    html = admin_client.get(URL, {**search, "page": "1"}).content.decode()
    links = [parse_qs(urlparse(h.replace("&amp;", "&")).query)
             for h in re.findall(r'href="(/genes/reps/\?[^"]+)"', html)]

    def link_with(field, value):
        found = [q for q in links if q.get(field) == [value] and "sort" in q]
        assert found, (field, value)
        return found[0]

    for field, value in [("taxon__tax_genus__iexact", rep["genus"]), ("egg_og__iexact", rep["og"]),
                         ("kegg_pathway__iexact", pathway)]:
        query = link_with(field, value)
        assert query["kegg_ko_set__ko__iexact"] == [rep["ko"]] and query["min_samples"] == ["0"]
        assert query["sort"] == ["-n_samples"] and "page" not in query
    assert link_with("kegg_ko_set__ko__iexact", rep["ko"])  # the KO itself: same search


def test_ko_page_links_still_open_ko_and_pathway_pages(admin_client):
    rep = duck.query("SELECT r.kegg[1] AS ko FROM reps r WHERE len(r.kegg) > 0 AND r.kegg[1] IN "
                     "(SELECT ko FROM kegg_ko_pathway) LIMIT 1")[0]
    html = admin_client.get(reverse("genes:ko_detail", args=[rep["ko"]])).content.decode()
    assert f'href="/genes/ko/{rep["ko"]}/"' in html
    pathway = duck.scalar("SELECT pathway FROM kegg_ko_pathway WHERE ko = ? LIMIT 1", [rep["ko"]])
    assert f'href="/genes/path/{pathway}/"' in html


def sort_links(html):
    """Header text -> its sort parameter."""
    return {re.sub(r"<[^>]+>", "", text).strip(): sort for sort, text in re.findall(
        r'<th[^>]*>\s*<a href="\?(?:[^"]*&amp;)?sort=([^"&]+)[^"]*">(.*?)</a>', html, re.S)}


def test_sorting_starts_descending_except_the_cluster_id(admin_client):
    links = sort_links(admin_client.get(URL).content.decode())
    assert links["Gene cluster"] == "rep"
    for header, field in [("Members", "gene_count"), ("Samples", "n_samples"),
                          ("Mean abundance", "mean_abundance"), ("Top hit score", "top_hit_score")]:
        assert links[header] == f"-{field}"
    # a new sort starts at page 1 (other parameters stay)
    html = admin_client.get(URL, {"pfam__iexact": common_family("pfam"), "page": 2}).content.decode()
    headers = re.findall(r'<th[^>]*>\s*<a href="([^"]+)"', html)
    assert headers and all("page=" not in h and "pfam__iexact=" in h for h in headers)
    # once sorted descending, the header toggles to ascending
    assert sort_links(admin_client.get(URL, {"sort": "-n_samples"}).content.decode())[
        "Samples"] == "n_samples"


# --- CSV export# --- CSV export -------------------------------------------------------------------

def test_csv_export(admin_client):
    pfam = common_family("pfam")
    response = admin_client.get(URL, {"pfam__iexact": pfam, "export": "csv",
                                      "sort": "-n_samples"})
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="aloha.test.reps.csv"'
    rows = list(csv.DictReader(io.StringIO(b"".join(response.streaming_content).decode())))
    assert {r["rep"] for r in rows} == family_reps("pfam", pfam)
    assert all(pfam in r["pfam"].split(";") for r in rows)
    samples = [int(r["n_samples"]) for r in rows]
    assert samples == sorted(samples, reverse=True)


def test_csv_export_over_the_cap_is_refused(admin_client, monkeypatch):
    monkeypatch.setattr(views, "CSV_EXPORT_LIMIT", 10)
    page = admin_client.get(URL)
    assert b"Download table (CSV)" not in page.content
    assert b"narrow the search" in page.content
    assert admin_client.get(URL, {"export": "csv"}).status_code == 400


# --- abundance download -------------------------------------------------------------

ABUNDS = reverse("genes:abunds")


def abundance_csv(response):
    assert response.status_code == 200
    return list(csv.reader(io.StringIO(b"".join(response.streaming_content).decode())))


def test_abundance_download(admin_client):
    pfam = common_family("pfam")
    page = admin_client.get(URL, {"pfam__iexact": pfam}).content.decode()
    assert f'href="{ABUNDS}?pfam__iexact={pfam}"' in page
    response = admin_client.get(ABUNDS, {"pfam__iexact": pfam})
    assert response["Content-Disposition"] == 'attachment; filename="aloha.test.abundances.csv"'
    header, *rows = abundance_csv(response)
    assert header == ["Sample", "Cluster", "Abundance"]
    expected_rows = duck.query_rows(
        "SELECT s.sample, r.rep, a.abundance FROM abundance_by_rep a "
        "JOIN reps r USING (rep_id) JOIN samples s USING (sample_id) "
        "JOIN rep_families f ON f.rep_id = r.rep_id AND f.source = 'pfam' AND f.family = ? "
        "ORDER BY a.rep_id, a.sample_id", [pfam])[1]
    assert rows and [(s, r) for s, r, _ in rows] == [(s, r) for s, r, _ in expected_rows]
    # float32 values written as stored (no 0.10000000149 noise)
    assert [float(a) for *_, a in rows] == pytest.approx([a for *_, a in expected_rows], rel=1e-6)
    assert max(len(a) for *_, a in rows) <= 15


def test_abundance_download_unknown_family_and_bad_filter(admin_client):
    assert abundance_csv(admin_client.get(ABUNDS, {"pfam__iexact": "no-such-family"})) == [
        ["Sample", "Cluster", "Abundance"]]
    assert admin_client.get(ABUNDS, {"min_samples": "many"}).status_code == 400


def test_abundance_download_caps(admin_client, monkeypatch):
    monkeypatch.setattr(views, "CSV_EXPORT_LIMIT", 10)
    response = admin_client.get(ABUNDS)
    assert response.status_code == 400 and b"limited to 10 clusters" in response.content
    monkeypatch.setattr(views, "CSV_EXPORT_LIMIT", 10**9)
    monkeypatch.setattr(views, "ABUNDANCE_EXPORT_ROW_LIMIT", 10)
    response = admin_client.get(ABUNDS)
    assert response.status_code == 400 and b"abundance values" in response.content


def test_timeout_shows_message(admin_client, monkeypatch):
    def too_slow(*args, **kwargs):
        raise duck.QueryTimeout("too slow")
    monkeypatch.setattr(duck, "scalar", too_slow)
    monkeypatch.setattr(duck, "query", too_slow)
    response = admin_client.get(URL)
    assert response.status_code == 200
    assert b"took too long" in response.content


def test_empty_fields_are_dropped_from_the_url(admin_client):
    response = admin_client.get(URL, {"submit": "Apply Filter", "egg_og__iexact": "",
                                      "pfam__iexact": "ABC_tran", "min_samples": " "})
    assert response.status_code == 302
    assert response["Location"] == f"{URL}?pfam__iexact=ABC_tran"
    response = admin_client.get(URL, {"submit": "Apply Filter", "egg_og__iexact": ""})
    assert response["Location"] == URL
