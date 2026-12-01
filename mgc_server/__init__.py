"""The MGC gene-cluster explorer's Django project.

``__version__`` is the app's version (semantic versioning, kept in the
top-level VERSION file). It is separate from the data release's version,
which comes from the release's manifest.json; see docs/versioning.md.
"""
from pathlib import Path

__version__ = (Path(__file__).resolve().parent.parent / "VERSION").read_text().strip()
