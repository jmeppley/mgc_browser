# MGC browser

A website for exploring the **ALOHA Gene Catalog**: a marine metagenomic catalog of
gene clusters from 1,409 samples taken at Station ALOHA in the North Pacific. It has
about 63 million gene clusters, 490 million genes on 347 million contigs, and
9 billion abundance values. The catalog is public on Harvard Dataverse under CC0:
[doi:10.7910/DVN/YTD1HS](https://doi.org/10.7910/DVN/YTD1HS).

With the site you can:

- search gene clusters by taxonomy and by function (KEGG, Pfam, TIGRFAM, EggNOG, CAZy);
- download per-sample abundances for the clusters you find;
- find the contigs that carry a cluster's members, or that carry genes with several
  functions together;
- view the genes along a contig, with their cluster assignments;
- browse and filter sample metadata (cruise, depth, size fraction, date).

## How it works

- **Data release:** a one-off build step (`release_build/build_release.py`) turns the
  catalog files into a *release*. A release is a read-only folder of Parquet tables, each
  sorted for the questions the site asks of it.
- **Queries:** the site queries the release with [DuckDB](https://duckdb.org), embedded in
  the app. There is no database server for the scientific data.
- **Web app:** Django serves the pages. Its own small SQLite database holds only admin
  accounts and sessions.
- **Deployment:** the site runs as a single Docker container, with the release mounted
  read-only.

## Documentation

- **[Running your own copy](docs/run_locally.md):** download the catalog from Dataverse,
  build a release, and start the site, either directly with `python manage.py serve`
  or with Docker.
- **[Deploying the public site](docs/deploy_duckdb.md):** settings, Docker Compose,
  serving behind a proxy under a URL prefix, updates and rollback.
- **[Versions](docs/versioning.md):** how the app version, the data release version and
  the release layout relate.
- **[Architecture](docs/atchitecture.md)** how the app and data are laid out 
- **[Changelog](CHANGELOG.md)**

## Development

```bash
conda env create -f env/web.yml
conda activate mgc-web
python release_build/build_release.py --src test/test_data --version test --out test/test_release
python manage.py serve        # or: DJANGO_DEBUG=true python manage.py runserver
pytest
```

- **Test data:** `test/test_data` is a small, self-consistent subset of the catalog
  (`test/make_test_subset.py`).
- **Default release:** the commands above build a test release from that subset. The site
  reads `test/test_release` unless `MGC_RELEASE_DIR` points elsewhere.
- **Settings:** every setting is an environment variable. They are listed in the docstring
  of `mgc_server/settings.py`.

## License

The code is MIT licensed (see [LICENSE](LICENSE)). The ALOHA Gene Catalog data is CC0.
