# Deploying the DuckDB version

The DuckDB version runs as its own Docker Compose project (`mgc-duck`) next to
the PostgreSQL site, which keeps running from its own checkout:

| | PostgreSQL site (main) | DuckDB site (duckdb) |
|---|---|---|
| Containers | `genes_db`, `genes_web` | `mgc_duck_web` |
| Host port | 127.0.0.1:8000 | 127.0.0.1:`MGC_DUCK_PORT` (default 8001; 8002 on glutamate, where 8001 is taken) |
| URL prefix | (as configured) | `/services/mgc-duck` |
| Data | Postgres volume | release folder (read-only) + volume `mgc_duck_data` |

There is no database container: the scientific data is read from the release
folder by DuckDB, and the app's own tables (users, sessions) are in SQLite at
`/data/db.sqlite3` inside the `mgc_duck_data` volume.

## 1. Check out the duckdb branch next to the old site

From the existing checkout (the one the PostgreSQL site runs from):

```bash
git fetch
git worktree add ../mgc_browser_duck duckdb
cd ../mgc_browser_duck
```

The old checkout, its `docker-compose.yaml` and its `.env_compose` are untouched.

## 2. Settings

```bash
cp env/deploy.env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(50))"   # paste as DJANGO_SECRET_KEY
```

Edit `.env`:

- `DJANGO_SECRET_KEY`: the value printed above.
- `MGC_RELEASE_HOST_DIR`: the release folder on the server, the one with
  `manifest.json` and the `*.parquet` files.
- `DJANGO_ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`: the public host name.
  Keep `localhost,127.0.0.1` in `DJANGO_ALLOWED_HOSTS` for the health check.
- `URL_PREFIX`: the path the reverse proxy will forward (step 5).

`.env` is ignored by git. The defaults fit about 16 GB: 2 gunicorn workers × 4
threads, each worker with a DuckDB connection limited to 6 GB.

## 3. Build and start

```bash
docker compose up -d --build
docker compose ps          # STATUS should become "healthy" within a minute
docker compose logs -f web
```

The build runs on the host's network, because on glutamate the default build
network can't resolve host names, so `pip install` failed.

DuckDB is installed from conda-forge, version `DUCKDB_VERSION` (default 1.5.3).
glutamate's CPU (Xeon E7 v2) lacks AVX2. PyPI's DuckDB wheels, and conda-forge's 2.0
builds, die there with "Illegal instruction", which shows up as the container
restarting with exit code 132. On a newer CPU you can set `DUCKDB_VERSION=2.0.0`
in `.env` and rebuild.

At start the container runs `migrate`, which creates the SQLite tables, and then
starts gunicorn. The health check loads `<prefix>/genes/`, which also confirms the
release is mounted. A quick test from the server:

```bash
curl -sI http://127.0.0.1:8001/services/mgc-duck/genes/ | head -1
```

## 4. Copy the user accounts from the PostgreSQL site

Export the users from the old site's container, using its own settings module:

```bash
docker exec genes_web python manage.py dumpdata auth.user --indent 1 \
    --settings mgc_server.settings_docker > users.json
```

Import them into the new site. The command copies password hashes, so everyone
keeps their password. It also keeps names, email, staff and superuser flags, and
dates. Groups and per-user permissions are skipped.

```bash
docker cp users.json mgc_duck_web:/data/users.json
docker compose exec web python manage.py import_users /data/users.json
docker compose exec web rm /data/users.json
rm users.json
```

`users.json` contains password hashes, so delete it afterwards, as above. Run
the import again at any time: existing usernames are updated, not duplicated. To
add an account by hand instead:

```bash
docker compose exec web python manage.py createsuperuser
```

## 5. Reverse proxy

Forward the new prefix to port 8001 and keep the path. The app expects to see
the prefix and strips it itself.

nginx:

```nginx
location /services/mgc-duck/ {
    proxy_pass http://127.0.0.1:8001;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 130s;
}
```

Apache:

```apache
ProxyPass        /services/mgc-duck/ http://127.0.0.1:8001/services/mgc-duck/ timeout=130
ProxyPassReverse /services/mgc-duck/ http://127.0.0.1:8001/services/mgc-duck/
ProxyPreserveHost On
```

The 130 s read timeout is above gunicorn's 120 s and DuckDB's 60 s query limit,
so slow queries get the app's "took too long" page instead of a proxy error.

## Updating

- **New code:** `git pull` in the worktree, then `docker compose up -d --build`.
- **New release:** change `MGC_RELEASE_HOST_DIR` in `.env`, then run
  `docker compose up -d`. This recreates the container; users and sessions are
  kept in the volume.
- **Benchmarks against the mounted release:**

  ```bash
  docker compose exec web python scripts/bench_queries.py /release
  ```

## Notes

- **Memory:** `MGC_DUCK_MEM_LIMIT` caps the container. Keep
  `GUNICORN_WORKERS × DUCKDB_MEMORY_LIMIT` plus 1–2 GB under it. Large sorts
  spill to `/data/duckdb_tmp` instead of failing.
- **Back up** the `mgc_duck_data` volume for users and sessions. Everything else
  is rebuilt from git and the release.
- **Secrets:** `.env` and `.env_compose` used to be tracked in git, and the old
  site's settings file has a hard-coded secret key. Both are still in git
  history, so consider changing the PostgreSQL passwords and that key.
- **If `duckdb` is merged into `main`:** pulling the merge on the old site's
  checkout deletes its `.env_compose`, because this branch untracks it. Copy the
  file aside first.
