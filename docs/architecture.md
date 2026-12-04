# Architecture of the Metagenomic Gene Catalog Browser

This project is a web application (implemented in Django) for exploring the data from the ALOHA gene catalog. Designed for low load, it uses DuckDB to pull from read-only parquet files. It can be deployed in a container (Docker) for public use or lauched direcly for local-only use. 

## Overview

Simplified Stack:
 * HTTPS proxy (for public access)
 * Django web app
 * DuckDB 
 * Parquet files

Deployment:
1. Gene catalog data is released (currently ALOHA 3.1)
2. Data is converted from source files into parquet files optimized for fast access
3. The server is launched as either a local process or a container with an optional proxy for public access

Data overview:
 * Samples: metagenimc samples included in the database
 * Contigs: contigs assembled from each sample's sequenced reads
 * Genes: coding regions predicted on each contig
 * Reps: representative genes for each gene cluster (clustered at 95% ANI)
 * Annotations: Each rep is annotated with taxonomy and function

Primary Features:
1. Filter gene cluster representatives (aka "reps") by taxonomy and functional annotations
2. Export per-sample abundance for a rep search result
3. Contigs containing a member of a given gene cluster
4. Gene locations and cluster assignments along a contig
5. Contigs carrying genes with function A AND function B (and similar combinations)
6. Sample metadata browsing

## Source data expectations
The project can build the data layer from either the original release files or the versions published to Harvard Dataverse

### Original data (`mgc.*.parquet`, ~250 GB, mostly abundances)

| File | Rows | Key columns |
|---|---|---|
| mgc.samples.parquet | 1,409 | Sample_id, cruise, depth, depth_range, filter sizes, read/contig/gene counts, collection_date, lat_lon, Omit_from_time_series |
| mgc.contigs.parquet | 347M | Contig_id, Length, Gene_count, GC, Q2Q3, Q2Q3_norm |
| mgc.genes.parquet | 490M | Gene, Cluster_rep, Start, End, Fwd_Strand, GC |
| mgc.cluster_reps.parquet | 63.2M | Gene_id, Gene_count, KEGG, PFAM, TIGRFAM, EggNOG_OG, EggNOG_Desc, CAZy, BiGG_Reaction, top hit (+ pct ID, score, DB), Taxon_id, EggNOG_KEGG, EggNOG_PFAM |
| mgc.taxa.parquet | 127k | index (= Taxon_id), domain, phylum, class, order, family, genus, species |
| mgc.abundances.parquet | ~9B | Sample, Gene_id (= cluster rep), Abundance |

ID conventions (no explicit foreign-key columns for these):
- Gene `X_c12_3` lies on contig `X_c12` → contig = `regexp_extract(Gene, '^(.*)_[0-9]+$', 1)`
- Contig `X_c12` comes from sample `X` → sample = `regexp_extract(Contig_id, '^(.*)_c[0-9]+$', 1)`
- Cluster reps are themselves genes; `genes.Cluster_rep` and `abundances.Gene_id` point at `cluster_reps.Gene_id`.
- Abundance is sparse: on average ~6.5M reps (sd 2.5M) are non-zero per sample (~10%).

### Dataverse Files
These are the public versions of the above, but due to techinical limitations, larger files are broken up into pieces.
 * contigs and genes are broken up into 4 files each by size-fraction and cruise number
 * abundances are broken up into 29 files by depth and size-fraction

## Internal Details

### Serving layout (built per release by `release_build/build_release.py`)
- Integer surrogate keys (sample_id, taxon_id, rep_id, contig_id). They can change between
  releases, so URLs and saved searches use string ids (rep, contig, sample) and look the
  integers up via `rep_lookup` / `contigs` / `samples`.
