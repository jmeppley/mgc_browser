# DuckDB conversion: review of the existing app against the plan

Scope: everything under `genes/`, `mgc_server/`, `import/`, `Dockerfile`,
`docker-compose.yaml`, and `test/make_test_subset.py`, compared with the plan in
`CLAUDE.md`. Items are ordered roughly by how much they could change the plan.

## A. Things that change the release layout

### A1. Sample metadata in the app is not in `mgc.samples.parquet`
`Sample` (genes/models.py) carries `alkalinity, chlorophyll, diss_inorg_carb,
diss_oxygen, phosphate, salinity, temp, tot_part_carb`, loaded from
`ALOHA.3.0.metadata.beta.1.tsv` (import/Snakefile.mgc_bulk, `sample_bulk`).
The parquet columns listed in CLAUDE.md have none of these, but add
`depth_range, lat_lon, read/contig/gene counts, Omit_from_time_series`.
**Decide:** is the chemistry still wanted? If so, the release build needs that TSV
as an extra input (and it should travel with the test subsets).

### A2. KEGG KO / pathway metadata is not in the parquet set
The KO page (`ko/<pk>`), pathway page (`path/<pk>`), and the "KEGG pathways"
column all depend on `KeggKO`, `KeggPathway`, and the KO↔pathway link, which come
from `import/ko_name_desc.bulk`, `pathway_names.bulk`, `ko_pathway.bulk`
(and `ko_metadata.yaml`). The release needs `kegg_ko`, `kegg_pathway`,
`kegg_ko_pathway` tables built from these files. They are in the repo, so the
subsets don't need to carry them.

### A3. Multi-valued annotations need an exploded table
The old app turned `KEGG` (`;`-separated) into an M2M table. The new source has
eight such columns (KEGG, PFAM, TIGRFAM, EggNOG_OG, CAZy, BiGG, EggNOG_KEGG,
EggNOG_PFAM). Filtering reps by function, the KO page, and `contig_families` all
want one exploded `rep_families(rep, source, family)` table, sorted by family.
Points to settle in the build script:
- Separator: the subset script splits on `[,;| ]+`; confirm that holds for every
  column (a space would break CAZy or BiGG values if any contain spaces).
- Should `KEGG` and `EggNOG_KEGG` be merged (as "KO from any source") or kept apart?
  The old app used only `KEGG`.
- Keep `source` (or a prefix) so that values from different databases can't collide.

### A4. Old numbers won't match new numbers
- **Abundance:** the old loader rounded to int and **dropped values < 0.5**
  (`abund_int > 0`). `n_samples` and `mean_cov` were computed on that set. With
  float32 abundance, both statistics change unless the build applies the same
  threshold. Also confirm the units of the new `Abundance`: templates say "per 1e6
  reads" for reps and "per bn reads" for contigs.
- **Contig gene_count:** the old value counted only genes whose rep was in the
  final table, and contigs with 0 such genes were dropped. The new `Gene_count` may
  count all genes.
- **Strand:** old `contig_frame` was ±1; new `Fwd_Strand` is boolean.

## B. Things that change the web layer

### B1. URLs use integer primary keys, which the plan renumbers every release
`gene/<pk>`, `contig/<pk>`, `sample/<pk>`, `ko/<pk>`, `path/<pk>` all use DB ids
(templates call `contig.sample.id`, `ko.id`, `path.id`). The plan numbers rep ids
in lineage order **per release**, so if surrogate ids end up in URLs, every
bookmark and saved search breaks at each release.
**Recommendation:** use string IDs in URLs (`/genes/gene/HSD..._c474679_1/`,
`/genes/ko/K02588/`), and convert them to ints inside the query layer. That means
the string→int lookup tables must be **sorted by string** so a point lookup reads
only one row group. Saved searches should store filter parameters, never ids.

### B2. django-filter, django-tables2 and ExportMixin all assume ORM QuerySets
- `ClusterRepFilter` produces ORM lookups (`taxon__tax_genus__icontains`, …). It
  needs replacing with a plain `Form` plus a small parameterized-SQL builder. The GET
  parameter names can stay the same so existing links (`?egg_og__iexact=…`,
  `?taxon__tax_genus__iexact=…`, which are generated in `tables.py`) keep working.
- django-tables2 with non-QuerySet data uses its list backend, which needs the
  whole list in memory and **sorts in Python**. You need a small lazy adapter:
  `len()` → `COUNT(*)`, slicing → `LIMIT/OFFSET`, and header sorting turned into an
  `ORDER BY` from a whitelist of columns.
- Templates call `{{table.rows|length}}` (and gate downloads on `< 99999`), so every
  page runs a count. That's fine on reps, but needs care on the 347M-row contig list.
- `ExportMixin` CSV export of the table does the same thing: it needs to stream from
  DuckDB instead.

