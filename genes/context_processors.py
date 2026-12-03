"""Template context shared by every page."""
from django.conf import settings

from mgc_server import __version__

from . import duck
from .units import ABUNDANCE_UNITS


def short_version(version: str) -> str:
    """First two parts of a dotted version: "3.1.0" -> "3.1"; "test" stays "test"."""
    return ".".join(version.split(".")[:2])


def catalog(request):
    """Catalog name and release version for templates.

    - ``catalog_name``: e.g. "ALOHA" (setting CATALOG_NAME)
    - ``catalog_version``: short version for titles and headers, e.g. "3.1"
    - ``catalog_version_full``: full release version, e.g. "3.1.0"
    - ``require_login``: every page needs a login (setting MGC_REQUIRE_LOGIN)
    - ``abundance_units``: what the abundance values measure
    - ``app_version``: this app's version (VERSION file), separate from the data's
    - ``release_layout``: the release's layout number (see duck.release_layout)
    - ``has_abundance``: the release has abundances (not built with --no-abundances)

    The version comes from the release's manifest.json, so templates never
    hard-code it.
    """
    version = str(duck.release().get("version", ""))
    return {
        "catalog_name": settings.CATALOG_NAME,
        "catalog_version": short_version(version),
        "catalog_version_full": version,
        "require_login": settings.REQUIRE_LOGIN,
        "abundance_units": ABUNDANCE_UNITS,
        "app_version": __version__,
        "release_layout": duck.release_layout(),
        "has_abundance": duck.has_abundance(),
    }
