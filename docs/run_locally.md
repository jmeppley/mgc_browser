# Running your own copy

The site reads a *release*: a folder of Parquet tables built from the ALOHA Gene
Catalog by `release_build/build_release.py`. To run your own copy:

1. Download the catalog.
2. Build a release.
3. Start the site, with or without Docker.

## 1. Download the catalog

The catalog is public, CC0: "ALOHA Gene Catalog v3.1" on Harvard Dataverse,
[doi:10.7910/DVN/YTD1HS](https://doi.org/10.7910/DVN/YTD1HS). The download script
needs only Python 3:

```bash
python release_build/download_dataverse.py --out /data/mgc/dataverse --dry-run
python release_build/download_dataverse.py --out /data/mgc/dataverse
```

- **Size:** 42 files, about 48 GB. It skips `mgc.samples.tab` (a text copy of the samples
  table for browsing on Dataverse). The sequence files (`.faa.xz`/`.ffn.xz`,
  another 15 GB) aren't used by the site yet; add `--sequences` to fetch them too.
- **Checks:** every file is checked against the MD5 that Dataverse publishes.
- **Interruptions:** run the same command again. It skips finished files and resumes
  partial ones.

### Without abundances

Most of the catalog is the per-sample abundance of each gene cluster. If you don't
need abundances, leave them out: add `--no-abundances` here and to the build below.
The release is then about 16 GB instead of 86 GB and builds in minutes instead of
about an hour. The site still has everything else:

- searching gene clusters by function and taxonomy;
- the contigs search;
- the cluster, contig and sample pages;
- the samples list.

What it loses:

- the abundance download;
- the cluster search's sample count and abundance columns and filters;
- the cluster page's abundance summary;
- the sample page's list of the clusters found in the sample;
- the samples list's gene cluster count.

To get abundances later, download again without the option (it fetches only the
missing files) and rebuild.

You can also use Dataverse's own "Download all" (a zip). Unzip it and use that folder
as `--src` below. The build finds the files in any subfolder.

## 2. Build a release

The build needs DuckDB and PyYAML. The conda environment `env/release_build.yml`
has both:

```bash
conda env create -f env/release_build.yml
conda activate mgc-release
python release_build/build_release.py --src /data/mgc/dataverse --version 3.1.0 \
    --out /data/mgc/releases/3.1.0 --temp-dir /scratch/duckdb_tmp --memory-limit 32GB
```

Without abundances, add `--no-abundances`. Without that option, the build stops if
it finds no abundance files.

- **What the build does:**
  - reads the split contigs, genes and abundance files directly;
  - turns the abundance files from one column per sample into rows, which is the
    long form the release stores.
- **Resources:** the most expensive step sorts the ~9 billion abundance values twice
  (none of this with `--no-abundances`).
  Give it a `--temp-dir` on a disk with plenty of free space, and as much
  `--memory-limit` as the machine can spare.
  - **Measured on the full data:**
    - With abundances: about 54 min on a server with 40 threads and a 500 GB limit.
    - With `--no-abundances`: 53 min on a laptop with 8 threads and a 10 GB limit
      (24 GB of RAM). The run wrote a 16 GB release.
  - **Memory:** DuckDB spills to disk when it runs short, so the limit mostly
    affects speed. On the laptop, `contig_families` took 35 of the 53 minutes; on
    the server it took 1.5 minutes. Fewer `--threads` lower the memory need. 10 GB
    with 8 threads is the smallest limit tested.
- **Result:**
  - The release goes to `<out>.partial` and is renamed to `<out>` only when finished.
  - `manifest.json` records the sources, row counts and consistency checks. The
    checks should all be 0.

Older servers without AVX2 can't run PyPI's DuckDB 2.0. Build the release on a
newer machine and copy it over: the app on such a server (DuckDB 1.5) reads it fine.

## 3. Start the site

### Without Docker (one person, on your own computer)

You need Python 3.10 or later. Install the app's packages, then start it:

```bash
pip install -r requirements.txt
python manage.py serve --release /data/mgc/releases/3.1.0
```

Then open <http://127.0.0.1:8000/genes/>. Ctrl-C stops it.

- **What `serve` does:** it creates the app's small SQLite database (`db.sqlite3`)
  and a random secret key (`secret_key`), both in the repository folder, and
  collects the static files. Then it serves the site with waitress, which also
  works on Windows.
- **Options:** `--port` picks another port. `--host 0.0.0.0` makes the site
  reachable from other computers, so only use it on a network you trust.
- **Other settings:** set environment variables, as listed at the top of
  `mgc_server/settings.py`. For example, `DUCKDB_MEMORY_LIMIT=8GB` lets slow
  queries use more memory, and `DJANGO_SQLITE_PATH` moves the database and key.
- **Quick try without the catalog:** build the tiny test release from the subset
  in the repository. `serve` uses it when no `--release` is given:

  ```bash
  python release_build/build_release.py --src test/test_data --version test --out test/test_release
  python manage.py serve
  ```

### With Docker

Follow [deploy_duckdb.md](deploy_duckdb.md), steps 1–3. Set
`MGC_RELEASE_HOST_DIR` in `.env` to the release folder. For a copy on your own
machine:

- leave `URL_PREFIX` empty;
- set `DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1`;
- open `http://127.0.0.1:<MGC_DUCK_PORT>/genes/`.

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

To try the Dataverse build path without the download,
`test/make_dataverse_layout.py` rewrites a raw subset (e.g. `test/test_data`) in
the Dataverse layout. The test suite builds the tiny subset both ways and compares
the two releases.
