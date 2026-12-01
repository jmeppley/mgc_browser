"""Django system check: can this app read the configured release?

Runs with ``manage.py check``, ``migrate`` (so the Docker entrypoint stops with
a clear message) and ``runserver``; not with ``collectstatic``, which runs only
the staticfiles checks (the image is built without a release).
"""
from django.core import checks


@checks.register("mgc_release")
def release_check(app_configs, **kwargs):
    from . import duck

    try:
        problem = duck.release_problem()
    except FileNotFoundError:
        return [checks.Warning(f"no manifest.json in the release folder {duck.release_dir()}",
                               hint="Set MGC_RELEASE_DIR to a release built by "
                                    "release_build/build_release.py.",
                               id="genes.W001")]
    if problem:
        return [checks.Error(problem, id="genes.E001")]
    return []
