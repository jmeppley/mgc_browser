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


LOGIN_MIDDLEWARE = "django.contrib.auth.middleware.LoginRequiredMiddleware"


@pytest.fixture
def login_required(settings):
    """As with MGC_REQUIRE_LOGIN=true."""
    settings.REQUIRE_LOGIN = True
    auth = settings.MIDDLEWARE.index("django.contrib.auth.middleware.AuthenticationMiddleware")
    settings.MIDDLEWARE = [*settings.MIDDLEWARE[:auth + 1], LOGIN_MIDDLEWARE,
                           *settings.MIDDLEWARE[auth + 1:]]


@pytest.mark.django_db
def test_pages_are_public_by_default(client):
    response = client.get(reverse("genes:reps"))
    assert response.status_code == 200
    html = response.content.decode()
    assert ">Login</a>" not in html and "Logout" not in html
    assert '<meta name="robots" content="noindex, nofollow">' in html


@pytest.mark.django_db
def test_home_page_may_be_indexed(client):
    html = client.get(reverse("genes:about")).content.decode()
    assert '<meta name="robots" content="index, nofollow">' in html


@pytest.mark.django_db
def test_require_login_setting(client, login_required):
    response = client.get(reverse("genes:reps"))
    assert response.status_code == 302
    assert "/accounts/login" in response["Location"]
    assert ">Login</a>" in client.get(reverse("genes:login")).content.decode()


@pytest.mark.django_db
def test_logged_in_users_see_logout(admin_client):
    assert "Logout admin" in admin_client.get(reverse("genes:about")).content.decode()


def test_robots_txt(client):
    response = client.get("/robots.txt")
    assert response["Content-Type"].startswith("text/plain")
    assert response.content.decode() == "User-agent: *\nAllow: /genes/$\nDisallow: /\n"
    under_prefix = client.get("/robots.txt", SCRIPT_NAME="/services/mgc-duck").content.decode()
    assert "Allow: /services/mgc-duck/genes/$\nDisallow: /services/mgc-duck/\n" in under_prefix


@pytest.mark.django_db
def test_login_without_next_goes_home(client, django_user_model):
    django_user_model.objects.create_user("someone", password="pw-for-test")
    response = client.post(reverse("genes:login"),
                           {"username": "someone", "password": "pw-for-test"})
    assert response.status_code == 302
    assert response["Location"].endswith("/genes/")


def test_unported_pages_show_placeholder(rf):
    from genes.views import not_ported
    response = not_ported("Some page")(rf.get("/genes/somewhere/"))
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
    assert html.count("3.1.0") == 2  # about text and footer; titles use 3.1


def test_footer_and_about_page_show_app_and_data_versions(client):
    from genes import duck
    from mgc_server import __version__

    html = client.get(reverse("genes:samples")).content.decode()
    assert f"MGC browser {__version__} &middot; data release test" in html
    about = client.get(reverse("genes:about")).content.decode()
    assert f"release layout {duck.release_layout()}" in about and __version__ in about
