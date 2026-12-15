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

The site uses DuckDB to pull data from optimized parquet files. Deploying the web 
applictaion hapens in two stages: (1) build the database files from 
the source data and (2) run the app in a web server.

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

## Quick Start
To run locally for a single user without Docker or an HTTPS proxy, clone this repo and then run one of the following:

### Test data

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

### Full dataset

```bash
conda env create -f env/web.yml
conda activate mgc-web
python release_build/download_dataverse.py --out /data/mgc/dataverse
python release_build/build_release.py --src /data/mgc/dataverse --version 3.1.0 --out /data/mgc/release --memory-limit 32GB
python manage.py serve --release /data/mgc/releases/3.1.0
pytest
```

** Disck space **: The above downloads 45GB of data from the Harvard Dataverse and builds an 80GB release DB. Add `--no-abundances`
 to both the `download_dataverse` and `build_release` commands to skip the per-sample abundance values, reducing 
 the sizes to 12GB and 16GB respectively. If any of the data files don't fit in RAM, the build process will need additional
 temporary disk space. 

See ["running your own copy"](docs/run_locally.md) for more detail.
## License

The code is MIT licensed (see [LICENSE](LICENSE)). The ALOHA Gene Catalog data is CC0.
