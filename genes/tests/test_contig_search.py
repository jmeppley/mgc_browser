"""Tests for the contigs search (/genes/contigs/).

Expected results are computed from the genes (genes_by_contig + rep_families),
not from contig_families, so the build's table is checked too.
"""
import csv
import io
import re
from urllib.parse import parse_qsl, urlsplit

import pytest
from django.urls import reverse

from genes import duck

pytestmark = pytest.mark.django_db
URL = reverse("genes:contigs")


def html_of(response):
    assert response.status_code == 200
    return response.content.decode()


def contig_links(html):
    prefix = reverse("genes:contig_detail", args=["X"]).rsplit("X", 1)[0]
    return re.findall(rf'href="{re.escape(prefix)}([^/"]+)/"', html)


def count_shown(html):
    return int(re.search(r"([\d,]+) contigs? found", html).group(1).replace(",", ""))


def carriers(source, family):
    """contig string -> gene numbers whose cluster carries the family."""
    found = {}
    for r in duck.query(
            "SELECT c.contig, g.gene_no FROM genes_by_contig g "
            "JOIN rep_families f USING (rep_id) JOIN contigs c USING (contig_id) "
            "WHERE f.source = ? AND f.family = ?", [source, family]):
        found.setdefault(r["contig"], set()).add(r["gene_no"])
    return found


def params(*slots, **extra):
    """Query parameters: slots are (source, family)."""
    p = {}
    for n, (source, family) in enumerate(slots, 1):
        p[f"f{n}_source"], p[f"f{n}_family"] = source, family
    p.update(extra)
    return p


def _pair():
    row = duck.query(
        "WITH n AS (SELECT source, family, count(*) n FROM contig_families GROUP BY ALL), "
        "s AS (SELECT x.source AS sa, x.family AS fa, y.source AS sb, y.family AS fb, "
        "count(*) AS shared FROM contig_families x JOIN contig_families y USING (contig_id) "
        "WHERE (x.source, x.family) < (y.source, y.family) GROUP BY ALL) "
        "SELECT s.* FROM s JOIN n na ON na.source = sa AND na.family = fa "
        "JOIN n nb ON nb.source = sb AND nb.family = fb "
        "WHERE shared < na.n AND shared < nb.n AND shared >= 30 "
        "ORDER BY shared DESC, sa, fa, sb, fb LIMIT 1")[0]
    return (row["sa"], row["fa"]), (row["sb"], row["fb"])


@pytest.fixture(scope="module")
def families(django_db_blocker):
    with django_db_blocker.unblock():
        return _pair()


@pytest.fixture(scope="module")
def spread(django_db_blocker):
    """Two families whose genes lie at various distances on the contigs they share."""
    with django_db_blocker.unblock():
        row = duck.query(
            "WITH c AS (SELECT g.contig_id, g.gene_no, f.source, f.family "
            "FROM genes_by_contig g JOIN rep_families f USING (rep_id)), "
            "d AS (SELECT x.source AS sa, x.family AS fa, y.source AS sb, y.family AS fb, "
            "contig_id, min(abs(x.gene_no - y.gene_no)) AS dist FROM c x JOIN c y "
            "USING (contig_id) WHERE (x.source, x.family) < (y.source, y.family) GROUP BY ALL) "
            "SELECT sa, fa, sb, fb FROM d GROUP BY ALL "
            "HAVING count(*) FILTER (dist <= 1) < count(*) FILTER (dist <= 3) "
            "AND count(*) FILTER (dist <= 3) < count(*) "
            "ORDER BY count(*) DESC, sa, fa, sb, fb LIMIT 1")[0]
    return (row["sa"], row["fa"]), (row["sb"], row["fb"])


def expected_order(contigs, sort="contig_id", desc=False):
    rows = duck.query(f"SELECT contig FROM contigs WHERE contig IN (SELECT unnest(?)) "
                      f"ORDER BY {sort} {'DESC' if desc else 'ASC'}, contig_id",
                      [sorted(contigs)])
    return [r["contig"] for r in rows]


# --- matching -------------------------------------------------------------------

def test_and(admin_client, families):
    a, b = families
    expected = set(carriers(*a)) & set(carriers(*b))
    html = html_of(admin_client.get(URL, params(a, b)))
    assert count_shown(html) == len(expected)
    assert contig_links(html) == expected_order(expected)[:25]


