"""
WSGI config for mgc_server project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/4.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application
from .prefix_middleware import StripPrefixMiddleware

os.environ.setdefault('DJANGO_SETTINGS_MODULE',
                      'mgc_server.settings_docker')

application = get_wsgi_application()
application = StripPrefixMiddleware(application, os.environ.get("URL_PREFIX", ""))
