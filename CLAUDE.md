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

### Serving layout (built per release)
- Integer surrogate keys for reps, genes, contigs, samples, with lookup tables back to string IDs.
- Number rep ids in taxonomic lineage order, so a taxon query hits a contiguous id range.
- Each table sorted for the question it answers:

| Question | Table | Sorted by |
|---|---|---|
| Filter reps | reps | lineage (= rep id) |
| Export abundance | abundance_by_rep | rep, sample |
| Browse one sample | abundance_by_sample | sample, value desc |
| Contigs with a cluster member | genes_by_rep | rep |
| Genes on a contig | genes_by_contig | contig, start |
| Function A and B on one contig | contig_families | family, contig |
| Sample metadata | samples | sample |
| Fast summaries | agg_* (sample × taxon, sample × family, rep stats) | — |

- Abundance stored sparse (rep, sample, value float32), zstd, row groups ~100k–1M rows.
- Large exports run as background jobs producing a Parquet/TSV download.
- A read-only, time-limited SQL page (plus saved/shareable searches) for open-ended exploration.

## Test data
`test/make_test_subset.py` builds a self-consistent subset with the same file names and columns
("hybrid" sampling):
- Seed clusters: a random fraction of reps with ≤ `--max-seed-genes` members (default 500),
  plus any picked with `--taxon` / `--family`. All their members are kept, so seed clusters are
  complete and keep their real rep ids.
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

## Next steps
1. Generate the tiny and small subsets on the machine holding the full data.
2. Write the release build script against the tiny subset.
3. Benchmark the feature queries in a notebook.
4. Build the DuckDB-backed Django views; containerize with the release mounted read-only.
