# MGC gene-cluster explorer

A website for open-ended exploration of a marine metagenomic gene-cluster
dataset. A first version exists in Django + PostgreSQL but is too slow; this
project rebuilds the data layer around Parquet + DuckDB.

Architecture board: https://claude.ai/artifact/GNe6fHxKNWc49CVkQEdnSW

## Constraints
- Containerized (Docker Compose) for local deployment first; cloud or hybrid later.
- Very low load: usually one user, at most tens.
- Data is read-only between releases; no user writes to the scientific data.
- TrueNAS server with S3-compatible storage is available.

## Source data (`mgc.*.parquet`, ~250 GB, mostly abundances)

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

## Features the site must support
1. Filter cluster reps by taxonomy and functional annotations
2. Export per-sample abundance for a rep search result
3. Contigs containing a member of a given cluster
4. Gene locations and cluster assignments along a contig
5. Contigs carrying genes with function A AND function B (and similar combinations)
6. Sample metadata browsing
7. Open-ended exploration beyond fixed forms

## Architecture decisions
- **Engine:** DuckDB, embedded and read-only, over Parquet. No database server for the
  scientific data. Not NoSQL: the queries are joins and aggregations.
- **Web:** keep Django for pages/auth (SQLite or Postgres for users, saved searches, jobs);
  heavy queries go to DuckDB with raw SQL, not the ORM.
- **Releases:** a build script turns the raw files into an immutable, versioned release folder.
  Later the same folder can live in S3; DuckDB reads `s3://` with the same SQL.
- **Scale-up path if ever needed:** ClickHouse.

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

### Release build decisions
- Function families: KEGG from `EggNOG_KEGG`, Pfam from `EggNOG_PFAM`, plus TIGRFAM, EggNOG_OG,
  CAZy (`FAMILY_SOURCES` in the script). The `KEGG`, `PFAM`, `BiGG_Reaction` columns are dropped.
  Values are split on `, ; |` or whitespace, and prefixes like `ko:` are stripped.
- KEGG metadata comes from `release_build/kegg_metadata.yaml`; sample column labels, units and
  descriptions from `release_build/sample_metadata.yaml` (units checked by the user;
  `collection_date` is UTC). Abundance is per-base
  mapped coverage per billion reads sequenced (`genes/units.py`; shown as tooltips and on the
  cluster page; `reps.mean_abundance` is over the samples a rep is found in).
  All sample metadata columns are kept except `drop_columns` in the YAML (submission metadata:
  BioProject, geo_loc_name, organism, env_*); the app hides those in older releases too
  (`sample_list.HIDDEN_COLUMNS`).
- GC is stored and shown as a percentage.
- Sources (`find_sources`, searched in subfolders): the single `mgc.*.parquet` files, or the
  public Dataverse download (`release_build/download_dataverse.py`, MD5-checked, resumable,
  skips the sequence files unless `--sequences`, always skips `mgc.samples.tab`: Dataverse serves
  its ingested version, whose MD5 differs), which splits contigs and genes
  (`mgc.contigs.*.parquet`, `mgc.genes.*.parquet`) and stores abundance wide
  (`mgc.abundance_<depth>m_<filter>.parquet`: Gene_id plus one FLOAT column per sample, NULL =
  absent). Wide files are UNPIVOTed (NULLs dropped) one file at a time into staged (rep_id,
  sample_id, abundance) parts in `<out>.partial/_abundance_staging` (all at once ran out of memory),
  then sorted as usual; source row counts come
  from Parquet metadata (non-NULL counts) and are reused by the checks.
- Checks include duplicate rep/contig/gene ids (duplicates multiply joins).
- `--no-abundances` (build) / `--no-abundances` (download): no abundance sources needed; no
  `abundance_by_*` tables, no `samples.n_clusters`, `reps` abundance stats NULL, abundance checks
  left out, manifest `"abundances": false` (16 of 86 GB on the full data). Missing abundance files
  without the flag stop the build. Layout 2 (= abundances optional). The app asks
  `duck.has_abundance()` (template `has_abundance`): `AbundanceColumnsMixin` drops table columns,
  the reps form drops the abundance filters, CSVs drop the columns, `/genes/rep_abundances/` 404s,
  the sample page shows a note instead of its clusters. Tests: `genes/tests/test_no_abundances.py`.
- Sample columns follow `sample_metadata.yaml`'s order (the two downloads order them differently).
- `release_build/compare_releases.py A B`: per-table row counts, columns and per-column value
  fingerprints (sum of hashes), example differing rows for small tables, manifest checks/notes;
  exit 1 on any difference (checks only one manifest has are notes). `scripts/compare_sources.py
  A B` explains differences from the inputs: per-file rows/distinct keys, duplicated keys and
  which files hold the copies, keys on one side only (by sample), differing columns for shared
  keys (abundance optional, compared as float32). `test/make_dataverse_layout.py` rewrites a raw subset in the Dataverse
  layout (slow: 43 min for `test_local_small_99`); the tests build test_data both ways and require
  a match. `test_local_small_99` also matched (Dataverse build 161 s vs 127 s at 12 GB). Docs:
  `docs/run_locally.md`.
- The script writes `<out>.partial` and renames it when done; it won't replace an existing
  release without `--overwrite`. `manifest.json` records sources, row counts, checks and notes.
- Large exports run as background jobs producing a Parquet/TSV download.
- A read-only, time-limited SQL page (plus saved/shareable searches) for open-ended exploration.

## Test data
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

## Web app (Django)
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

## Next steps
Roadmap (re-evaluate priorities when 3 starts):
1. Replace the live PostgreSQL site (the DuckDB site should match or beat it everywhere).
   - Sample metadata units are confirmed and dates are UTC (the YAML changes reach the site
     with the next release build).
   - Connect the JupyterHub proxy route (`/services/mgc-duck`) alongside the old site; the user
     runs final manual tests; then switch the public site over (`docs/deploy_duckdb.md`).
2. Make it easy for others to run their own copy:
   - Building from the Dataverse download (doi:10.7910/DVN/YTD1HS, CC0) is done and matches the
     normal build on the test subsets. The first full Dataverse build (2026-12-02) didn't match:
     the v1.0 contigs/genes files were broken (~1/9 of the ids, each repeated ~10-12 times) and
     cluster_reps and samples were out of date. The user regenerated them; a build from the
     corrected files matched the full build (all checks 0). Next: the user publishes them as a new
     Dataverse version, then reruns download → build → `compare_releases.py` from scratch.
   - Then a pre-built image (manual push or `docker save`, no GitHub Actions) and finishing
     `docs/run_locally.md`.
3. New features (order to be re-evaluated):
   - Contigs search gene-distance filter speed: ~10 s per page on glutamate (3.9 s count + 6.5 s
     page) because the carriers query runs twice. First step: run it once per request and reuse
     the contig ids; see `.for.claude/glutamate.bench_test.docker.out`.
   - Abundance export jobs (background, Parquet/TSV, exports volume; maybe login-only) for
     downloads over `ABUNDANCE_EXPORT_ROW_LIMIT`.
   - The locked-down SQL page (plus saved/shareable searches).
   - The cluster page's per-sample abundance table/plot.
   - Cluster rep sequences in the release (from the Dataverse .faa/.ffn files), downloadable
     as FASTA for search results.
