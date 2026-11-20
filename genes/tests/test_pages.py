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
def test_login_without_next_goes_home(client, django_user_model):
    django_user_model.objects.create_user("someone", password="pw-for-test")
    response = client.post(reverse("genes:login"),
                           {"username": "someone", "password": "pw-for-test"})
    assert response.status_code == 302
    assert response["Location"].endswith("/genes/")


@pytest.mark.django_db
@pytest.mark.parametrize("name,args", [
    ("abunds", []),
])
def test_unported_pages_show_placeholder(admin_client, name, args):
    response = admin_client.get(reverse(f"genes:{name}", args=args))
    assert response.status_code == 501
    assert b"isn't available yet" in response.content


def test_no_template_hard_codes_the_version():
    offenders = [p.name for p in TEMPLATES.rglob("*.html") if "3.1" in p.read_text()]
    assert offenders == []


@pytest.mark.parametrize("full,short", [
    ("3.1.0", "3.1"), ("3.1", "3.1"), ("4.0.2rc1", "4.0"), ("3", "3"), ("test", "test"),
])
def test_short_version(full, short):
    from genes.context_processors import short_version
    assert short_version(full) == short


def test_titles_show_short_version_about_shows_full(client, monkeypatch):
    from genes import context_processors
    monkeypatch.setattr(context_processors.duck, "release", lambda: {"version": "3.1.0"})
    html = client.get(reverse("genes:about")).content.decode()
    assert "<title>ALOHA 3.1 Catalog: About" in html
    assert "ALOHA 3.1 Gene Catalog</h1>" in html
    assert "Data release 3.1.0" in html
    assert html.count("3.1.0") == 1
