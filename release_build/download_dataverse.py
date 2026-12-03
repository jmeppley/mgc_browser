#!/usr/bin/env python3
"""
Download the public ALOHA Gene Catalog files from Harvard Dataverse
(doi:10.7910/DVN/YTD1HS, CC0) for build_release.py.

Files keep the dataset's folders (contigs/, genes/, abundances/) under --out.
Each file is checked against the MD5 that Dataverse publishes. A rerun skips
files that are already complete and resumes partial ones (<name>.part), so an
interrupted download can just be started again.

By default it skips the sequence files (genes/sequences/*.faa.xz, *.ffn.xz,
~16 GB), which build_release.py doesn't use yet; --sequences adds them. It
always skips mgc.samples.tab, a copy of mgc.samples.parquet for browsing on the
web (Dataverse serves its ingested version, which doesn't match the MD5).
--no-abundances skips the abundance files (abundances/, most of the download),
for a release built with build_release.py --no-abundances.

Usage:
  python release_build/download_dataverse.py --out /data/mgc/dataverse --dry-run
  python release_build/download_dataverse.py --out /data/mgc/dataverse
  python release_build/build_release.py --src /data/mgc/dataverse --version 3.1 \\
      --out /data/mgc/releases/3.1 --temp-dir /scratch/duckdb_tmp

Needs only the Python standard library.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

SERVER = "https://dataverse.harvard.edu"
DOI = "doi:10.7910/DVN/YTD1HS"
USER_AGENT = "mgc-release-download/1.0"
CHUNK = 8 * 1024 * 1024


def get(url: str, headers: dict | None = None):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    return urllib.request.urlopen(request, timeout=120)


def dataset_files(server: str, doi: str, version: str) -> tuple[str, list[dict]]:
    """The dataset's title and its files: id, path (folder/name), size, md5."""
    url = f"{server}/api/datasets/:persistentId/versions/{version}?persistentId={doi}"
    with get(url) as response:
        data = json.load(response)["data"]
    title = next((f["value"] for f in data.get("metadataBlocks", {}).get("citation", {}).get("fields", [])
                  if f.get("typeName") == "title"), doi)
    files = []
    for entry in data["files"]:
        df = entry["dataFile"]
        folder = entry.get("directoryLabel") or ""
        files.append({"id": df["id"], "path": str(Path(folder) / df["filename"]),
                      "size": df.get("filesize"), "md5": df.get("md5")})
    return title, files


SKIPPED_SUFFIXES = (".tab",)  # text copies of Parquet tables, for browsing on Dataverse
SEQUENCE_SUFFIXES = (".faa.xz", ".ffn.xz")
ABUNDANCE_FILES = "mgc.abundance_"  # abundances/mgc.abundance_<depth>m_<filter>.parquet


def wanted(files: list[dict], sequences: bool, abundances: bool = True) -> list[dict]:
    """Files to fetch: all but the .tab copies, the sequence files unless sequences=True,
    and the abundance files unless abundances=True."""
    skip = SKIPPED_SUFFIXES + (() if sequences else SEQUENCE_SUFFIXES)
    return [f for f in files if not f["path"].endswith(skip)
            and (abundances or not Path(f["path"]).name.startswith(ABUNDANCE_FILES))]


def md5sum(path: Path) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        while block := handle.read(CHUNK):
            digest.update(block)
    return digest.hexdigest()


def download(server: str, info: dict, out: Path) -> None:
    """Fetch one file into out/<path>, resuming <path>.part, then check its MD5."""
    dest = out / info["path"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    done = part.stat().st_size if part.exists() else 0
    if info["size"] and done > info["size"]:
        part.unlink()
        done = 0
    url = f"{server}/api/access/datafile/{info['id']}"
    start = time.time()
    if not info["size"] or done < info["size"]:
        headers = {"Range": f"bytes={done}-"} if done else {}
        with get(url, headers) as response:
            if done and response.status != 206:  # server ignored the range: start over
                done = 0
            with open(part, "ab" if done else "wb") as handle:
                while block := response.read(CHUNK):
                    handle.write(block)
    if info["md5"] and md5sum(part) != info["md5"]:
        part.unlink()
        raise RuntimeError(f"{info['path']}: MD5 mismatch; deleted the partial file, run again")
    part.rename(dest)
    mb = dest.stat().st_size / 1e6
    print(f"  {info['path']}: {mb:,.0f} MB in {time.time() - start:.0f} s", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, type=Path, help="folder to download into")
    ap.add_argument("--sequences", action="store_true", help="also fetch the .faa/.ffn.xz files")
    ap.add_argument("--no-abundances", action="store_true",
                    help="skip the abundance files (for build_release.py --no-abundances)")
    ap.add_argument("--version", default=":latest-published",
                    help="dataset version, e.g. 1.0 (default: latest published)")
    ap.add_argument("--verify", action="store_true",
                    help="also re-check the MD5 of files already downloaded (slow)")
    ap.add_argument("--dry-run", action="store_true", help="list what would be fetched")
    ap.add_argument("--server", default=SERVER)
    ap.add_argument("--doi", default=DOI)
    args = ap.parse_args()

    title, files = dataset_files(args.server, args.doi, args.version)
    files = wanted(files, args.sequences, not args.no_abundances)
    todo = []
    for info in files:
        dest = args.out / info["path"]
        complete = dest.exists() and (info["size"] is None or dest.stat().st_size == info["size"])
        if complete and args.verify and info["md5"] and md5sum(dest) != info["md5"]:
            print(f"  {info['path']}: MD5 mismatch, fetching again")
            dest.rename(dest.with_name(dest.name + ".bad"))
            complete = False
        if not complete:
            todo.append(info)
    total = sum(f["size"] or 0 for f in todo) / 1e9
    print(f"{title}: {len(files)} files, {len(files) - len(todo)} already here, "
          f"{len(todo)} to fetch ({total:,.1f} GB) into {args.out}")
    if args.dry_run:
        for info in todo:
            print(f"  {info['path']}  {(info['size'] or 0) / 1e6:,.0f} MB")
        return
    failed = []
    for info in todo:
        try:
            download(args.server, info, args.out)
        except Exception as err:  # keep going; a rerun retries
            print(f"  {info['path']}: FAILED ({err})", file=sys.stderr)
            failed.append(info["path"])
    if failed:
        sys.exit(f"{len(failed)} file(s) failed; run the same command again to retry them")
    print("All files downloaded and checked.")


if __name__ == "__main__":
    main()
