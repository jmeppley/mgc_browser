"""DuckDB access to the scientific data in a release folder.

The release (built by release_build/build_release.py) is a folder of Parquet
tables plus manifest.json. This module gives each process one in-memory DuckDB
connection with a view per release table, so application SQL can say
``FROM reps`` without knowing where the files live. Moving the release to
``s3://`` later only changes ``settings.MGC_RELEASE_DIR``.

Usage::

    from genes import duck
    rows = duck.query("SELECT rep, gene_count FROM reps WHERE rep_id = ?", [rid])
    rid = duck.rep_id("HOT224_1_0025m_c12_3")   # None if unknown

Rules for callers:

- Always pass user input as bound parameters (``?``); never format it into SQL.
- Every call gets its own cursor, so concurrent requests in one process
  (gunicorn threads) don't share result state.
- Queries are interrupted after ``settings.DUCKDB_QUERY_TIMEOUT`` seconds
  (override per call with ``timeout=``) and raise ``QueryTimeout``.

The connection is opened lazily and re-opened if the process id changes, so a
connection is never shared across a gunicorn fork.

Parquet footers are cached per connection (``parquet_metadata_cache``): the
release is read-only, and the big tables' footers (~75,000 row groups for the
abundance tables) took ~2.5 s to read on every query. On the full release the
cache costs roughly 30-70 MB per abundance table per process, the first time
a query touches that table; ``cache_memory()`` reports it.
"""
from __future__ import annotations

import json
import os
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator, Sequence

import duckdb
from django.conf import settings


class QueryTimeout(Exception):
    """A query ran longer than its time limit and was interrupted."""


class IncompatibleRelease(Exception):
    """The release folder's layout is one this version of the app can't read."""


# Release layouts (manifest.json "layout", written by build_release.py's
# RELEASE_LAYOUT) this app can read. A release built before layouts were
# recorded is layout 1. When a change needs new tables or columns, bump
# RELEASE_LAYOUT in the build script and raise the minimum here (or keep it, if
# the app still handles the older layout).
MIN_RELEASE_LAYOUT = 1
MAX_RELEASE_LAYOUT = 2


_lock = threading.Lock()
_con: duckdb.DuckDBPyConnection | None = None
_con_pid: int | None = None


def release_dir() -> str:
    """Return the release folder (a local path, or later an s3:// URL)."""
    return str(settings.MGC_RELEASE_DIR)


@lru_cache(maxsize=None)
def _read_manifest(path: str) -> dict:
    with open(Path(path) / "manifest.json") as handle:
        return json.load(handle)


def release() -> dict:
    """Return the release manifest (version, created, tables, checks, ...)."""
    return _read_manifest(release_dir())


def release_layout() -> int:
    """The release's layout number (1 for releases that don't record one)."""
    return int(release().get("layout", 1))


def release_problem() -> str | None:
    """Why this app can't read the release, or None if it can."""
    layout = release_layout()
    if layout < MIN_RELEASE_LAYOUT:
        return (f"release {release().get('version')} at {release_dir()} has layout {layout}, but "
                f"this app needs layout {MIN_RELEASE_LAYOUT} or later; rebuild it with "
                "release_build/build_release.py")
    if layout > MAX_RELEASE_LAYOUT:
        return (f"release {release().get('version')} at {release_dir()} has layout {layout}, "
                f"newer than this app understands ({MAX_RELEASE_LAYOUT}); update the app")
    return None


def has_abundance() -> bool:
    """Whether the release has the abundance tables (built without
    --no-abundances). Without them, pages leave out abundance features."""
    return "abundance_by_rep" in release().get("tables", {})


def table_names() -> list[str]:
    """Names of the tables in the release, as listed in its manifest."""
    return sorted(release()["tables"])


def _open() -> duckdb.DuckDBPyConnection:
    """Open an in-memory connection with one view per release table."""
    if problem := release_problem():
        raise IncompatibleRelease(problem)
    config = {"threads": int(settings.DUCKDB_THREADS),
              "memory_limit": str(settings.DUCKDB_MEMORY_LIMIT)}
    if getattr(settings, "DUCKDB_TEMP_DIR", ""):
        config["temp_directory"] = str(settings.DUCKDB_TEMP_DIR)
    con = duckdb.connect(":memory:", config=config)
    # SET after connecting, not in config: conda-forge's DuckDB 1.5 rejects
    # parquet_metadata_cache at connect time unless it can autoload the
    # (built-in) parquet extension, which needs internet access.
    con.execute("SET GLOBAL parquet_metadata_cache = true")
    base = release_dir().rstrip("/")
    for table in table_names():
        path = f"{base}/{table}.parquet".replace("'", "''")
        con.execute(f'CREATE VIEW "{table}" AS SELECT * FROM read_parquet(\'{path}\')')
    return con


