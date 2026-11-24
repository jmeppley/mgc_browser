"""Tests for the DuckDB data layer (genes/duck.py)."""
import pytest

from genes import duck


def test_every_manifest_table_has_a_view_with_matching_rows():
    tables = duck.release()["tables"]
    assert {"reps", "rep_lookup", "abundance_by_rep", "taxa", "samples"} <= set(tables)
    for name, info in tables.items():
        assert duck.scalar(f'SELECT count(*) FROM "{name}"') == info["rows"], name


def test_release_version_comes_from_manifest():
    assert duck.release()["version"] == "test"


def test_query_returns_dicts_and_rows():
    rows = duck.query("SELECT rep_id, rep FROM reps ORDER BY rep_id LIMIT 2")
    assert len(rows) == 2 and set(rows[0]) == {"rep_id", "rep"}
    columns, tuples = duck.query_rows("SELECT rep_id, rep FROM reps ORDER BY rep_id LIMIT 2")
    assert columns == ["rep_id", "rep"]
    assert tuples == [(r["rep_id"], r["rep"]) for r in rows]


def test_string_ids_round_trip():
    rep = duck.query("SELECT rep_id, rep FROM reps ORDER BY rep_id DESC LIMIT 1")[0]
    assert duck.rep_id(rep["rep"]) == rep["rep_id"]
    contig = duck.query("SELECT contig_id, contig FROM contigs LIMIT 1")[0]
    assert duck.contig_id(contig["contig"]) == contig["contig_id"]
    sample = duck.query("SELECT sample_id, sample FROM samples LIMIT 1")[0]
    assert duck.sample_id(sample["sample"]) == sample["sample_id"]


@pytest.mark.parametrize("lookup", [duck.rep_id, duck.contig_id, duck.sample_id])
def test_unknown_ids_return_none(lookup):
    assert lookup("no_such_id") is None


def test_parameters_are_bound_not_formatted():
    # A classic injection string is just an id that doesn't exist.
    assert duck.rep_id("x' OR '1'='1") is None
    assert duck.scalar("SELECT ?::VARCHAR", ["it's"]) == "it's"


def test_slow_query_times_out():
    with pytest.raises(duck.QueryTimeout):
        duck.scalar("SELECT sum(hash(i)) FROM range(100000000000) t(i)", timeout=0.5)
    # the connection is still usable afterwards
    assert duck.scalar("SELECT 1") == 1


def test_stream_rows_in_batches():
    columns, rows = duck.stream_rows("SELECT i, i * 2 AS j FROM range(25) t(i) ORDER BY i",
                                     batch=10)
    assert columns == ["i", "j"]
    assert list(rows) == [(i, i * 2) for i in range(25)]


def test_stream_rows_closed_early_and_timeout():
    _, rows = duck.stream_rows("SELECT i FROM range(1000) t(i)", batch=10)
    assert next(rows) == (0,)
    rows.close()
    with pytest.raises(duck.QueryTimeout):
        duck.stream_rows("SELECT sum(hash(i)) FROM range(100000000000) t(i)", timeout=0.5)
    assert duck.scalar("SELECT 1") == 1


def test_new_connection_after_fork(monkeypatch):
    first = duck.connection()
    assert duck.connection() is first
    monkeypatch.setattr(duck.os, "getpid", lambda: -1)
    second = duck.connection()
    assert second is not first
    assert duck.scalar("SELECT count(*) FROM samples") > 0


def test_parquet_metadata_is_cached():
    assert duck.scalar("SELECT current_setting('parquet_metadata_cache')") is True
    duck.scalar("SELECT count(*) FROM abundance_by_sample WHERE sample_id = 1")
    assert duck.cache_memory() > 0


def test_temp_directory_comes_from_settings(settings, tmp_path):
    settings.DUCKDB_TEMP_DIR = str(tmp_path / "spill")
    duck.reset()
    try:
        assert duck.scalar("SELECT current_setting('temp_directory')") == str(tmp_path / "spill")
    finally:
        settings.DUCKDB_TEMP_DIR = ""
        duck.reset()
