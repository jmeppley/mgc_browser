"""Shared test setup: a release built from the committed tiny test subset.

The session fixture builds a fresh release from test/test_data with
release_build/build_release.py (about 10 s) and points the app at it, so the
tests always exercise the current build script. To reuse an existing release
instead (faster while iterating), set MGC_TEST_RELEASE to its folder.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def build_test_release(out: Path) -> Path:
    subprocess.run(
        [sys.executable, str(REPO / "release_build" / "build_release.py"),
         "--src", str(REPO / "test" / "test_data"), "--version", "test",
         "--out", str(out), "--threads", "2", "--memory-limit", "2GB"],
        check=True, capture_output=True, text=True,
    )
    return out


@pytest.fixture(scope="session", autouse=True)
def release_dir(tmp_path_factory):
    """Folder of the release the tests run against."""
    from django.conf import settings
    from genes import duck

    existing = os.environ.get("MGC_TEST_RELEASE")
    path = Path(existing) if existing else build_test_release(
        tmp_path_factory.mktemp("release") / "test_release")
    settings.MGC_RELEASE_DIR = str(path)
    duck.reset()
    yield path
    duck.reset()
