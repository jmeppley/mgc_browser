"""Tests for building from the Dataverse layout and comparing releases (release_build/)."""
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from .conftest import REPO

sys.path.insert(0, str(REPO / "release_build"))
import build_release  # noqa: E402
import download_dataverse  # noqa: E402


def run(*args, check=True):
    return subprocess.run([sys.executable, *map(str, args)], check=check,
                          capture_output=True, text=True)


@pytest.fixture(scope="module")
def dataverse_src(tmp_path_factory):
    """test/test_data rewritten in the Dataverse download's layout."""
    out = tmp_path_factory.mktemp("dv") / "src"
    run(REPO / "test" / "make_dataverse_layout.py", "--src", REPO / "test" / "test_data", "--out", out)
    return out


def test_dataverse_layout_is_split_and_wide(dataverse_src):
    assert len(list((dataverse_src / "contigs").glob("mgc.contigs.*.parquet"))) == 4
    assert len(list((dataverse_src / "genes").glob("mgc.genes.*.parquet"))) == 4
    wide = dataverse_src / "abundances" / "mgc.abundance_0025m_00-20.parquet"
    cols = [r[0] for r in duckdb.sql(f"DESCRIBE SELECT * FROM '{wide}'").fetchall()]
    assert cols[0] == "Gene_id" and len(cols) > 2 and all("-0025" in c for c in cols[1:])


def test_dataverse_build_matches_the_normal_build(dataverse_src, release_dir, tmp_path):
    out = tmp_path / "release"
    run(REPO / "release_build" / "build_release.py", "--src", dataverse_src, "--version", "test",
        "--out", out, "--threads", "2", "--memory-limit", "2GB")
    result = run(REPO / "release_build" / "compare_releases.py", release_dir, out, check=False)
    assert result.returncode == 0, result.stdout
    assert "The releases match." in result.stdout


def test_compare_reports_differences(release_dir, tmp_path):
    copy = tmp_path / "copy"
    shutil.copytree(release_dir, copy)
    duckdb.sql(f"COPY (SELECT * REPLACE (depth + 1 AS depth) FROM '{release_dir / 'samples.parquet'}' "
               f"ORDER BY sample_id) TO '{copy / 'samples.parquet'}' (FORMAT parquet)")
    result = run(REPO / "release_build" / "compare_releases.py", release_dir, copy, check=False)
    assert result.returncode == 1
    assert "samples: values differ in depth" in result.stdout
    assert "only in A" in result.stdout and "only in B" in result.stdout


def test_source_files_must_be_single_or_split(tmp_path):
    for name in build_release.SOURCE_FILES.values():
        (tmp_path / name).touch()
    assert build_release.find_sources(tmp_path)["genes"] == [tmp_path / "mgc.genes.parquet"]
    (tmp_path / "genes").mkdir()
    (tmp_path / "genes" / "mgc.genes.part1.parquet").touch()
    with pytest.raises(SystemExit, match="both"):
        build_release.find_sources(tmp_path)
    (tmp_path / "mgc.genes.parquet").unlink()
    assert build_release.find_sources(tmp_path)["genes"] == [tmp_path / "genes" / "mgc.genes.part1.parquet"]
    (tmp_path / "mgc.taxa.parquet").unlink()
    with pytest.raises(SystemExit, match="no mgc.taxa.parquet"):
        build_release.find_sources(tmp_path)


def test_download_skips_tab_copies_and_sequences_unless_asked():
    files = [{"path": p} for p in ("mgc.taxa.parquet", "mgc.samples.tab", "genes/sequences/x.faa.xz",
                                   "genes/sequences/x.ffn.xz", "genes/mgc.genes.x.parquet")]
    assert [f["path"] for f in download_dataverse.wanted(files, False)] == [
        "mgc.taxa.parquet", "genes/mgc.genes.x.parquet"]
    assert len(download_dataverse.wanted(files, True)) == 4


def test_compare_sources_finds_duplicates_and_missing_keys(dataverse_src, tmp_path):
    src = tmp_path / "src"
    shutil.copytree(dataverse_src, src)
    contigs = sorted((src / "contigs").glob("*.parquet"))
    # Drop every other contig from one file and copy another file's contigs into it.
    duckdb.sql(f"COPY (SELECT * FROM '{contigs[-1]}' WHERE hash(Contig_id) % 2 = 0 "
               f"UNION ALL SELECT * FROM '{contigs[0]}') TO '{tmp_path / 'x.parquet'}' (FORMAT parquet)")
    shutil.move(tmp_path / "x.parquet", contigs[-1])
    result = run(REPO / "scripts" / "compare_sources.py", REPO / "test" / "test_data", src,
                 "--tables", "contigs", "genes")
    out = result.stdout.split("=== genes")
    assert "duplicated keys by the files holding their copies" in out[0]
    assert f"'{contigs[0].name}', '{contigs[-1].name}'" in out[0]
    assert "keys only in B: 0" in out[0] and "keys only in A: 0" not in out[0]
    assert "keys only in A: 0" in out[1] and "differing values by column:\n    none" in out[1]
