"""Tests for the KEGG KO and pathway pages, compared with direct queries."""
import csv
import io
import re

import pytest
from django.urls import reverse

from genes import duck

pytestmark = pytest.mark.django_db


def html_of(response):
    assert response.status_code == 200
    return response.content.decode()


def links(html, name):
    prefix = reverse(f"genes:{name}", args=["X"]).rsplit("X", 1)[0]
    return re.findall(rf'href="{re.escape(prefix)}([^/"]+)/"', html)


def cluster_count(html):
    return int(re.search(r"([\d,]+) gene clusters?</p>", html).group(1).replace(",", ""))


@pytest.fixture(scope="module")
def ko(django_db_blocker):
    """The KO with the most clusters (that has metadata and a pathway)."""
    with django_db_blocker.unblock():
        return duck.query(
            "SELECT f.family AS ko, count(*) AS n FROM rep_families f "
            "JOIN kegg_ko k ON k.ko = f.family WHERE f.source = 'kegg' "
            "AND f.family IN (SELECT ko FROM kegg_ko_pathway) "
            "GROUP BY ALL ORDER BY n DESC, ko LIMIT 1")[0]


@pytest.fixture(scope="module")
def pathway(django_db_blocker):
    """A pathway with some KOs that have clusters and some that don't."""
    with django_db_blocker.unblock():
        return duck.query(
            "SELECT kp.pathway, count(*) AS n_kos FROM kegg_ko_pathway kp "
            "LEFT JOIN (SELECT DISTINCT family FROM rep_families WHERE source = 'kegg') f "
            "ON f.family = kp.ko GROUP BY ALL "
            "HAVING count(f.family) > 0 AND count(f.family) < count(*) AND count(*) > 50 "
            "ORDER BY count(f.family) DESC, kp.pathway LIMIT 1")[0]


def pathway_reps(pathway):
    return duck.query("SELECT DISTINCT r.rep_id, r.rep FROM reps r JOIN rep_families f "
                      "USING (rep_id) WHERE f.source = 'kegg' AND f.family IN "
                      "(SELECT ko FROM kegg_ko_pathway WHERE pathway = ?) ORDER BY r.rep_id",
                      [pathway])


# --- KO page ------------------------------------------------------------------

def test_ko_page(admin_client, ko):
    html = html_of(admin_client.get(reverse("genes:ko_detail", args=[ko["ko"]])))
    info = duck.query("SELECT * FROM kegg_ko WHERE ko = ?", [ko["ko"]])[0]
    assert info["definition"] in html.replace("&#x27;", "'").replace("&amp;", "&")
    pathways = duck.query("SELECT pathway FROM kegg_ko_pathway WHERE ko = ? ORDER BY pathway",
                          [ko["ko"]])
    assert [p["pathway"] for p in pathways] == links(html, "ko_path_detail")[:len(pathways)]
    assert cluster_count(html) == ko["n"]
    first = duck.query("SELECT r.rep FROM reps r WHERE r.rep_id IN (SELECT rep_id FROM "
                       "rep_families WHERE source = 'kegg' AND family = ?) "
                       "ORDER BY r.rep_id LIMIT 25", [ko["ko"]])
    assert links(html, "rep_detail") == [r["rep"] for r in first]
    assert f'?kegg_ko_set__ko__iexact={ko["ko"]}"' in html


def test_ko_csv(admin_client, ko):
    response = admin_client.get(reverse("genes:ko_detail", args=[ko["ko"]]), {"export": "csv"})
    rows = list(csv.DictReader(io.StringIO(b"".join(response.streaming_content).decode())))
    assert len(rows) == ko["n"]
    assert all(ko["ko"] in r["kegg"].split(";") for r in rows)
    assert response["Content-Disposition"].endswith(f'.ko.{ko["ko"]}.csv"')


def test_ko_id_is_normalized(admin_client, ko):
    response = admin_client.get(reverse("genes:ko_detail", args=["ko:" + ko["ko"].lower()]))
    assert response.status_code == 302
    assert response["Location"] == reverse("genes:ko_detail", args=[ko["ko"]])