- Taxa come from several taxonomies: GTDB (all Bacteria/Archaea), and for eukaryotes and
  viruses RefSeq (via `top hit DB` = GTRSDB), EukZoo, or ALOHA_vir. The taxonomy isn't in the
  raw taxa file; the build infers it per rep from domain + `top hit DB` (`TAXONOMY_BY_DB`).
  A source taxon used by two taxonomies becomes two release taxa. EukZoo and RefSeq disagree
  on eukaryote names and ranks, so names are only unique within a taxonomy: match taxa on
  (taxonomy, lineage). Taxa no rep uses have taxonomy NULL.
- taxon_id and rep_id are in lineage order (taxonomy first), so a taxon (or whole subtree
  within a taxonomy) is a contiguous rep_id range; `taxa.rep_id_min/max` give it.
- Gene ids aren't stored: gene id = contig || '_' || gene_no.
- Each table sorted for the question it answers:

| Question | Table | Sorted by |
|---|---|---|
| Filter reps (+ n_samples, mean/max abundance, family lists) | reps | rep_id (= lineage) |
| Rep string → rep_id | rep_lookup | rep |
| Reps with a function | rep_families | family, rep_id |
| Export abundance | abundance_by_rep | rep_id, sample_id |
| Browse one sample (page = `abundance_rank BETWEEN`) | abundance_by_sample | sample_id, abundance_rank (1..n by abundance desc, rep_id) |
| Contigs with a cluster member | genes_by_rep | rep_id, contig_id |
| Genes on a contig | genes_by_contig | contig_id, start |
| Contig details; contig string → id | contigs | contig_id (= contig string order) |
| Function A and B on one contig | contig_families | family, contig_id |
| Sample metadata (+ column labels/units, n_clusters) | samples, sample_columns | sample_id |
| Taxonomy, taxon names, lineage, rep_id range | taxa | taxon_id (= lineage order) |
| KEGG KO / pathway names and links | kegg_ko, kegg_pathway, kegg_ko_pathway | ko / pathway |

- Abundance stored sparse (rep, sample, value float32), zstd. No low values are dropped.
  The two abundance tables use 1,048,576-row row groups (others 122,880): with ~9B rows the smaller
  size gave ~75k row groups, a ~22 MB footer per file, and ~0.2 s of footer search per query.
- `samples.n_clusters` (derived, labelled under `derived_columns` in sample_metadata.yaml) is a
  sample's row count in abundance_by_sample, so pages needn't count up to ~18M rows.
- Precomputed sample × taxon / sample × family summaries are deferred until a page needs them.


### Test data
`test/make_test_subset.py` builds a self-consistent subset with the same file names and columns
("hybrid" sampling):
- Seed clusters: a random fraction of reps with ≤ `--max-seed-genes` members (default 500).
  All their members are kept, so seed clusters are complete and keep their real rep ids.
- The contigs those members sit on, and **all** genes on those contigs.
- Every other cluster with a kept gene becomes a partial "context" cluster. If its real rep wasn't
  kept, the longest kept member becomes the rep and inherits the old rep's annotations and
  abundance. `Gene_count` is recomputed from the kept members for every cluster.
- Abundance for all kept clusters (relabelled to the new rep ids), plus all samples and taxa.
- `subset_reps.parquet` (Gene_id, orig_rep, is_seed) maps each subset rep to its original rep.
  `manifest.json` records counts, sizes and integrity checks.
- Context clusters' abundance and annotations describe the whole original cluster, so they
  won't add up from the kept members. Don't build tests that rely on that.

Run with `--dry-run` first: it prints the counts and an abundance-row estimate without writing.
Fractions are smaller than before because context clusters now carry abundance; tune them from
the dry-run output.
- tiny (~50–150 MB, for cloud sessions and tests): start around `--fraction 0.00002`
- small (~1–2 GB, for laptop development): start around `--fraction 0.0005`

Larger local-only datasets and releases live in `test/test_local*` (git-ignored), e.g.
`test/test_local_small_99` (`--fraction 0.0099`, ~5 GB, 592M abundance rows).

