"""Copy user accounts from the old (PostgreSQL) site into this one.

On the old site, export the users with Django's own command:

    python manage.py dumpdata auth.user --indent 1 > users.json

then here:

    python manage.py import_users users.json

Each user is created, or updated if the username exists, with its password
hash (so passwords keep working), email, names, active/staff/superuser flags,
date joined and last login. Groups and per-user permissions are skipped: they
refer to the old site's models, which is also why ``loaddata`` can't be used.
"""
import json

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime

FIELDS = ["password", "email", "first_name", "last_name", "is_active", "is_staff",
          "is_superuser", "date_joined", "last_login"]
DATE_FIELDS = {"date_joined", "last_login"}


class Command(BaseCommand):
    help = "Create or update users from a `dumpdata auth.user` JSON file."

    def add_arguments(self, parser):
        parser.add_argument("path", help="JSON written by `manage.py dumpdata auth.user`")

    def handle(self, path, **options):
        try:
            with open(path) as handle:
                records = json.load(handle)
        except (OSError, ValueError) as error:
            raise CommandError(f"Can't read {path}: {error}")
        User = get_user_model()
        created = updated = 0
        for record in records:
            if record.get("model") != "auth.user":
                continue
            fields = record["fields"]
            values = {}
            for name in FIELDS:
                if name in fields:
                    value = fields[name]
                    values[name] = parse_datetime(value) if name in DATE_FIELDS and value \
                        else value
            _user, was_created = User.objects.update_or_create(
                username=fields["username"], defaults=values)
            created += was_created
            updated += not was_created
            skipped = [k for k in ("groups", "user_permissions") if fields.get(k)]
            note = f" (skipped {', '.join(skipped)})" if skipped else ""
            self.stdout.write(f"{'created' if was_created else 'updated'} "
                              f"{fields['username']}{note}")
        self.stdout.write(self.style.SUCCESS(f"{created} created, {updated} updated"))
