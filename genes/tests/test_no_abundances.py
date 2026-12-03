"""A release built with --no-abundances: the build, the download option, and pages
that leave out what needs abundances (instead of failing)."""
import csv
import io
import json
import shutil
import subprocess
import sys

import duckdb
import pytest
from django.urls import reverse

from genes import duck

from .conftest import REPO

sys.path.insert(0, str(REPO / "release_build"))
import download_dataverse  # noqa: E402

pytestmark = pytest.mark.django_db
BUILD = REPO / "release_build" / "build_release.py"
ABUNDANCE_TEXT = ("Download abundances", "Min. samples", "Mean abundance", "Max abundance")


def build(src, out, *extra):
    return subprocess.run([sys.executable, str(BUILD), "--src", str(src), "--version", "test",
                           "--out", str(out), "--threads", "2", "--memory-limit", "2GB", *extra],
                          capture_output=True, text=True)


@pytest.fixture(scope="module")
def source_without_abundances(tmp_path_factory):
    src = tmp_path_factory.mktemp("noab") / "src"
    src.mkdir()
    for name in ("samples", "contigs", "taxa", "genes", "cluster_reps"):
        shutil.copy(REPO / "test" / "test_data" / f"mgc.{name}.parquet", src)
    return src


@pytest.fixture(scope="module")
def release_without_abundances(source_without_abundances):
    out = source_without_abundances.parent / "release"
    result = build(source_without_abundances, out, "--no-abundances")
    assert result.returncode == 0, result.stdout + result.stderr
    return out


@pytest.fixture
def no_abundances(release_without_abundances, settings):
    """Point the app at the release without abundances for one test."""
    settings.MGC_RELEASE_DIR = str(release_without_abundances)
    duck.reset()
    yield
    duck.reset()  # the settings fixture then restores the normal release


def test_missing_abundance_files_need_the_option(source_without_abundances, tmp_path):
    result = build(source_without_abundances, tmp_path / "release")
    assert result.returncode != 0 and "--no-abundances" in result.stderr


def test_release_has_no_abundance_tables_or_statistics(release_without_abundances, release_dir):
    manifest = json.loads((release_without_abundances / "manifest.json").read_text())
    assert manifest["abundances"] is False and manifest["layout"] == 2
    assert not {"abundance_by_rep", "abundance_by_sample"} & set(manifest["tables"])
    assert not any("abundance" in check for check in manifest["checks"])
    assert not any(manifest["checks"].values())
    reps = release_without_abundances / "reps.parquet"
    assert duckdb.sql(f"SELECT count(n_samples) + count(mean_abundance) + count(max_abundance) "
                      f"FROM '{reps}'").fetchall() == [(0,)]
    # Every other table has the same rows as in the normal build (sample_columns
    # lacks n_clusters).
    full = json.loads((release_dir / "manifest.json").read_text())
    assert full["abundances"] is True
    for table in set(manifest["tables"]) - {"sample_columns"}:
        assert manifest["tables"][table]["rows"] == full["tables"][table]["rows"], table


def test_download_can_skip_abundances():
    files = [{"path": p} for p in ("mgc.taxa.parquet", "abundances/mgc.abundance_0025m_00-20.parquet",
                                   "genes/mgc.genes.x.parquet")]
    assert [f["path"] for f in download_dataverse.wanted(files, False, False)] == [
        "mgc.taxa.parquet", "genes/mgc.genes.x.parquet"]
    assert len(download_dataverse.wanted(files, False)) == 3


def test_full_release_shows_abundance_features(client):
    assert duck.has_abundance()
    html = client.get(reverse("genes:reps")).content.decode()
    assert all(text in html for text in ABUNDANCE_TEXT)


def test_reps_search_leaves_out_abundances(no_abundances, client):
    assert not duck.has_abundance()
    response = client.get(reverse("genes:reps"), {"min_samples": "5"})  # ignored, not an error
    html = response.content.decode()
    assert response.status_code == 200 and "gene clusters found" in html
    assert not any(text in html for text in ABUNDANCE_TEXT)
    header = client.get(reverse("genes:reps"), {"export": "csv", "pfam__iexact": "PF00005"})
    columns = next(csv.reader(io.StringIO(b"".join(header.streaming_content).decode())))
    assert "rep" in columns and not {"n_samples", "mean_abundance", "max_abundance"} & set(columns)
    assert client.get(reverse("genes:abunds")).status_code == 404


def test_detail_pages_leave_out_abundances(no_abundances, client):
    rep, contig, sample = duck.query_rows(
        "SELECT r.rep, c.contig, s.sample FROM genes_by_rep g JOIN reps r USING (rep_id) "
        "JOIN contigs c USING (contig_id) JOIN samples s USING (sample_id) LIMIT 1")[1][0]
    html = client.get(reverse("genes:rep_detail", args=[rep])).content.decode()
    assert "Members" in html and "Found in" not in html and "Abundance" not in html
    html = client.get(reverse("genes:contig_detail", args=[contig])).content.decode()
    assert "Cluster members" in html and "<th" in html and ">Samples<" not in html
    response = client.get(reverse("genes:sample_detail", args=[sample]))
    assert response.status_code == 200 and "built without abundances" in response.content.decode()


def test_samples_list_without_cluster_counts(no_abundances, client):
    response = client.get(reverse("genes:samples"))
    html = response.content.decode()
    assert response.status_code == 200 and "<table" in html
    assert 'value="n_clusters"' not in html and "Gene clusters" not in html


def test_kegg_page_without_abundances(no_abundances, client):
    ko = duck.scalar("SELECT family FROM rep_families WHERE source = 'kegg' LIMIT 1")
    response = client.get(reverse("genes:ko_detail", args=[ko]))
    assert response.status_code == 200 and "Mean abundance" not in response.content.decode()
