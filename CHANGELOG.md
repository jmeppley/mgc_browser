# Changelog

App versions (see `docs/versioning.md`); data releases are versioned separately.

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
