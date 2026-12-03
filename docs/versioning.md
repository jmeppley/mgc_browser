# Versions

Three version numbers, each changing for its own reason. The page footer shows the
first two ("MGC browser 0.9.0 · data release 3.1.0"); the About page also shows the
layout.

| Version | Example | Changes when | Kept in |
|---|---|---|---|
| App | `0.9.0` | new code is deployed | `VERSION` (read by `mgc_server.__version__`), git tag `app-v0.9.0`, image tag `mgc-duck-web:0.9.0` |
| Data release | `3.1.0` | the scientific content changes | `build_release.py --version`, release `manifest.json` `version` |
| Release layout | `2` | the release's tables/columns change in a way the app relies on | `RELEASE_LAYOUT` in `build_release.py`, `manifest.json` `layout` |

## App version

Semantic versioning:

- patch (`0.9.1`): fixes;
- minor (`0.10.0`): new features or pages;
- major: changes that break existing links or saved searches.

`0.9.x` until the public site switches over, then `1.0.0`.

To release one:

1. Bump `VERSION`.
2. Add a `CHANGELOG.md` entry.
3. Commit.
4. `git tag app-v<version>`, then push the tag.

Data-release tags (like `ALOHA_3_1`) are a separate series.

## Release layout

The app reads the release's tables directly, so some app changes need tables or
columns that older release folders lack (for example rep sequences). Then:

1. In `release_build/build_release.py`, change the build and bump `RELEASE_LAYOUT`.
2. In `genes/duck.py`, set `MIN_RELEASE_LAYOUT` / `MAX_RELEASE_LAYOUT` to the layouts
   the app can read. Raise the minimum only if the app can't cope with the old layout.
3. Rebuild the release from the same source files, with the same `--version`. The
   data version doesn't change, because the science didn't.

An app that can't read a release raises `IncompatibleRelease` with what to do
(rebuild the release, or update the app). `manage.py check` reports it, and so do
`migrate` and the Docker entrypoint. A release from before layouts were recorded
counts as layout 1.

| Layout | Change |
|---|---|
| 1 | first recorded layout |
| 2 | abundance tables are optional: `manifest.json` `abundances` says whether the release has them (`build_release.py --no-abundances`). Without them, `reps`' abundance statistics are NULL and `samples` has no `n_clusters`. |

`manifest.json` also records `app_version` and `git_commit` (with `-dirty` for
uncommitted changes) of the code that built the release.
