"""
Load this module in iPython to enable access to the models
"""
import os, django

# point Django at the settings
os.environ['DJANGO_SETTINGS_MODULE'] = "mgc_server.settings"

# initialize everything
django.setup()