def test_single_family(admin_client, families):
    a, _ = families
    assert count_shown(html_of(admin_client.get(URL, params(a)))) == len(carriers(*a))


def test_contig_filters_and_sort(admin_client, families):
    a, b = families
    both = set(carriers(*a)) & set(carriers(*b))
    lengths = {r["contig"]: r for r in duck.query(
        "SELECT contig, length, gene_count FROM contigs WHERE contig IN (SELECT unnest(?))",
        [sorted(both)])}
    min_length = sorted(r["length"] for r in lengths.values())[len(lengths) // 2]
    min_genes = sorted(r["gene_count"] for r in lengths.values())[len(lengths) // 3]
    expected = {c for c, r in lengths.items()
                if r["length"] >= min_length and r["gene_count"] >= min_genes}
    html = html_of(admin_client.get(URL, params(a, b, min_length=min_length,
                                                min_genes=min_genes, sort="-length")))
    assert count_shown(html) == len(expected)
    assert contig_links(html) == expected_order(expected, "length", desc=True)[:25]


def within(genes_by_slot, distance):
    """Some window [g, g + distance] holds a gene of every slot."""
    starts = set().union(*genes_by_slot)
    return any(all(any(g <= x <= g + distance for x in genes) for genes in genes_by_slot)
               for g in starts)


@pytest.mark.parametrize("distance", [0, 1, 3])
def test_max_distance(admin_client, spread, distance):
    a, b = spread
    ca, cb = carriers(*a), carriers(*b)
    expected = {c for c in set(ca) & set(cb) if within([ca[c], cb[c]], distance)}
    assert expected or distance < 3
    html = html_of(admin_client.get(URL, params(a, b, max_distance=distance)))
    assert count_shown(html) == len(expected)
    assert contig_links(html) == expected_order(expected)[:25]


def test_one_gene_with_both_families_is_distance_zero(admin_client):
    row = duck.query(
        "SELECT x.source AS sa, x.family AS fa, y.source AS sb, y.family AS fb "
        "FROM rep_families x JOIN rep_families y USING (rep_id) "
        "WHERE x.source < y.source ORDER BY x.rep_id LIMIT 1")[0]
    a, b = (row["sa"], row["fa"]), (row["sb"], row["fb"])
    ca, cb = carriers(*a), carriers(*b)
    expected = {c for c in set(ca) & set(cb) if ca[c] & cb[c]}
    assert expected
    html = html_of(admin_client.get(URL, params(a, b, max_distance=0)))
    assert count_shown(html) >= len(expected)


def test_matching_genes_column(families):
    from genes import contig_search
    a, b = families
    form = contig_search.ContigSearchForm(params(a, b))
    assert form.is_valid(), form.errors
    search = form.search()
    rows = contig_search.contig_table_data(search).fetch(0, 25)
    ca, cb = carriers(*a), carriers(*b)
    for row in rows:
        (sa, ga), (sb, gb) = row["matches"]
        assert (sa.family, sb.family) == (a[1], b[1])
        assert set(ga) == ca[row["contig"]] and set(gb) == cb[row["contig"]]
        assert row["contig"].startswith(row["sample"] + "_")


# --- ids and form ---------------------------------------------------------------

def test_ids_are_resolved_case_insensitively(admin_client):
    pfam = duck.scalar("SELECT family FROM contig_families WHERE source = 'pfam' "
                       "AND family <> lower(family) ORDER BY family LIMIT 1")
    ko = duck.scalar("SELECT family FROM contig_families WHERE source = 'kegg' "
                     "ORDER BY family LIMIT 1")
    for given, (source, family) in [(pfam.lower(), ("pfam", pfam)),
                                    ("ko:" + ko.lower(), ("kegg", ko))]:
        html = html_of(admin_client.get(URL, params((source, given))))
        assert count_shown(html) == len(carriers(source, family))


def test_unknown_family(admin_client, families):
    a, _ = families
    html = html_of(admin_client.get(URL, params(a, ("pfam", "No_such_family"))))
    assert count_shown(html) == 0
    assert "No gene clusters carry Pfam No_such_family" in html


@pytest.mark.parametrize("bad", [
    {"f1_family": "ACT"},
    {"f1_source": "pfam"},
    {"min_length": -1},
])
def test_form_errors(admin_client, bad):
    html = html_of(admin_client.get(URL, bad))
    assert "Please fix the highlighted filters." in html
    assert "found</p>" not in html


def all_contigs(order="contig_id", limit=25, offset=0, where="TRUE"):
    return [r["contig"] for r in duck.query(
        f"SELECT contig FROM contigs WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
        [limit, offset])]


def test_blank_page_lists_every_contig(admin_client):
    html = html_of(admin_client.get(URL))
    assert count_shown(html) == duck.scalar("SELECT count(*) FROM contigs")
    assert contig_links(html) == all_contigs()
    assert "Matching genes" not in html
    assert re.search(r'Max. gene distance <span class="glyphicon glyphicon-info-sign info_icon"[^>]*'
                     r'title="With two or more functions', html)
    assert "Matching genes" in html_of(admin_client.get(URL, params(("pfam", "ACT"))))


@pytest.mark.parametrize("query,order,offset", [
    ({"page": 3}, "contig_id", 50),
    ({"sort": "-contig"}, "contig_id DESC", 0),
    ({"sort": "-contig", "page": 2}, "contig_id DESC", 25),
    ({"sort": "-length"}, "length DESC, contig_id", 0),
    ({"sort": "gc_pct", "page": 2}, "gc_pct, contig_id", 25),
])
def test_every_contig_pages_and_sorts(admin_client, query, order, offset):
    assert contig_links(html_of(admin_client.get(URL, query))) == \
        all_contigs(order, offset=offset)


def test_contig_filters_without_functions(admin_client):
    html = html_of(admin_client.get(URL, {"min_length": 20000, "min_genes": 20}))
    where = "length >= 20000 AND gene_count >= 20"
    assert count_shown(html) == duck.scalar(f"SELECT count(*) FROM contigs WHERE {where}")
    assert contig_links(html) == all_contigs(where=where)


def test_old_og_list_redirects(admin_client):
    response = admin_client.get(URL, {"contig_ogs_filter": "COG1, COG2"})
    assert response.status_code == 302
    assert dict(parse_qsl(urlsplit(response["Location"]).query)) == {
        "f1_source": "eggnog_og", "f1_family": "COG1",
        "f2_source": "eggnog_og", "f2_family": "COG2"}


def test_empty_fields_are_stripped(admin_client):
    response = admin_client.get(URL + "?f1_source=pfam&f1_family=ACT"
                                "&f2_source=&f2_family=&min_length=&submit=Apply")
    assert response.status_code == 302
    assert response["Location"].endswith("?f1_source=pfam&f1_family=ACT")


# --- CSV and links in -----------------------------------------------------------

def test_csv(admin_client, families):
    a, b = families
    response = admin_client.get(URL, params(a, b, sort="-length", export="csv"))
    rows = list(csv.DictReader(io.StringIO(b"".join(response.streaming_content).decode())))
    ca, cb = carriers(*a), carriers(*b)
    expected = expected_order(set(ca) & set(cb), "length", desc=True)
    assert [r["contig"] for r in rows] == expected
    assert list(rows[0])[-2:] == [f"{a[1]}_genes", f"{b[1]}_genes"]
    for r in rows:
        assert {int(g) for g in r[f"{a[1]}_genes"].split(";")} == ca[r["contig"]]
    assert response["Content-Disposition"].endswith('.contigs.csv"')


def test_ko_and_cluster_pages_link_here(admin_client):
    rep = duck.query("SELECT r.rep, f.family FROM reps r JOIN rep_families f USING (rep_id) "
                     "WHERE f.source = 'kegg' ORDER BY r.rep_id LIMIT 1")[0]
    link = f'{URL}?f1_source=kegg&amp;f1_family={rep["family"]}'
    assert link in html_of(admin_client.get(reverse("genes:rep_detail", args=[rep["rep"]])))
    assert link in html_of(admin_client.get(reverse("genes:ko_detail", args=[rep["family"]])))


def test_sorting_starts_descending_except_the_contig_id(admin_client):
    from genes.tests.test_rep_search import sort_links
    links = sort_links(admin_client.get(URL).content.decode())
    assert links["Contig"] == "contig"
    assert links["Length (bp)"] == "-length" and links["Genes"] == "-gene_count"
