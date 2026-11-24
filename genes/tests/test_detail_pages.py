"""Tests for the gene cluster, contig and sample pages.

Each page is compared with direct queries on the release tables.
"""
import csv
import io
import re

import pytest
from django.urls import reverse

from genes import detail, duck, views

pytestmark = pytest.mark.django_db


def html_of(response):
    return response.content.decode()


def csv_rows(response):
    return list(csv.DictReader(io.StringIO(b"".join(response.streaming_content).decode())))


def links(html, name):
    """String ids linked from the page for one URL name, in page order."""
    prefix = reverse(f"genes:{name}", args=["X"]).rsplit("X", 1)[0]
    return re.findall(rf'href="{re.escape(prefix)}([^/"]+)/"', html)


@pytest.fixture(scope="module")
def big_rep(django_db_blocker):
    with django_db_blocker.unblock():
        return duck.query("SELECT rep_id, rep, gene_count FROM reps "
                          "ORDER BY gene_count DESC, rep_id LIMIT 1")[0]


@pytest.fixture(scope="module")
def big_contig(django_db_blocker):
    with django_db_blocker.unblock():
        return duck.query("SELECT contig_id, contig, gene_count, length FROM contigs "
                          "ORDER BY gene_count DESC, contig_id LIMIT 1")[0]


@pytest.fixture(scope="module")
def sample(django_db_blocker):
    with django_db_blocker.unblock():
        return duck.query("SELECT s.sample_id, s.sample, count(*) AS n FROM samples s "
                          "JOIN abundance_by_sample a USING (sample_id) "
                          "GROUP BY ALL ORDER BY n DESC, s.sample_id LIMIT 1")[0]


@pytest.mark.parametrize("name", ["rep_detail", "contig_detail", "sample_detail"])
def test_unknown_ids_are_404(admin_client, name):
    assert admin_client.get(reverse(f"genes:{name}", args=["no_such_id"])).status_code == 404


def test_detail_pages_are_public(client, big_rep):
    response = client.get(reverse("genes:rep_detail", args=[big_rep["rep"]]))
    assert response.status_code == 200


# --- gene cluster ---------------------------------------------------------------

def test_rep_page_annotations(admin_client):
    rep = duck.query("SELECT r.rep, r.gene_count, r.eggnog_desc, r.eggnog_og[1] AS og, "
                     "r.kegg[1] AS ko, t.genus FROM reps r JOIN taxa t USING (taxon_id) "
                     "WHERE len(r.kegg) > 0 AND len(r.eggnog_og) > 0 AND t.genus IS NOT NULL "
                     "LIMIT 1")[0]
    html = html_of(admin_client.get(reverse("genes:rep_detail", args=[rep["rep"]])))
    assert f"{rep['gene_count']} genes" in html
    assert rep["eggnog_desc"] in html
    assert f"egg_og__iexact={rep['og']}" in html
    assert f'href="/genes/ko/{rep["ko"]}/"' in html
    assert f"taxon__tax_genus__iexact={rep['genus'].replace(' ', '%20')}" in html


def test_rep_members_first_page(admin_client, big_rep):
    response = admin_client.get(reverse("genes:rep_detail", args=[big_rep["rep"]]))
    html = html_of(response)
    expected = duck.query(
        "SELECT c.contig, s.sample FROM genes_by_rep g JOIN contigs c USING (contig_id) "
        "JOIN samples s USING (sample_id) WHERE g.rep_id = ? "
        "ORDER BY g.contig_id, g.gene_no LIMIT 25", [big_rep["rep_id"]])
    assert links(html, "contig_detail") == [r["contig"] for r in expected]
    assert links(html, "sample_detail") == [r["sample"] for r in expected]
    assert f"Member genes <small>{big_rep['gene_count']:,}</small>" in html


