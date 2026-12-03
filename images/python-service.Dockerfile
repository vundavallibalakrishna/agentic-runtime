# One image build for every Python deployable. Spec: docs/07-ops/ci-cd.md §3.
#
# Built so that a change to source code does not install the dependencies again: they
# are installed from the lock file before any source is copied, and what uv downloads is
# kept between builds. Only a change to uv.lock or a pyproject.toml repeats the install.
FROM ghcr.io/astral-sh/uv:0.13.3 AS uvbin

# What names the dependencies, and nothing else: each package's pyproject.toml. A change
# to source leaves this stage's output the same, so the install below is reused.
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
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin app \
    && mkdir /app && chown app:app /app

WORKDIR /app
# Everything under /app is made by the user the service runs as, so nothing is re-owned
# afterwards (re-owning the installed packages would store them a second time).
USER 10001
# The download cache is a mount on another filesystem, so packages are copied from it.
ENV UV_LINK_MODE=copy

# SERVICE names the package to install. A second package, for an image that runs two
# workers in one process, is named in ALSO.
ARG SERVICE=api
ARG ALSO=

# 1. Third-party dependencies, from the lock file and the manifests alone.
COPY --chown=10001:10001 pyproject.toml uv.lock ./
COPY --chown=10001:10001 --from=manifests /src/libs libs
COPY --chown=10001:10001 --from=manifests /src/services services
RUN --mount=type=cache,target=/home/app/.cache/uv,uid=10001,gid=10001 \
    packages="--package ar-$(printf '%s' "$SERVICE" | tr '_' '-')" \
    && if [ -n "$ALSO" ]; then packages="$packages --package ar-$(printf '%s' "$ALSO" | tr '_' '-')"; fi \
    && uv sync --frozen --no-dev --no-install-workspace $packages

# 2. The source, then the product's own packages. This is all a code change repeats.
COPY --chown=10001:10001 libs libs
COPY --chown=10001:10001 services services
# The task templates every install has (summarise, compare, obligations, outline). The
# product reads them from AR_PACKS_DIR, which is this folder unless a customer mounts
# their own. No other pack is part of the image.
COPY --chown=10001:10001 packs/examples/task-templates packs/examples/task-templates
# The policy decision rules. The ar-domain package build copies them in beside the code
# that serves the OPA bundle; without them that build fails, which is the intent.
COPY --chown=10001:10001 policies/rego/ar policies/rego/ar
RUN --mount=type=cache,target=/home/app/.cache/uv,uid=10001,gid=10001 \
    packages="--package ar-$(printf '%s' "$SERVICE" | tr '_' '-')" \
    && if [ -n "$ALSO" ]; then packages="$packages --package ar-$(printf '%s' "$ALSO" | tr '_' '-')"; fi \
    && uv sync --frozen --no-dev --no-editable $packages

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AR_PORT=8000

EXPOSE 8000
ENTRYPOINT ["tini", "--", "python", "-m", "ar_common.serve"]
