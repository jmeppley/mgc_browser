"""The genes app has no Django models.

The scientific data (samples, contigs, genes, cluster reps, abundances, taxa,
KEGG) is read-only and lives in the release folder; it is queried with DuckDB
through genes/duck.py. Models for the app's own data (saved searches, export
jobs) will go here when those features are added.
"""
