# The MGC gene-cluster explorer (DuckDB version). See docs/deploy_duckdb.md.
#
# The image holds only the app; the data release is mounted read-only at
# /release and the app's own data (SQLite, DuckDB spill space) lives in /data.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -q -r requirements.txt

COPY . .

# Static files are collected into the image and served by WhiteNoise. The
# secret key here is only for this build step; the container gets its own.
RUN DJANGO_SECRET_KEY=collectstatic-only python manage.py collectstatic --noinput -v 0

RUN useradd --create-home --uid 1000 mgc \
    && mkdir -p /data /release \
    && chown mgc:mgc /data
USER mgc

ENV MGC_RELEASE_DIR=/release \
    DJANGO_SQLITE_PATH=/data/db.sqlite3 \
    DUCKDB_TEMP_DIR=/data/duckdb_tmp \
    GUNICORN_WORKERS=2 \
    GUNICORN_THREADS=4

EXPOSE 8000

# The about page needs no login but reads the release manifest, so it also
# checks that the release is mounted.
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:8000' + os.environ.get('URL_PREFIX', '').rstrip('/') + '/genes/', timeout=8)"

ENTRYPOINT ["docker/entrypoint.sh"]
