"""Page-level tests: catalog version, login, and placeholder routes."""
from pathlib import Path

import pytest
from django.urls import reverse

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"


def test_about_shows_catalog_version_from_release(client):
    response = client.get(reverse("genes:about"))
    assert response.status_code == 200
    assert b"ALOHA test Gene Catalog" in response.content


def test_login_page_renders(client):
    response = client.get(reverse("genes:login"))
    assert response.status_code == 200
    assert b"ALOHA test" in response.content


@pytest.mark.django_db
def test_pages_need_login(client):
    response = client.get(reverse("genes:reps"))
    assert response.status_code == 302
    assert "/accounts/login" in response["Location"]


@pytest.mark.django_db
@pytest.mark.parametrize("name,args", [
    ("reps", []), ("abunds", []), ("contigs", []), ("samples", []),
    ("rep_detail", ["some_rep_1"]), ("contig_detail", ["some_c1"]),
    ("sample_detail", ["some_sample"]), ("ko_detail", ["K00001"]),
    ("ko_path_detail", ["map00010"]),
])
def test_unported_pages_show_placeholder(admin_client, name, args):
    response = admin_client.get(reverse(f"genes:{name}", args=args))
    assert response.status_code == 501
    assert b"isn't available yet" in response.content


def test_no_template_hard_codes_the_version():
    offenders = [p.name for p in TEMPLATES.rglob("*.html") if "3.1" in p.read_text()]
    assert offenders == []
