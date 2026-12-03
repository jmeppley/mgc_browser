# Changelog

App versions (see `docs/versioning.md`); data releases are versioned separately.

## Unreleased

- `python manage.py serve`: run the site without Docker (waitress; works on Windows).
- Releases without abundances: `download_dataverse.py --no-abundances` and
  `build_release.py --no-abundances` (about 16 GB instead of 86 GB). The pages leave
  out the abundance features. Release layout 2; the app reads layouts 1 and 2.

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
