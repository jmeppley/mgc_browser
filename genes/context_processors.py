"""Template context shared by every page."""
from django.conf import settings

from . import duck


def catalog(request):
    """Catalog name and release version, e.g. "ALOHA" and "3.2".

    The version comes from the release's manifest.json, so templates never
    hard-code it.
    """
    return {
        "catalog_name": settings.CATALOG_NAME,
        "catalog_version": duck.release().get("version", ""),
    }
