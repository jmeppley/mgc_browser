#!/bin/sh
# Container start: create/upgrade the app's SQLite tables, then serve.
#
# gthread workers: each worker process opens one DuckDB connection (shared by
# its threads, each with its own cursor; see genes/duck.py). The timeout is
# above DUCKDB_QUERY_TIMEOUT so DuckDB stops a slow query before gunicorn
# would kill the worker.
set -e

mkdir -p "$(dirname "$DJANGO_SQLITE_PATH")" "${DUCKDB_TEMP_DIR:-/data/duckdb_tmp}"
python manage.py migrate --noinput

exec gunicorn mgc_server.wsgi \
    --worker-class gthread \
    --workers "${GUNICORN_WORKERS:-2}" \
    --threads "${GUNICORN_THREADS:-4}" \
    --timeout "${GUNICORN_TIMEOUT:-120}" \
    --bind 0.0.0.0:8000 \
    --access-logfile - \
    "$@"
