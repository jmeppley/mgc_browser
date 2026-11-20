# The MGC gene-cluster explorer (DuckDB version). See docs/deploy_duckdb.md.
#
# The image holds only the app; the data release is mounted read-only at
# /release and the app's own data (SQLite, DuckDB spill space) lives in /data.
#
# DuckDB comes from conda-forge, not PyPI: the PyPI wheels (and conda-forge's
# 2.0 builds) need CPU instructions (AVX2 and newer) that older servers such as
# glutamate (Xeon E7 v2) lack, and crash with "Illegal instruction". conda-forge's
# python-duckdb 1.5.3 runs there. On a newer CPU, build with
# --build-arg DUCKDB_VERSION=2.0.0 (or set DUCKDB_VERSION in .env for compose).
FROM mambaorg/micromamba:2.10.0-debian12-slim

ARG DUCKDB_VERSION=1.5.3

USER root
ENV PATH=/opt/conda/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN micromamba install -y -n base -c conda-forge \
        python=3.12 pip "python-duckdb=${DUCKDB_VERSION}" \
    && micromamba clean --all --yes

WORKDIR /app

# Everything else from PyPI; requirements.txt's duckdb pin is for development.
COPY requirements.txt .
RUN grep -v '^duckdb' requirements.txt > /tmp/requirements.txt \
    && pip install -q -r /tmp/requirements.txt \
    && python -c "import duckdb; print('DuckDB', duckdb.__version__)"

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
