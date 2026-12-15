# Development

## Setup

```bash
conda env create -f env/web.yml
conda activate mgc-web
python release_build/build_release.py --src test/test_data --version test --out test/test_release
DJANGO_DEBUG=true python manage.py runserver
```

`runserver` reloads on code changes. `python manage.py serve` runs the site as end users
run it (see [run_locally.md](run_locally.md)).

- **Test data:** `test/test_data` is a small, self-consistent subset of the catalog,
  made by `test/make_test_subset.py`.
- **Default release:** the site reads `test/test_release` unless `MGC_RELEASE_DIR`
  points elsewhere.
- **Settings:** every setting is an environment variable. They are listed in the
  docstring of `mgc_server/settings.py`.

## Tests

```bash
pytest
```

- By default the suite builds a fresh release from `test/test_data` first, both from the
  original file layout and from the Dataverse layout, and checks that the two match.
- To reuse a release you have already built, set `MGC_TEST_RELEASE`:

  ```bash
  MGC_TEST_RELEASE=test/test_release pytest -q
  ```

  Rebuild that release after changing the build script or the app version.

## Checking a build

`release_build/compare_releases.py A B` compares two releases and exits with 1 if
they differ. For each table it checks:

- row counts;
- columns;
- a fingerprint of every column's values.

For small tables it also prints example rows found in only one release. It was used
to check that the Dataverse files build the same release as the original files:

```bash
python release_build/compare_releases.py /data/mgc/releases/3.1.0 /data/mgc/releases/3.1.0-dataverse
```

When two releases differ, `scripts/compare_sources.py A B` compares their source
folders. It reports per-file row counts, duplicated keys, keys found on one side only,
and columns that differ for shared keys.

To try the Dataverse build path without the download,
`test/make_dataverse_layout.py` rewrites a raw subset (e.g. `test/test_data`) in
the Dataverse layout.
