#!/usr/bin/env python
"""Time the web app's queries against a release.

Runs representative gene-cluster searches through the same code the page uses
(genes/rep_search.py + genes/duck_table.py) and prints, for each search, the
time to count the matches, fetch the first page (default order) and fetch the
first page sorted by number of samples. Then times the detail pages
(genes/detail.py) for the largest cluster, the contig with most genes and the
sample with most clusters, each step twice: "first" may include reading a
table's Parquet footer, "again" uses the cached footer (as a running server
would). Finally prints the memory DuckDB uses for cached footers.

    python scripts/bench_queries.py /path/to/release [--threads 8] [--memory-limit 8GB]

The first run after a release is copied may be slower (cold file cache), so
run it twice. Search values that depend on the data (a common KO, a rare
OG, ...) are picked from the release itself.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("release", help="release folder (built by release_build/build_release.py)")
    ap.add_argument("--threads", type=int, default=8, help="DuckDB threads (default 8)")
    ap.add_argument("--memory-limit", default="8GB", help="DuckDB memory limit (default 8GB)")
    ap.add_argument("--timeout", type=float, default=300,
                    help="seconds before a query is interrupted (default 300)")
    return ap.parse_args()


def setup_django(args):
    os.environ.update({
        "DJANGO_SETTINGS_MODULE": "mgc_server.settings", "DJANGO_DEBUG": "true",
        "MGC_RELEASE_DIR": str(Path(args.release).resolve()),
        "DUCKDB_THREADS": str(args.threads), "DUCKDB_MEMORY_LIMIT": args.memory_limit,
        "DUCKDB_QUERY_TIMEOUT": str(args.timeout),
    })
    import django
    django.setup()


def pick(duck, sql, params=()):
    value = duck.scalar(sql, list(params))
    if value is None:
        raise SystemExit(f"no value for: {sql}")
    return value


def searches(duck):
    """(label, cleaned form values) pairs, with values picked from the release."""
    def family(source, most_common=True):
        order = "DESC" if most_common else "ASC"
        # "rare" = a family with at least 5 reps, so the result isn't trivially tiny
        having = "" if most_common else "HAVING count(*) >= 5"
        return pick(duck, f"SELECT family FROM rep_families WHERE source = ? GROUP BY family "
                          f"{having} ORDER BY count(*) {order}, family LIMIT 1", [source])

    genus = pick(duck, "SELECT genus FROM taxa WHERE genus IS NOT NULL "
                       "ORDER BY n_reps DESC LIMIT 1")
    common_ko, rare_ko = family("kegg"), family("kegg", most_common=False)
    common_og, rare_og = family("eggnog_og"), family("eggnog_og", most_common=False)
    pfam = family("pfam")
    return [
        ("no filter", {}),
        (f"KO {common_ko} (most common)", {"kegg_ko_set__ko__iexact": common_ko}),
        (f"KO {rare_ko} (rare)", {"kegg_ko_set__ko__iexact": rare_ko}),
        (f"OG {common_og} (most common)", {"egg_og__iexact": common_og}),
        (f"OG {rare_og} (rare)", {"egg_og__iexact": rare_og}),
        (f"Pfam {pfam}", {"pfam__iexact": pfam}),
        (f"Pfam {pfam.lower()} (case fallback)", {"pfam__iexact": pfam.lower()}),
        ("description contains 'transporter'", {"egg_desc__icontains": "transporter"}),
        (f"genus {genus} (largest)", {"taxon__tax_genus__iexact": genus}),
        ("phylum contains 'bacteria'", {"taxon__tax_phylum__icontains": "bacteria"}),
        ("domain Bacteria", {"taxon__tax_domain__iexact": "Bacteria"}),
        ("n_samples >= 100", {"min_samples": 100}),
        (f"KO {common_ko} + phylum contains 'bacteria'",
         {"kegg_ko_set__ko__iexact": common_ko, "taxon__tax_phylum__icontains": "bacteria"}),
        (f"Pfam {pfam} + n_samples >= 100", {"pfam__iexact": pfam, "min_samples": 100}),
    ]


def timed(fn):
    start = time.perf_counter()
    result = fn()
    return result, time.perf_counter() - start


def main():
    args = parse_args()
    setup_django(args)
    from genes import duck
    from genes.rep_search import rep_table_data

    release = duck.release()
    print(f"release {release['version']} at {duck.release_dir()} "
          f"({release['tables']['reps']['rows']:,} reps), DuckDB threads={args.threads}, "
          f"memory={args.memory_limit}\n")
    print(f"{'search':52} {'matches':>12} {'build':>7} {'count':>7} {'page 1':>7} "
          f"{'sorted':>7}")
    for label, cleaned in searches(duck):
        try:
            data, t_build = timed(lambda: rep_table_data(cleaned))
            n, t_count = timed(lambda: len(data))
            _, t_page = timed(lambda: data.fetch(0, 25))
            sorted_data = rep_table_data(cleaned)
            sorted_data.order_by(["-n_samples"])
            sorted_data._count = n
            _, t_sorted = timed(lambda: sorted_data.fetch(0, 25))
            print(f"{label[:52]:52} {n:>12,} {t_build:>6.2f}s {t_count:>6.2f}s "
                  f"{t_page:>6.2f}s {t_sorted:>6.2f}s", flush=True)
        except duck.QueryTimeout:
            print(f"{label[:52]:52} timed out after {args.timeout:g}s", flush=True)
    print("\nbuild = form values -> SQL (includes the taxa / Pfam lookups); count = "
          "COUNT(*) for the result size; page 1 = first 25 rows in rep_id order "
          "(+ lineage and pathways); sorted = first 25 by n_samples desc.")
    bench_details(duck, args)


def bench_details(duck, args):
    from genes import detail

    print("\npicking the largest cluster, contig and sample ...", flush=True)
    rep = duck.query("SELECT rep_id, rep, gene_count FROM reps "
                     "ORDER BY gene_count DESC LIMIT 1", timeout=0)[0]
    contig = duck.query("SELECT contig_id, contig, gene_count, length FROM contigs "
                        "ORDER BY gene_count DESC LIMIT 1", timeout=0)[0]
    sample = duck.query("SELECT sample_id, sample, n_clusters FROM samples "
                        "ORDER BY n_clusters DESC LIMIT 1", timeout=0)[0]

    def members_csv():
        return len(detail.member_export_rows(rep["rep_id"])[1])

    def sample_middle():
        return detail.sample_reps_data(sample["sample_id"], sample["n_clusters"]) \
            .fetch(sample["n_clusters"] // 2, 25)

    def sample_page():
        return detail.sample_reps_data(sample["sample_id"], sample["n_clusters"]).fetch(0, 25)

    def sample_ascending():
        data = detail.sample_reps_data(sample["sample_id"], sample["n_clusters"])
        data.order_by(["abundance"])
        return data.fetch(0, 25)

    steps = [
        (f"cluster {rep['rep']} ({rep['gene_count']:,} members)", [
            ("lookup", lambda: duck.rep_id(rep["rep"])),
            ("annotations", lambda: detail.rep_detail(rep["rep_id"])),
            ("count members", lambda: len(detail.rep_members_data(rep["rep_id"], rep["rep"]))),
            ("members page 1", lambda: detail.rep_members_data(rep["rep_id"], rep["rep"])
             .fetch(0, 25)),
            ("members CSV" if rep["gene_count"] <= 100_000 else None, members_csv),
        ]),
        (f"contig {contig['contig']} ({contig['gene_count']:,} genes, "
         f"{contig['length']:,} bp)", [
            ("lookup", lambda: duck.contig_id(contig["contig"])),
            ("contig + sample", lambda: detail.contig_detail(contig["contig_id"])),
            ("genes + clusters", lambda: detail.contig_genes(contig["contig_id"],
                                                             contig["contig"])),
        ]),
        (f"sample {sample['sample']} ({sample['n_clusters']:,} clusters)", [
            ("lookup", lambda: duck.sample_id(sample["sample"])),
            ("metadata", lambda: detail.sample_detail(sample["sample_id"])),
            ("page 1 (most abundant)", sample_page),
            ("page in the middle", sample_middle),
            ("page 1 (least abundant)", sample_ascending),
        ]),
    ]
    for title, timings in steps:
        print(f"\n{title}\n  {'':28} {'first':>7} {'again':>7}")
        for label, fn in timings:
            if label is None:
                continue
            try:
                _, first = timed(fn)
                _, again = timed(fn)
                print(f"  {label:28} {first:6.2f}s {again:6.2f}s", flush=True)
            except duck.QueryTimeout:
                print(f"  {label:28} timed out after {args.timeout:g}s", flush=True)
    print(f"\nDuckDB object cache (Parquet footers of the tables used above): "
          f"{duck.cache_memory() / 1e6:,.1f} MB")


if __name__ == "__main__":
    main()
