"""Queries for the KEGG KO and pathway pages.

KO and pathway names come from the small ``kegg_ko``, ``kegg_pathway`` and
``kegg_ko_pathway`` tables. The gene clusters on both pages are a reps search
(``rep_search.rep_table_data``) with the KO or pathway filter, so they page,
sort and export exactly like the search page.
"""
from __future__ import annotations

from typing import Any

from . import duck
from .duck_table import DuckTableData


def ko_detail(ko: str) -> dict[str, Any] | None:
    """The KO's row (symbol and definition may be None) and its ``pathways``;
    None if the release has neither metadata nor clusters for it."""
    rows = duck.query("SELECT ko, symbol, definition FROM kegg_ko WHERE ko = ?", [ko])
    if rows:
        info = rows[0]
    elif duck.scalar("SELECT 1 FROM rep_families WHERE source = 'kegg' AND family = ? "
                     "LIMIT 1", [ko]):
        info = {"ko": ko, "symbol": None, "definition": None}
    else:
        return None
    info["pathways"] = duck.query(
        "SELECT p.pathway, p.name FROM kegg_ko_pathway kp JOIN kegg_pathway p USING (pathway) "
        "WHERE kp.ko = ? ORDER BY p.pathway", [ko])
    return info


def pathway_detail(pathway: str) -> dict[str, Any] | None:
    """The pathway's row plus ``n_kos``; None if it isn't in the release."""
    rows = duck.query(
        "SELECT p.pathway, p.name, (SELECT count(*) FROM kegg_ko_pathway kp "
        "WHERE kp.pathway = p.pathway) AS n_kos FROM kegg_pathway p WHERE p.pathway = ?",
        [pathway])
    return rows[0] if rows else None


def pathway_kos_data(pathway: str, n_kos: int) -> DuckTableData:
    """The pathway's KOs with symbol, definition and the number of gene clusters
    carrying each (0 if none), most clusters first."""
    clusters = ("SELECT family AS ko, count(*) AS n_clusters FROM rep_families "
                "WHERE source = 'kegg' AND family IN "
                "(SELECT ko FROM kegg_ko_pathway WHERE pathway = ?) GROUP BY family")
    n_clusters = "coalesce(c.n_clusters, 0)"
    return DuckTableData(
        from_sql=(f"FROM kegg_ko_pathway kp LEFT JOIN kegg_ko k USING (ko) "
                  f"LEFT JOIN ({clusters}) c USING (ko) WHERE kp.pathway = ?"),
        columns=f"kp.ko, k.symbol, k.definition, {n_clusters} AS n_clusters",
        params=[pathway, pathway],
        orderable={"ko": "kp.ko", "n_clusters": n_clusters},
        default_order=f"{n_clusters} DESC",
        tiebreak="kp.ko",
        count=n_kos,
    )
