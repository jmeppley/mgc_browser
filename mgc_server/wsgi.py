"""WSGI entry point (gunicorn mgc_server.wsgi).

Configuration comes from environment variables; see mgc_server/settings.py.
If URL_PREFIX is set, StripPrefixMiddleware removes it from incoming paths so
Django's URL resolver and URL generation agree on where the app lives.
"""
import os

from django.core.wsgi import get_wsgi_application

from .prefix_middleware import StripPrefixMiddleware

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mgc_server.settings")

application = get_wsgi_application()
application = StripPrefixMiddleware(application, os.environ.get("URL_PREFIX", ""))
