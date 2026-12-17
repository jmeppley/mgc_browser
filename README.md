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

The site reads the catalog from Parquet files with DuckDB. Running it takes two steps:

1. Build a *release* (the site's Parquet files) from the catalog.
2. Start the web app.

## Quick start

These commands run the site on your own computer for one person, without Docker or a
web proxy. 

### First, set up the code
Clone this repository...

```bash
git clone https://github.com/jmeppley/mgc_browser.git
cd mgc_browser
```

...then create the conda environment:

```bash
conda env create -f env/web.yml
conda activate mgc-web
```

### Optionally, try it with the test data

The repository includes a small subset of the catalog:

```bash
python release_build/build_release.py --src test/test_data --version test --out test/test_release
python manage.py serve
```

Then open <http://127.0.0.1:8000/genes/>. Press Ctrl-C to stop the site.

### Then, run it with the full catalog
Download the raw dataset, build the data release, and explore:

```bash
python release_build/download_dataverse.py --out /data/mgc/dataverse
python release_build/build_release.py --src /data/mgc/dataverse --version 3.1.0 \
    --out /data/mgc/releases/3.1.0 --memory-limit 10GB
python manage.py serve --release /data/mgc/releases/3.1.0
```

- **Disk space:** the download is about 48 GB and the release about 86 GB.
- **Without abundances:** most of that is the per-sample abundance values. Add
  `--no-abundances` to both the download and the build to leave them out: the
  download drops to about 12 GB and the release to 16 GB. The site then lacks only
  the abundance downloads, columns and filters.
- **Memory and time:** set `--memory-limit` to about half your RAM. A build without
  abundances took 53 minutes on a laptop with 24 GB of RAM and a 10 GB limit. When
  memory runs short, the build writes temporary files to disk (`--temp-dir` picks
  where).

See [Running your own copy](docs/run_locally.md) for the details and for Docker.

## Documentation

- **[Running your own copy](docs/run_locally.md):** the download, the build and its
  resources, and starting the site with or without Docker.
- **[Deploying the public site](docs/deploy_duckdb.md):** settings, Docker Compose,
  serving behind a proxy under a URL prefix, updates and rollback.
- **[Development](docs/development.md):** tests, test data and settings.
- **[Versions](docs/versioning.md):** how the app version, the data release version and
  the release layout relate.
- **[Architecture](docs/architecture.md):** how the app and data are laid out.
- **[Changelog](CHANGELOG.md)**

## License

The code is MIT licensed (see [LICENSE](LICENSE)). The ALOHA Gene Catalog data is CC0.
