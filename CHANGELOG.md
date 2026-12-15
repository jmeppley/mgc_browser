# Changelog

App versions (see `docs/versioning.md`); data releases are versioned separately.

## 1.0.1 (coming soon)

Testing and documenting single user deployment from DataVerse:
 - Improve memory management in `build_release.py`
 - Reorganize the documentation

## 1.0.0

Replacing the public site with the DuckDB version.

 - Updated documentation
 - Updated example configuration files

## 0.10.0

For running your own copy:

- Build releases from the public Dataverse download (doi:10.7910/DVN/YTD1HS):
  - `release_build/download_dataverse.py` fetches it (MD5-checked, resumable);
  - the build reads its split contigs/genes files and wide abundance files.
- Releases without abundances: `download_dataverse.py --no-abundances` and
  `build_release.py --no-abundances` (about 16 GB instead of 86 GB). The pages leave
  out the abundance features. Release layout 2; the app reads layouts 1 and 2.
- `python manage.py serve`: run the site without Docker (waitress; works on Windows).
  Without `DJANGO_SECRET_KEY`, a key is generated once and kept next to the SQLite
  database.
- Checking builds and sources:
  - `release_build/compare_releases.py` compares two releases;
  - `scripts/compare_sources.py` explains differences from the source files;
  - the build checks for duplicate rep, contig and gene ids.
- A README and `docs/run_locally.md`.
- `staticfiles/` is no longer in git; it is collected at build or start.

## 0.9.0

The DuckDB rebuild of the site, ahead of replacing the PostgreSQL version:

- Pages read an immutable release folder of Parquet tables through DuckDB:
  - reps search and abundance download;
  - contigs search;
  - samples list;
  - KEGG pages;
  - cluster, contig and sample detail pages.
- Deep pages of large lists stay fast:
  - keys-first paging;
  - rep_id/contig_id ranges when unfiltered;
  - abundance-rank ranges on sample pages.
- Units and descriptions for sample metadata and abundance.
- App version, data release and release layout are shown and checked.