def connection() -> duckdb.DuckDBPyConnection:
    """Return this process's connection, opening it on first use or after a fork."""
    global _con, _con_pid
    pid = os.getpid()
    if _con is None or _con_pid != pid:
        with _lock:
            if _con is None or _con_pid != pid:
                _con = _open()
                _con_pid = pid
    return _con


def reset() -> None:
    """Drop the cached connection and manifest (e.g. after the release dir changes)."""
    global _con, _con_pid
    with _lock:
        if _con is not None and _con_pid == os.getpid():
            _con.close()
        _con = None
        _con_pid = None
    _read_manifest.cache_clear()


def query_rows(sql: str, params: Sequence[Any] | None = None,
               timeout: float | None = None) -> tuple[list[str], list[tuple]]:
    """Run a query and return ``(column_names, rows)``.

    ``timeout`` is in seconds; ``None`` uses ``settings.DUCKDB_QUERY_TIMEOUT``
    and ``0`` means no limit.
    """
    if timeout is None:
        timeout = float(settings.DUCKDB_QUERY_TIMEOUT)
    cursor = connection().cursor()
    timed_out = threading.Event()

    def interrupt():
        timed_out.set()
        cursor.interrupt()

    timer = threading.Timer(timeout, interrupt) if timeout > 0 else None
    try:
        if timer:
            timer.start()
        try:
            result = cursor.execute(sql, params or [])
            rows = result.fetchall()
        except duckdb.Error as err:
            if timed_out.is_set():
                raise QueryTimeout(f"query took longer than {timeout:g} s") from err
            raise
        columns = [d[0] for d in cursor.description] if cursor.description else []
        return columns, rows
    finally:
        if timer:
            timer.cancel()
        cursor.close()


def stream_rows(sql: str, params: Sequence[Any] | None = None, timeout: float | None = None,
                batch: int = 50_000) -> tuple[list[str], Iterator[tuple]]:
    """Like query_rows, but the rows come in batches, for downloads too big to hold.

    The query runs (and can raise QueryTimeout) before this returns. The time
    limit also covers fetching: if it runs out mid-way the iterator stops with
    QueryTimeout. Closing the iterator early (e.g. the client went away)
    releases the cursor.
    """
    if timeout is None:
        timeout = float(settings.DUCKDB_QUERY_TIMEOUT)
    cursor = connection().cursor()
    timed_out = threading.Event()

    def interrupt():
        timed_out.set()
        cursor.interrupt()

    timer = threading.Timer(timeout, interrupt) if timeout > 0 else None

    def finish():
        if timer:
            timer.cancel()
        cursor.close()

    def fetch(call):
        try:
            return call()
        except duckdb.Error as err:
            if timed_out.is_set():
                raise QueryTimeout(f"query took longer than {timeout:g} s") from err
            raise

    if timer:
        timer.start()
    try:
        result = fetch(lambda: cursor.execute(sql, params or []))
        columns = [d[0] for d in cursor.description] if cursor.description else []
    except BaseException:
        finish()
        raise

    def rows() -> Iterator[tuple]:
        try:
            while chunk := fetch(lambda: result.fetchmany(batch)):
                yield from chunk
        finally:
            finish()

    return columns, rows()


def query(sql: str, params: Sequence[Any] | None = None,
          timeout: float | None = None) -> list[dict[str, Any]]:
    """Run a query and return its rows as dicts keyed by column name."""
    columns, rows = query_rows(sql, params, timeout)
    return [dict(zip(columns, row)) for row in rows]


def cache_memory() -> int:
    """Bytes DuckDB holds in its object cache (cached Parquet footers)."""
    return int(scalar("SELECT coalesce(sum(memory_usage_bytes), 0) FROM duckdb_memory() "
                      "WHERE tag = 'OBJECT_CACHE'"))


def scalar(sql: str, params: Sequence[Any] | None = None,
           timeout: float | None = None) -> Any:
    """Run a query and return the first column of the first row (or None)."""
    _, rows = query_rows(sql, params, timeout)
    return rows[0][0] if rows else None


# --- string id -> integer id ------------------------------------------------
# URLs and saved searches use the string ids, which are stable across
# releases; the integer ids can change. Each lookup table is sorted by the
# string, so a point lookup reads a single row group.

def rep_id(rep: str) -> int | None:
    """Integer rep_id for a cluster rep's gene id, or None if not in the release."""
    return scalar("SELECT rep_id FROM rep_lookup WHERE rep = ?", [rep])


def contig_id(contig: str) -> int | None:
    """Integer contig_id for a contig id, or None if not in the release."""
    return scalar("SELECT contig_id FROM contigs WHERE contig = ?", [contig])


def sample_id(sample: str) -> int | None:
    """Integer sample_id for a sample id, or None if not in the release."""
    return scalar("SELECT sample_id FROM samples WHERE sample = ?", [sample])
