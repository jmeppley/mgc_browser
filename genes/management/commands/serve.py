"""Run the site on this computer without Docker, for one person exploring.

    python manage.py serve --release /data/mgc/releases/3.1.0

It sets up the app's SQLite database (migrate) and the static files
(collectstatic), then serves the site with waitress, a pure-Python web server
that also runs on Windows. It listens on 127.0.0.1 only unless --host says
otherwise. Settings still come from environment variables
(mgc_server/settings.py); with DJANGO_SECRET_KEY unset a key is generated once
and kept next to the SQLite database.

For a shared server use the Docker image (docs/deploy_duckdb.md).
"""
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from genes import duck


class Command(BaseCommand):
    help = "Serve the site locally with waitress (no Docker needed)."
    # Checks run in handle(), after --release is applied.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--release", help="release folder (default: MGC_RELEASE_DIR, "
                                              "else test/test_release)")
        parser.add_argument("--host", default="127.0.0.1",
                            help="address to listen on (default 127.0.0.1: this computer only)")
        parser.add_argument("--port", type=int, default=8000)
        parser.add_argument("--threads", type=int, default=4, help="request threads (default 4)")

    def handle(self, *args, **options):
        if options["release"]:
            settings.MGC_RELEASE_DIR = str(Path(options["release"]).expanduser().resolve())
            duck.reset()
        release = Path(duck.release_dir())
        if not (release / "manifest.json").exists():
            raise CommandError(f"No release at {release} (no manifest.json). Build one with "
                               "release_build/build_release.py and pass it with --release.")
        self.check(display_num_errors=True)

        call_command("migrate", interactive=False, verbosity=0)
        if not settings.DEBUG:  # with DEBUG, WhiteNoise serves the source files
            self.stdout.write("Collecting static files...")
            call_command("collectstatic", interactive=False, verbosity=0)

        from waitress import serve

        from mgc_server.wsgi import application

        manifest = duck.release()
        host = "127.0.0.1" if options["host"] in ("0.0.0.0", "::") else options["host"]
        self.stdout.write(self.style.SUCCESS(
            f"Release {manifest.get('version')} from {release}\n"
            f"Open http://{host}:{options['port']}{settings.URL_PREFIX}/genes/ "
            "(Ctrl-C to stop)"))
        self.stdout.flush()
        serve(application, host=options["host"], port=options["port"],
              threads=options["threads"], ident="mgc-browser")