def test_rep_members_contig_columns_and_groups(admin_client, big_rep):
    html = html_of(admin_client.get(reverse("genes:rep_detail", args=[big_rep["rep"]])))
    groups = re.findall(r'<th colspan="(\d+)"(?: class="column-group")?>([^<]*)</th>', html)
    assert groups == [("3", "Name"), ("3", "Location"), ("2", "Gene"), ("3", "Contig")]
    assert "coverage" not in html[html.index("<table"):].lower()  # no contig coverage column
    first = duck.query(
        "SELECT s.sample, c.contig, g.gene_no, g.start, g.\"end\", g.gc_pct, "
        "c.length, c.gc_pct AS contig_gc, c.gene_count FROM genes_by_rep g "
        "JOIN contigs c USING (contig_id) JOIN samples s USING (sample_id) "
        "WHERE g.rep_id = ? ORDER BY g.contig_id, g.gene_no LIMIT 1", [big_rep["rep_id"]])[0]
    row = html[html.index("<tbody"):].split("</tr>")[0]
    cells = [re.sub(r"<[^>]+>", "", c).strip()
             for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
    suffix = first["contig"][len(first["sample"]) + 1:]
    assert suffix.startswith("c")
    assert cells[1:3] == [suffix, str(first["gene_no"])]
    assert cells[-5:] == [
        str(abs(first["end"] - first["start"]) + 1), f"{first['gc_pct']:.1f}",
        str(first["length"]), f"{first['contig_gc']:.1f}", str(first["gene_count"])]


def test_rep_is_marked_among_its_members(admin_client):
    rep = duck.query("SELECT r.rep, g.gene_no FROM reps r JOIN genes_by_rep g USING (rep_id) "
                     "JOIN contigs c USING (contig_id) "
                     "WHERE c.contig || '_' || g.gene_no = r.rep AND r.gene_count < 25 "
                     "LIMIT 1")[0]
    html = html_of(admin_client.get(reverse("genes:rep_detail", args=[rep["rep"]])))
    assert html.count('<span class="label label-info">rep</span>') == 1
    assert f'>{rep["gene_no"]} <span class="label label-info">rep</span>' in html


def test_rep_members_csv(admin_client, big_rep):
    response = admin_client.get(reverse("genes:rep_detail", args=[big_rep["rep"]]),
                                {"export": "members"})
    assert response.status_code == 200
    assert response["Content-Disposition"] == \
        f'attachment; filename="aloha.test.{big_rep["rep"]}.members.csv"'
    rows = csv_rows(response)
    expected = duck.query(
        "SELECT c.contig || '_' || g.gene_no AS gene, s.sample, g.fwd_strand "
        "FROM genes_by_rep g JOIN contigs c USING (contig_id) JOIN samples s USING (sample_id) "
        "WHERE g.rep_id = ? ORDER BY g.contig_id, g.gene_no", [big_rep["rep_id"]])
    assert len(rows) == big_rep["gene_count"]
    assert [(r["gene"], r["sample"]) for r in rows] == [(e["gene"], e["sample"]) for e in expected]
    assert [r["strand"] for r in rows] == ["+" if e["fwd_strand"] else "-" for e in expected]
    assert {"gene_length", "gc_pct", "contig_length", "contig_gc_pct",
            "contig_gene_count"} <= set(rows[0])
    assert all(int(r["gene_length"]) == abs(int(r["end"]) - int(r["start"])) + 1 for r in rows)
    assert not any("coverage" in name for name in rows[0])


def test_rep_members_csv_over_cap(admin_client, big_rep, monkeypatch):
    monkeypatch.setattr(views, "CSV_EXPORT_LIMIT", 1)
    url = reverse("genes:rep_detail", args=[big_rep["rep"]])
    assert b"Member downloads are limited to 1 genes" in admin_client.get(url).content
    assert admin_client.get(url, {"export": "members"}).status_code == 400


# --- contig -------------------------------------------------------------------

def test_contig_page_genes_and_map(admin_client, big_contig):
    html = html_of(admin_client.get(reverse("genes:contig_detail", args=[big_contig["contig"]])))
    genes = duck.query("SELECT g.fwd_strand, r.rep FROM genes_by_contig g JOIN reps r "
                       "USING (rep_id) WHERE g.contig_id = ? ORDER BY g.start, g.gene_no",
                       [big_contig["contig_id"]])
    assert html.count('<polygon class="gene') == len(genes) == big_contig["gene_count"]
    map_html = html[html.index('<svg class="gene-map"'):html.index("</svg>")]
    assert links(map_html, "rep_detail") == [g["rep"] for g in genes]
    # the table (first page of 100) lists the same clusters in the same order
    table_html = html[html.index("</svg>"):]
    assert links(table_html, "rep_detail")[:len(genes)] == [g["rep"] for g in genes][:100]
    sample = duck.scalar("SELECT s.sample FROM contigs c JOIN samples s USING (sample_id) "
                         "WHERE c.contig_id = ?", [big_contig["contig_id"]])
    assert links(html, "sample_detail") == [sample]
    assert f"{big_contig['length']:,} bp" in html


def test_contig_reverse_genes_point_left(big_contig):
    genes = detail.contig_genes(big_contig["contig_id"], big_contig["contig"])
    from genes.svg import gene_map
    polys = re.findall(r'points="([^"]*)"', str(gene_map(big_contig["length"], genes)))
    for gene, points in zip(genes, polys):
        x = [float(p.split(",")[0]) for p in points.split()]
        tip = x[2] if gene["fwd_strand"] else x[0]
        assert tip == (max(x) if gene["fwd_strand"] else min(x))


def test_contig_genes_csv(admin_client, big_contig):
    response = admin_client.get(reverse("genes:contig_detail", args=[big_contig["contig"]]),
                                {"export": "genes"})
    rows = csv_rows(response)
    expected = duck.query("SELECT gene_no, start FROM genes_by_contig WHERE contig_id = ? "
                          "ORDER BY start, gene_no", [big_contig["contig_id"]])
    assert [int(r["gene_no"]) for r in rows] == [g["gene_no"] for g in expected]
    assert all(r["gene"] == f"{big_contig['contig']}_{r['gene_no']}" for r in rows)


def test_contig_table_sorts(admin_client, big_contig):
    html = html_of(admin_client.get(reverse("genes:contig_detail", args=[big_contig["contig"]]),
                                    {"sort": "-gene_count"}))
    table_html = html[html.index("</svg>"):]
    counts = duck.query(
        "SELECT r.gene_count FROM genes_by_contig g JOIN reps r USING (rep_id) "
        "WHERE g.contig_id = ? ORDER BY r.gene_count DESC", [big_contig["contig_id"]])
    shown = [duck.scalar("SELECT gene_count FROM reps WHERE rep = ?", [rep])
             for rep in links(table_html, "rep_detail")[:10]]
    assert shown == [c["gene_count"] for c in counts][:10]


# --- sample -------------------------------------------------------------------

def test_sample_metadata(admin_client, sample):
    html = html_of(admin_client.get(reverse("genes:sample_detail", args=[sample["sample"]])))
    meta = detail.sample_detail(sample["sample_id"])["metadata"]
    assert len(meta) > 5
    for m in meta:
        if m["column"] == "sample":
            continue
        assert f'<dt title="{m["description"]}">{m["label"]}</dt>'.replace("'", "&#x27;") in html
        assert f"<dd>{m['value']}" in html.replace("&#x27;", "'")
    date = next(m for m in meta if m["column"] == "collection_date")
    assert re.fullmatch(r"\d\d/\d\d/\d{4}", date["value"]) and date["label"] == "Date (mm/dd/yyyy)"
    clean_reads = next(m for m in meta if m["column"] == "clean_reads")
    assert "," in clean_reads["value"] and clean_reads["units"] == ""
    depth = next(m for m in meta if m["column"] == "depth")
    assert depth["units"] == "m"


def test_sample_clusters_by_abundance(admin_client, sample):
    url = reverse("genes:sample_detail", args=[sample["sample"]])
    html = html_of(admin_client.get(url))
    assert f"{sample['n']:,} gene clusters found" in html
    top = duck.query("SELECT r.rep FROM abundance_by_sample a JOIN reps r USING (rep_id) "
                     "WHERE a.sample_id = ? ORDER BY a.abundance DESC, a.rep_id LIMIT 25",
                     [sample["sample_id"]])
    assert links(html, "rep_detail") == [r["rep"] for r in top]
    bottom = duck.query("SELECT r.rep FROM abundance_by_sample a JOIN reps r USING (rep_id) "
                        "WHERE a.sample_id = ? ORDER BY a.abundance ASC, a.rep_id DESC LIMIT 25",
                        [sample["sample_id"]])
    assert links(html_of(admin_client.get(url, {"sort": "abundance"})), "rep_detail") == \
        [r["rep"] for r in bottom]


def test_sample_ignores_other_sorts(admin_client, sample):
    url = reverse("genes:sample_detail", args=[sample["sample"]])
    assert links(html_of(admin_client.get(url, {"sort": "-n_samples"})), "rep_detail") == \
        links(html_of(admin_client.get(url)), "rep_detail")


def test_detail_timeout_shows_message(admin_client, sample, monkeypatch):
    def too_slow(*args, **kwargs):
        raise duck.QueryTimeout("too slow")
    monkeypatch.setattr(detail, "sample_detail", too_slow)
    response = admin_client.get(reverse("genes:sample_detail", args=[sample["sample"]]))
    assert response.status_code == 200
    assert b"took too long" in response.content


@pytest.mark.parametrize("offset,limit", [(0, 25), (50, 25), (-3, 25), (-1, 25)])
@pytest.mark.parametrize("ascending", [False, True])
def test_sample_pages_by_rank_range(sample, offset, limit, ascending):
    """Pages in both directions are abundance_rank ranges; they must match the
    ORDER BY query. The negative offsets are the sample's last pages, which
    must not run past either end of the sample."""
    data = detail.sample_reps_data(sample["sample_id"], sample["n"])
    if ascending:
        data.order_by(["abundance"])
    offset = offset % sample["n"]
    assert "abundance_rank BETWEEN" in data.page_sql()
    direction = "ASC, rep_id DESC" if ascending else "DESC, rep_id"
    expected = duck.query("SELECT rep_id FROM abundance_by_sample WHERE sample_id = ? "
                          f"ORDER BY abundance {direction} LIMIT ? OFFSET ?",
                          [sample["sample_id"], limit, offset])
    assert [r["rep_id"] for r in data.fetch(offset, limit)] == [r["rep_id"] for r in expected]


def test_sample_count_comes_from_samples(admin_client, sample, monkeypatch):
    assert detail.sample_detail(sample["sample_id"])["n_clusters"] == sample["n"]

    scalar = duck.scalar

    def no_count(sql, *args, **kwargs):
        assert "count(" not in sql.lower(), "sample clusters counted"
        return scalar(sql, *args, **kwargs)
    monkeypatch.setattr(duck, "scalar", no_count)
    response = admin_client.get(reverse("genes:sample_detail", args=[sample["sample"]]))
    assert f"{sample['n']:,} gene clusters found" in html_of(response)


def test_abundance_units_are_explained(client, big_rep, sample):
    from genes.units import ABUNDANCE_UNITS
    html = html_of(client.get(reverse("genes:rep_detail", args=[big_rep["rep"]])))
    assert ABUNDANCE_UNITS in html
    html = html_of(client.get(reverse("genes:sample_detail", args=[sample["sample"]])))
    assert f'title="Abundance in this sample: {ABUNDANCE_UNITS}."' in html
    html = html_of(client.get(reverse("genes:reps")))
    assert html.count(ABUNDANCE_UNITS) >= 4  # two headers, two form tooltips