The tiny subset is committed in `test/test_data/`. Build a test release from it with:
`python release_build/build_release.py --src test/test_data --version test --out test/test_release`
The build and the app are tested on DuckDB 1.4, 1.5 and 2.0 (note 2.0 rejects `x -> ...` lambdas,
use `lambda x: ...`). Keep them working on 1.5: the web server glutamate (Xeon E7 v2, no AVX2) can't
run PyPI's DuckDB wheels or conda-forge's 2.0 ("Illegal instruction"), so the Docker image installs
conda-forge `python-duckdb` 1.5.3 (`DUCKDB_VERSION` build arg). `env/release_build.yml` is a conda env
for building releases on a newer machine
(`conda env create -f env/release_build.yml`, then `conda activate mgc-release`).

### Web app (Django)
- One settings file, `mgc_server/settings.py`, configured by environment variables (listed in its
  docstring): `MGC_RELEASE_DIR` (default `test/test_release`), `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`
  (generated into a file if unset), `URL_PREFIX`, `DJANGO_SQLITE_PATH`, `DUCKDB_THREADS`,
  `DUCKDB_MEMORY_LIMIT`, `DUCKDB_QUERY_TIMEOUT`, `CATALOG_NAME`. Entry point: `mgc_server.wsgi`.
- Scientific data goes through `genes/duck.py`: one in-memory DuckDB connection per process (reopened
  after a fork) with a view per release table, so SQL says `FROM reps`. Use `duck.query/query_rows/
  scalar` with bound `?` parameters only; queries time out (`QueryTimeout`). Parquet footers are cached per
  connection (`parquet_metadata_cache`; the abundance footers are ~75k row groups and took ~2.5 s
  per query uncached); `duck.cache_memory()` reports the cost. DuckDB 2.0: fetch from
  `cursor.execute(...)`, not from `con.sql(...)` relations (no `fetchone()` there).
- URLs use string ids; convert with `duck.rep_id/contig_id/sample_id` (None → 404).
- The SQLite database holds only Django's own tables (users, sessions; later saved searches, jobs).
  `genes` has no models; the old ORM models and migrations are gone.
- Templates get `catalog_name` / `catalog_version` (from the release manifest) from
  `genes.context_processors.catalog`; never hard-code the version.
- Versions (`docs/versioning.md`):
  - App version: semver in `VERSION` (`mgc_server.__version__`), git tags `app-v<version>`,
    `CHANGELOG.md`; currently 0.10.x, 1.0.0 at the public switch-over.
  - Data release version: `manifest.json` `version`.
  - Release layout: `RELEASE_LAYOUT` (now 2) in `build_release.py`, written to `manifest.json` `layout`.
    Bump it when the app needs new tables or columns. The app reads
    `duck.MIN/MAX_RELEASE_LAYOUT` and refuses others (`IncompatibleRelease`; system check
    `genes.E001`); a manifest without a layout counts as 1.
  - The footer shows the app and data versions.
  - The manifest also records the building code's `app_version` and `git_commit`.
- `views.not_ported(page)` renders `genes/not_ported.html` (HTTP 501) for a page whose URL must exist before it is built (none at the moment).
- Tables: `genes/duck_table.py` `DuckTableData` hands django-tables2 a SQL query (COUNT for length,
  LIMIT/OFFSET for pages, ORDER BY only from a whitelist, optional per-page `enrich` hook). Reuse it
  for every list page; `genes/tables.py` holds the Table classes (`RepLinksMixin` renders the
  OG/Pfam/KO/pathway/lineage links for any table with those columns; with `link_params`, set by
  the reps search view to its own GET minus page/export, those links add their filter to the
  current search and sort, and KO/pathway links filter instead of opening their pages).
  `DescendingFirstMixin`: header sort links start descending except `ascending_first` columns
  (reps: rep; contigs: contig; samples: sample, collection_date, cruise, depth).
  Every table renders with `genes/table.html` (`DJANGO_TABLES2_TEMPLATE`): sort links drop the
  table's own page parameter, so a new sort starts at page 1. With `key`/`key_from`, a
  sorted page first picks its keys from the narrow filter+sort columns, then reads full rows for
  those. The default order (which follows the key) uses one plain query for the first
  `DEEP_ROWS` (10k) rows and keys first after that: DuckDB's ORDER BY + LIMIT/OFFSET stops early
  (top-N) only while LIMIT + OFFSET is under ~0.7% of the rows, then sorts every column of every
  row (reps page 17,692+ timed out on the full release). Keys first stays ~0.2-0.4 s at any depth.