### B3. The per-row computed properties are the main reason the current app is slow
`ClusterRepTable` shows `mean_cov`, `n_samples`, `n_genes`, `kegg_kos`,
`kegg_paths`, `lineage` for each row. Each one walks `abundance_set` (up to 1,409
rows), `gene_set`, or the KO→pathway M2M: an N+1 pattern with several queries per
row. `SampleRepsAbundTable` does the same for up to ~6.5M rows per sample.
The plan's `agg_rep_stats` fixes this only if it has **exactly** these columns
(n_genes, n_samples, mean abundance with the A4 definition) and the reps table
carries the lineage string and the KO list ready to display. Pathways per rep can
be a join to `kegg_ko_pathway` for the 25 visible rows only.

### B4. Taxon filters are substring matches, not exact ranges
The form exposes `iexact`, and the FilterSet also allows `icontains`, on each rank.
With lineage-ordered rep ids, run the filter against the 127k-row taxa table first
to get taxon ids, then turn those into **a list of rep-id ranges**. The result is a
single range only for an exact match on a name that is unique at that rank. Reps
with a NULL taxon need a defined place in the order (at the end, say).

### B5. Unbounded list pages
- `/genes/contigs/` with no filter is `Contig.objects.all()`: 347M rows, sortable
  by any column. Either require a filter, or allow sorting only on the stored order.
- `/genes/sample/<pk>/` lists every rep in the sample (~6.5M) sorted by abundance.
  `abundance_by_sample` handles the default order, but sorting on other columns
  should be turned off there.

### B6. SQL injection in the existing contig search
`_get_contig_sql` puts user input into SQL with `'{og}'`. The new
"function A AND B" query must use bound parameters. This matters even more once the
same DuckDB process also serves the open SQL page.

### B7. Abundance export has no job system yet
`AbundancesTable` builds the whole CSV in memory, one query per rep. The plan's
background jobs need a runner, and none exists (no Celery or similar). At this load,
a `Job` model plus a worker (a management command in a second container, or
a thread) running `COPY (…) TO 'exports/<id>.parquet'` is enough. A broad taxon
filter can return hundreds of millions of rows (GBs), so decide on caps and on long
vs wide output.

## C. Deployment / runtime

### C1. gunicorn workers and DuckDB memory
The Dockerfile runs `gunicorn -w 5 --timeout 0`. Each worker would open its own
DuckDB instance with the default `memory_limit` (80% of RAM), so 5 workers could
use 400% of RAM in total. Set `memory_limit` and `threads` for each worker, or use
fewer workers with `--threads`. Open the connection **after fork** (lazily, or in
`post_fork`), use `con.cursor()` for each request, and open it with
`read_only=True`.

### C2. No query timeout
`--timeout 0` plus DuckDB having no built-in statement timeout means a heavy
query runs until it finishes. Wrap queries in a timer that calls
`con.interrupt()`. This is required for the SQL page.

### C3. Locking down the SQL page
A read-only DuckDB connection can still call `read_csv('/etc/...')`, `COPY … TO`,
`ATTACH`, `INSTALL`, and `SET`. Give the SQL page its own connection: create the
release views, then `SET allowed_directories=[<release dir>]`,
`SET enable_external_access=false`, `SET lock_configuration=true`. Add a row limit
and the timeout from C2. Load `httpfs` before locking once S3 is in use.

### C4. Compose and the Django database
- Compose has no data volume for the web container. It needs a read-only bind
  mount of the release folder, plus a writable `exports/` volume.
- Postgres is currently there only to hold the scientific data. If it is replaced
  by SQLite for auth, move existing accounts across (`dumpdata auth.user`) and
  reset the `genes` migrations. Otherwise 0001–0005 keep creating the old `mgc_*`
  tables.
- `.env_compose` has `DJANGO_DEBUG=True`.

### C5. Hard-coded version
`CATALOG_VERSION = "3.1"` and literal "ALOHA 3.1" appear in every template. Read
the version from the release folder's manifest instead.

## D. Small bugs noticed along the way (fix during the rewrite)
- `Sample.size_fraction` compares a TextField to the int `2`, so it is always
  "Viral" (stored values look like `"2.0"`).
- `contigs/sample.html`: the title uses `{sample.sample}` (single braces), and
  "Date: … m" has a stray unit.
- The `debug/` view calls `breakpoint()` and is `@login_not_required`. Hitting it
  hangs a worker forever (timeout 0). Remove it.
- `genes/tests.py` is empty and `test/test.sqlite3` is the old schema. The tiny
  subset should become the test fixture.

## E. Notes for running `make_test_subset.py` (task 2)
- The script has been rewritten for "hybrid" sampling (see CLAUDE.md, Test data). Every
  kept cluster now has abundance, so run `--dry-run` first and tune `--fraction` from
  the abundance estimate it prints.
- Add `--family` picks that exercise the AND query, e.g. two KOs known to co-occur
  on contigs, and an EggNOG OG used in the old contig search.
- If A1 applies, copy the chemistry metadata TSV along with the subsets.
- Check one or two `Abundance` values against the old DB to pin down the units (A4).
