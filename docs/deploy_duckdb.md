# Deploying the public site

The site runs as one Docker Compose project (`mgc-duck`) with one container,
`mgc_duck_web`. There is no database server: DuckDB reads the scientific data from
the release folder, which is mounted read-only. The app's own small database (admin
accounts, sessions) is SQLite at `/data/db.sqlite3` in the volume `mgc_duck_data`.

The pages are public: nobody needs an account to browse. Only the Django admin
(`<prefix>/admin/`) needs a login. To make every page require one, for example for
a copy holding unpublished data, set `MGC_REQUIRE_LOGIN=true` in `.env`.

## 1. Check out the code

```bash
git clone git@github.com:jmeppley/mgc_browser.git mgc_browser_duck
cd mgc_browser_duck
git checkout duckdb
```

## 2. Settings

```bash
cp env/deploy.env.example .env
```

Edit `.env`:

- `MGC_RELEASE_HOST_DIR`: the release folder on the server, the one with
  `manifest.json` and the `*.parquet` files. The container runs as uid 1000, so
  the folder must be readable by that user (world-readable is fine).
- `DJANGO_ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`: the public host name.
  Keep `localhost,127.0.0.1` in `DJANGO_ALLOWED_HOSTS` for the health check.
  `CSRF_TRUSTED_ORIGINS` (`https://<host>`) is needed for the admin login form.
- `URL_PREFIX`: the path the reverse proxy forwards (step 5).
- `MGC_DUCK_PORT`: the host port, bound to 127.0.0.1 only (8002 on glutamate).

`DJANGO_SECRET_KEY` can stay empty: the container then makes one on first start
and keeps it in the `mgc_duck_data` volume.

`.env` is ignored by git. The defaults fit about 16 GB: 2 gunicorn workers × 4
threads, each worker with a DuckDB connection limited to 6 GB.

## 3. Build and start

```bash
docker compose up -d --build
docker compose ps          # STATUS should become "healthy" within a minute
docker compose logs -f web
```

The build runs on the host's network, because on glutamate the default build
network can't resolve host names, so `pip install` failed. The running container
needs no internet access.

DuckDB is installed from conda-forge, version `DUCKDB_VERSION` (default 1.5.3).
glutamate's CPU (Xeon E7 v2) lacks AVX2. PyPI's DuckDB wheels, and conda-forge's 2.0
builds, die there with "Illegal instruction", which shows up as the container
restarting with exit code 132. On a newer CPU you can set `DUCKDB_VERSION=2.0.0`
in `.env` and rebuild.

At start the container runs `migrate`, which creates the SQLite tables, and then
starts gunicorn. The health check loads `<prefix>/genes/`, which also confirms the
release is mounted. 

A quick test from the server (make sure the path matches URL_PREFIX set in the .env file):

```bash
curl -sI http://127.0.0.1:8002/services/mgc/genes/ | head -1
```

## 4. Admin account

```bash
docker compose exec web python manage.py createsuperuser
```

Log in at `<prefix>/admin/`. Accounts from another Django site can be copied with
`manage.py import_users users.json`, which reads `manage.py dumpdata auth.user`
output, password hashes included.

## 5. Reverse proxy

Forward the prefix to the host port and keep the path: the app expects to see the
prefix and strips it itself.

JupyterHub (its proxy serves `/services/<name>/` for an external service, path
kept, and adds no login of its own). In `jupyterhub_config.py`:

```python
c.JupyterHub.services = [
    # ... existing services ...
    {"name": "mgc-duck", "url": "http://127.0.0.1:8002"},
]
```

Then restart JupyterHub. The service name has to match the prefix
(`/services/mgc-duck`).

nginx:

```nginx
location /services/mgc-duck/ {
    proxy_pass http://127.0.0.1:8002;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 130s;
}
```

Apache:

```apache
ProxyPass        /services/mgc-duck/ http://127.0.0.1:8002/services/mgc-duck/ timeout=130
ProxyPassReverse /services/mgc-duck/ http://127.0.0.1:8002/services/mgc-duck/
ProxyPreserveHost On
```

With nginx or Apache, the 130 s read timeout is above gunicorn's 120 s and DuckDB's
60 s query limit, so slow queries get the app's "took too long" page instead of a
proxy error.

## Crawlers

The list pages have sort and page links over millions of rows, so a search-engine
crawler following them would never finish, and every request is a real query.
Every page carries `<meta name="robots" content="noindex, nofollow">`. The home
page is `index, nofollow`, so it can show up in search results. The app also serves
a `robots.txt` that allows only the home page. Crawlers read `robots.txt` only at
the host's root, though, so under a prefix it applies only if the host's own
`robots.txt` has the same lines (see `<prefix>/robots.txt`). The meta tags apply
either way.

## Updating

- **New code:** `git pull` (or `git checkout app-v<version>`), then
  `docker compose up -d --build`. The page footer shows the app and data versions.
  To keep the previous image for a rollback, tag it first:
  `docker tag mgc-duck-web mgc-duck-web:$(cat VERSION)`. If the new code needs a
  newer release layout, `manage.py check` (run by the entrypoint's `migrate`) stops
  the container with a "rebuild it" message; see `docs/versioning.md`.
- **New release:** change `MGC_RELEASE_HOST_DIR` in `.env`, then run
  `docker compose up -d`. This recreates the container; the admin accounts and the
  secret key are kept in the volume.
- **Benchmarks against the mounted release:**

  ```bash
  docker compose exec web python scripts/bench_queries.py /release
  ```

## Notes

- **Memory:** `MGC_DUCK_MEM_LIMIT` caps the container. Keep
  `GUNICORN_WORKERS × DUCKDB_MEMORY_LIMIT` plus 1–2 GB under it. Large sorts
  spill to `/data/duckdb_tmp` instead of failing.
- **Back up** the `mgc_duck_data` volume for the admin accounts. Everything else is
  rebuilt from git and the release.
- **Secrets:** `.env` and `.env_compose` used to be tracked in git (on `main`), and
  an old settings file has a hard-coded secret key. They are still in git history,
  so don't reuse those passwords or that key.