- Annotations for a page of reps: `rep_search.rep_rows(rep_ids)` (reps row + lineage, KOs, pathways).
- Reps search (`/genes/reps/`, `genes/rep_search.py`): form fields keep the old GET names
  (`egg_og__iexact`, `kegg_ko_set__ko__iexact`, `taxon__tax_<rank>__iexact|icontains`, …) plus
  Pfam/TIGRFAM/CAZy and abundance minimums. Families match exactly on `rep_families` (Pfam falls
  back to case-insensitive); taxon filters become rep_id BETWEEN ranges from `taxa`. One `taxon`
  box matches a name at any rank (exactly, ignoring case; if no taxon has the name, as a substring,
  since GTDB names carry suffixes like `_A`). The per-rank fields stay for URLs (lineage links) and
  appear in the form only when set. Empty params
  are stripped by a redirect. CSV download up to 100k rows (`views.CSV_EXPORT_LIMIT`).
  With no filters (`AllRepsData`, like `AllContigsData`) an unsorted page is a `rep_id BETWEEN`
  range (rep_id is 1..n) and the count comes from the manifest; on the full release the last
  page took 1.5 s with keys first.
  "Download abundances" (`/genes/rep_abundances/`, same GET params, `views.rep_abundances`) streams
  Sample, Cluster, Abundance (the old site's columns) from `abundance_by_rep` via `duck.stream_rows`
  (batched fetch, 600 s limit), capped at 100k reps and `ABUNDANCE_EXPORT_ROW_LIMIT` (10M) rows,
  counted as sum(`reps.n_samples`). A semi-join on `abundance_by_rep` prunes row groups well.
- Samples list (`/genes/samples/`, `genes/sample_list.py`): filters (cruise, depth group, size
  fraction, date and depth ranges, time-series flag: default only samples in the time series,
  `time_series=all` for all) and a column chooser (`cols`, repeated; default
  `DEFAULT_COLUMNS`). Column names in SQL come only from `sample_columns`; headers show units and
  the description as a tooltip. 100 per page, sortable by any shown column; CSV = every column of
  the filtered samples. The empty-field redirect keeps repeated values (`GET.lists()`).
- KEGG pages (`genes/kegg.py`): KO `/genes/ko/<ko>/` (symbol, definition, pathways) and pathway
  `/genes/path/<pathway>/` (its KOs with cluster counts, own table prefix `ko-`). Both embed the reps
  search's table via `rep_table_data` with the KO filter or the `kegg_pathway__iexact` filter (reps
  with any of the pathway's KOs, a semi-join on `rep_families`; `clean_pathway` turns old `map`/`path:`
  ids into the release's `ko` ids, and those URLs redirect). Pathway clusters are queried at page
  time; if that is slow on the full release, add pathway rows to `rep_families` at build.
- Contigs search (`/genes/contigs/`, `genes/contig_search.py`): up to 4 function slots
  (`fN_source` kegg/pfam/tigrfam/eggnog_og/cazy, `fN_family`), INTERSECTed on `contig_families`
  (no NOT: removed to keep the sidebar narrow). Ids resolve exactly, then case-insensitively; an
  unknown id gives 0 results with a notice. Filters: min length, min genes, max gene distance (some
  window of `max_distance` + 1 genes holds every function; carriers via `rep_families` +
  `genes_by_rep`). With no filters it lists every contig (`AllContigsData`: count from the
  manifest, pages in contig order are `contig_id BETWEEN` ranges since contig_id is 1..n).
  Each row lists the gene numbers carrying each function (page enrich via `genes_by_contig`); CSV
  adds one column per function. The old `contig_ogs_filter=COG1,COG2` redirects to slots. The KO
  page and the cluster page's annotations link here (`?f1_source=..&f1_family=..`).
- Detail pages (`genes/detail.py` queries, views in `genes/views.py`):
  - Gene cluster `/genes/gene/<rep>/`: annotations; members paged from `genes_by_rep`, with contig
    and sample looked up per page; not sortable (would join every member to `contigs`); members
    CSV up to the cap. A per-sample abundance table/plot is postponed until the port is done.
  - Contig `/genes/contig/<contig>/`: sample summary; SVG gene map (`genes/svg.py`, no JS) and a
    gene table, both from one list of all the contig's genes (sorted/paged in memory); CSV.
  - Sample `/genes/sample/<sample>/`: all metadata labelled from `sample_columns`; clusters from
    `abundance_by_sample`, sortable by abundance only; no CSV (millions of rows: export jobs).
    The count is `samples.n_clusters`; a page in either direction is an `abundance_rank BETWEEN`
    range (ascending counts down from rank n, so ties come rep_id descending), reading one or two
    row groups (~0.2–0.4 s on the full release, largest sample ~18M rows). Don't page with
    LIMIT/OFFSET (no early stop on the full release) or `file_row_number` (quadratic in row groups).
  - `{% load mgc %}` gives the `sig` filter (significant figures).
- `scripts/bench_queries.py <release>` times the page queries against a release; run it on the full
  release after changing query code.
- Deployment (`docs/deploy_duckdb.md`): `Dockerfile` (micromamba base, conda-forge DuckDB, rest from pip, collectstatic at build,
  non-root, health check on `<prefix>/genes/`), `docker/entrypoint.sh` (migrate, then gunicorn
  gthread; workers/threads/timeout from env), `docker-compose.yaml` (project `mgc-duck`, one
  service, builds on the host network (glutamate's build network has no DNS), 127.0.0.1:`MGC_DUCK_PORT`, release mounted read-only at `/release`, volume `mgc_duck_data` at
  `/data` for SQLite and DuckDB spill space `DUCKDB_TEMP_DIR`). On glutamate it runs on port 8002
  behind JupyterHub's proxy (`/services/mgc-duck`). Settings come from an untracked `.env` (template
  `env/deploy.env.example`). The entrypoint generates `DJANGO_SECRET_KEY` into `/data` if unset, so a
  plain `docker run` with the release mounted works. `manage.py import_users users.json` copies
  accounts (password hashes included) from another site's `dumpdata auth.user`.
- Access: the data is public, so pages need no login (`MGC_REQUIRE_LOGIN=true` adds Django's
  `LoginRequiredMiddleware` back); only the admin needs one. Downloads of big datasets may need a
  login later (per view). Crawlers: every page has `<meta name="robots" content="noindex, nofollow">`
  (home page `index, nofollow`) and the app serves a `robots.txt`, because the list pages' sort/page
  links are endless.
- Without Docker: `manage.py serve [--release DIR] [--host] [--port] [--threads]`
  (`genes/management/commands/serve.py`) runs migrate and collectstatic, then waitress (pure Python,
  works on Windows) on 127.0.0.1:8000. With `DJANGO_SECRET_KEY` unset and not debugging, settings
  generate a key once into `secret_key` next to the SQLite database (`stored_secret_key`; the
  Docker entrypoint does the same in `/data`). `staticfiles/` is collected, not committed.
- Dev env: `conda env create -f env/web.yml` → `mgc-web`. Run: `DJANGO_DEBUG=true python manage.py
  migrate`, `createsuperuser`, `runserver`. Tests: `pytest` (builds a fresh release from
  `test/test_data` once per session; set `MGC_TEST_RELEASE=<folder>` to reuse one).
 
