# Ingest image. Docling is the layout parser. The API image does not install it.
#
# Built like images/python-service.Dockerfile: the dependencies are installed from the
# lock file before any source is copied, and what uv downloads is kept between builds,
# so a change to source code does not install them again. This image's dependencies are
# by far the largest, so this is where that matters most.
FROM ghcr.io/astral-sh/uv:0.13.3 AS uvbin

# Each package's pyproject.toml and nothing else (see python-service.Dockerfile).
FROM python:3.14.8-slim-bookworm AS manifests
WORKDIR /src
COPY libs libs
COPY services services
RUN find libs services -type f ! -name pyproject.toml -delete \
    && find libs services -type d -empty -delete

FROM python:3.14.8-slim-bookworm
COPY --from=uvbin /uv /uvx /usr/local/bin/
RUN apt-get update \
    && apt-get install -y --no-install-recommends tini tesseract-ocr tesseract-ocr-eng \
        libreoffice-writer libreoffice-calc poppler-utils \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin app \
    && mkdir /app && chown app:app /app
WORKDIR /app
# Made by the user the service runs as, so nothing is re-owned afterwards.
USER 10001
ENV UV_LINK_MODE=copy

# 1. Third-party dependencies, from the lock file and the manifests alone.
COPY --chown=10001:10001 pyproject.toml uv.lock ./
COPY --chown=10001:10001 --from=manifests /src/libs libs
COPY --chown=10001:10001 --from=manifests /src/services services
RUN --mount=type=cache,target=/home/app/.cache/uv,uid=10001,gid=10001 \
    uv sync --frozen --no-dev --no-install-workspace --package ar-ingest

# 2. The source, then the product's own packages. This is all a code change repeats.
COPY --chown=10001:10001 libs libs
COPY --chown=10001:10001 services services
# The policy decision rules; the ar-domain package build copies them in (see python-service.Dockerfile).
COPY --chown=10001:10001 policies/rego/ar policies/rego/ar
RUN --mount=type=cache,target=/home/app/.cache/uv,uid=10001,gid=10001 \
    uv sync --frozen --no-dev --no-editable --package ar-ingest

ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 AR_APP_MODULE=ar_ingest.main AR_PORT=8014
EXPOSE 8014
ENTRYPOINT ["tini", "--", "python", "-m", "ar_common.serve"]
