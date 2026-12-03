"""Django settings for the MGC gene-cluster explorer.

One settings file for every environment; local development, tests and the
Docker deployment differ only by environment variables:

  MGC_RELEASE_DIR        release folder built by release_build/build_release.py
                         (default: test/test_release in the repo)
  CATALOG_NAME           name shown before the release version (default "ALOHA")
  DJANGO_DEBUG           "true"/"false" (default false)
  DJANGO_SECRET_KEY      if unset (and not debugging), a random key is generated once
                         and kept in "secret_key" next to the SQLite database
  MGC_REQUIRE_LOGIN      "true" to require a login for every page (default false:
                         the data is public; only the admin needs a login)
  DJANGO_ALLOWED_HOSTS   comma-separated (default "*")
  CSRF_TRUSTED_ORIGINS   comma-separated, e.g. https://glu.soest.hawaii.edu
  URL_PREFIX             path the app is served under, e.g. /services/mgc (default "")
  DJANGO_SQLITE_PATH     SQLite file for users, sessions, saved searches
                         (default: db.sqlite3 in the repo)
  DUCKDB_THREADS         threads per DuckDB connection (one per process; default 4)
  DUCKDB_MEMORY_LIMIT    memory limit per DuckDB connection (default 4GB)
  DUCKDB_QUERY_TIMEOUT   seconds before a query is interrupted (default 60)
  DUCKDB_TEMP_DIR        where DuckDB spills large sorts/joins (default: DuckDB's own,
                         ./.tmp; the container sets a writable volume path)

The scientific data is read-only and comes from the release through
genes/duck.py; the Django database holds only the app's own tables.
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() not in ("0", "f", "false", "no", "off")


def env_list(name: str, default: str = "") -> list:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG")

SQLITE_PATH = Path(os.environ.get("DJANGO_SQLITE_PATH", str(BASE_DIR / "db.sqlite3")))


def stored_secret_key(path: Path) -> str:
    """The key in path, generated on first use (so sessions survive restarts)."""
    import secrets

    path.parent.mkdir(parents=True, exist_ok=True)
    try:  # O_EXCL: several worker processes may start at once; only one writes
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = path.read_text().strip()
        if not key:
            raise ImproperlyConfigured(f"{path} is empty; delete it or set DJANGO_SECRET_KEY.")
        return key
    key = secrets.token_urlsafe(50)
    with os.fdopen(fd, "w") as handle:
        handle.write(key + "\n")
    return key


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    SECRET_KEY = ("django-insecure-development-only" if DEBUG
                  else stored_secret_key(SQLITE_PATH.parent / "secret_key"))

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "*")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

# --- scientific data (DuckDB over the release folder) ------------------------
MGC_RELEASE_DIR = os.environ.get("MGC_RELEASE_DIR", str(BASE_DIR / "test" / "test_release"))
CATALOG_NAME = os.environ.get("CATALOG_NAME", "ALOHA")
DUCKDB_THREADS = int(os.environ.get("DUCKDB_THREADS", "4"))
DUCKDB_MEMORY_LIMIT = os.environ.get("DUCKDB_MEMORY_LIMIT", "4GB")
DUCKDB_QUERY_TIMEOUT = float(os.environ.get("DUCKDB_QUERY_TIMEOUT", "60"))
DUCKDB_TEMP_DIR = os.environ.get("DUCKDB_TEMP_DIR", "")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}

INSTALLED_APPS = [
    "genes.apps.GenesConfig",
    "django_tables2",
    "crispy_forms",
    "crispy_bulma",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
]

# Bootstrap tables whose sort links go back to page 1.
DJANGO_TABLES2_TEMPLATE = "genes/table.html"
CRISPY_ALLOWED_TEMPLATE_PACKS = ("bulma",)
CRISPY_TEMPLATE_PACK = "bulma"

# The app can be served under a path prefix (see mgc_server/prefix_middleware.py).
URL_PREFIX = os.environ.get("URL_PREFIX", "").rstrip("/")
REQUIRE_LOGIN = env_bool("MGC_REQUIRE_LOGIN")
LOGIN_URL = URL_PREFIX + "/genes/accounts/login"
# After a login with no ?next= (Django's default, /accounts/profile/, doesn't exist).
LOGIN_REDIRECT_URL = URL_PREFIX + "/genes/"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

if REQUIRE_LOGIN:
    MIDDLEWARE.insert(MIDDLEWARE.index("django.contrib.auth.middleware.AuthenticationMiddleware") + 1,
                      "django.contrib.auth.middleware.LoginRequiredMiddleware")

ROOT_URLCONF = "mgc_server.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "genes.context_processors.catalog",
            ],
        },
    },
]

WSGI_APPLICATION = "mgc_server.wsgi.application"

# --- the app's own data (users, sessions; later saved searches and jobs) ------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(SQLITE_PATH),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = URL_PREFIX + "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage" if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        ),
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