def test_unknown_ko_is_404(admin_client):
    assert admin_client.get(reverse("genes:ko_detail", args=["K99999"])).status_code == 404


# --- pathway page -------------------------------------------------------------

def test_pathway_ko_table(admin_client, pathway):
    url = reverse("genes:ko_path_detail", args=[pathway["pathway"]])
    html = html_of(admin_client.get(url))
    expected = duck.query(
        "SELECT kp.ko, count(f.rep_id) AS n FROM kegg_ko_pathway kp LEFT JOIN rep_families f "
        "ON f.family = kp.ko AND f.source = 'kegg' WHERE kp.pathway = ? "
        "GROUP BY kp.ko ORDER BY n DESC, kp.ko", [pathway["pathway"]])
    assert links(html, "ko_detail")[:50] == [r["ko"] for r in expected[:50]]
    assert any(r["n"] == 0 for r in expected)
    assert f'{pathway["n_kos"]:,}</dd>' in html


def test_pathway_ko_table_counts(pathway):
    from genes import kegg
    data = kegg.pathway_kos_data(pathway["pathway"], pathway["n_kos"])
    rows = data.fetch(0, pathway["n_kos"])
    expected = {r["ko"]: r["n"] for r in duck.query(
        "SELECT kp.ko, count(f.rep_id) AS n FROM kegg_ko_pathway kp LEFT JOIN rep_families f "
        "ON f.family = kp.ko AND f.source = 'kegg' WHERE kp.pathway = ? GROUP BY kp.ko",
        [pathway["pathway"]])}
    assert {r["ko"]: r["n_clusters"] for r in rows} == expected
    assert [r["n_clusters"] for r in rows] == sorted(expected.values(), reverse=True)


def test_pathway_clusters(admin_client, pathway):
    html = html_of(admin_client.get(reverse("genes:ko_path_detail", args=[pathway["pathway"]])))
    reps = pathway_reps(pathway["pathway"])
    assert cluster_count(html) == len(reps)
    assert links(html, "rep_detail") == [r["rep"] for r in reps[:25]]


def test_pathway_tables_page_separately(admin_client, pathway):
    url = reverse("genes:ko_path_detail", args=[pathway["pathway"]])
    page2 = html_of(admin_client.get(url, {"ko-page": 2}))
    reps = pathway_reps(pathway["pathway"])
    assert links(page2, "rep_detail") == [r["rep"] for r in reps[:25]]  # clusters: still page 1
    first = html_of(admin_client.get(url))
    assert links(page2, "ko_detail")[:5] != links(first, "ko_detail")[:5]


@pytest.mark.parametrize("given", ["map{n}", "path:map{n}", "KO{n}"])
def test_pathway_ids_redirect(admin_client, pathway, given):
    n = pathway["pathway"][2:]
    response = admin_client.get(reverse("genes:ko_path_detail", args=[given.format(n=n)]))
    assert response.status_code == 302
    assert response["Location"] == reverse("genes:ko_path_detail", args=[pathway["pathway"]])


def test_unknown_pathway_is_404(admin_client):
    assert admin_client.get(reverse("genes:ko_path_detail", args=["ko99999"])).status_code == 404


def test_search_pathway_filter_ands_with_taxon(admin_client, pathway):
    reps = pathway_reps(pathway["pathway"])
    phylum = duck.scalar(
        "SELECT t.phylum FROM reps r JOIN taxa t USING (taxon_id) WHERE r.rep_id = ?",
        [reps[0]["rep_id"]])
    expected = duck.scalar(
        "SELECT count(*) FROM reps r JOIN taxa t USING (taxon_id) WHERE lower(t.phylum) = "
        "lower(?) AND r.rep_id IN (SELECT rep_id FROM rep_families WHERE source = 'kegg' AND "
        "family IN (SELECT ko FROM kegg_ko_pathway WHERE pathway = ?))",
        [phylum, pathway["pathway"]])
    html = html_of(admin_client.get(reverse("genes:reps"), {
        "kegg_pathway__iexact": "map" + pathway["pathway"][2:],
        "taxon__tax_phylum__iexact": phylum}))
    assert re.search(rf"\b{expected:,} gene clusters? found", html)
