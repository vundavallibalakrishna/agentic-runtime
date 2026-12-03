#!/bin/sh
# Install or update Cura Works on one machine with Docker. Run it again after pulling a
# newer version: it changes nothing that is already in place.
#
#   sh deploy/single-node/install.sh
#
# The first run makes .env from deploy/single-node/env.example and asks for what is
# missing. It then makes the secrets, builds the images, starts everything, creates the
# workspace and its first admin, and waits until the product answers.
# See docs/07-ops/compose.md.
set -eu

root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root"
env_file="$root/.env"
keys_image="cura-works-keys:local"

say() { printf '%s\n' "$*"; }
stop() { say "$*" >&2; exit 1; }

# The value of one plain setting in .env, without quotes.
value() {
  sed -n "s/^$1=//p" "$env_file" | head -n 1 | sed -e "s/^'\(.*\)'$/\1/" -e 's/^"\(.*\)"$/\1/'
}

# Write one plain setting, replacing the line or adding it.
put() {
  if grep -q "^$1=" "$env_file"; then
    tmp="$env_file.tmp.$$"
    awk -v key="$1" -v val="$2" 'BEGIN { FS = OFS = "=" }
      index($0, key "=") == 1 { print key "=" val; next } { print }' "$env_file" > "$tmp"
    cat "$tmp" > "$env_file"
    rm -f "$tmp"
  else
    printf '%s=%s\n' "$1" "$2" >> "$env_file"
  fi
}

# Ask for a setting that is empty. Without a terminal, say what to fill in and stop.
need() {
  [ -n "$(value "$1")" ] && return 0
  if [ -t 0 ]; then
    printf '%s: ' "$2"
    read -r answer
    [ -n "$answer" ] || stop "$1 is required."
    put "$1" "$answer"
  else
    stop "Set $1 in $env_file ($2), then run this again."
  fi
}

command -v docker >/dev/null 2>&1 || stop "Docker is not installed. See https://docs.docker.com/engine/install/"
docker info >/dev/null 2>&1 || stop "Docker is not running, or this user may not use it."
compose_version="$(docker compose version --short 2>/dev/null || true)"
[ -n "$compose_version" ] || stop "The Docker Compose plugin is not installed."
major="${compose_version%%.*}"
rest="${compose_version#*.}"
minor="${rest%%.*}"
if [ "$major" -lt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -lt 24 ]; }; then
  stop "Docker Compose $compose_version is too old; 2.24 or newer is needed."
fi
free_gb="$(df -Pk "$root" | awk 'NR == 2 { printf "%d", $4 / 1048576 }')"
if [ "$free_gb" -lt 20 ]; then
  say "Only ${free_gb} GB of disk is free here. The first build needs about 20 GB."
fi

if [ ! -f "$env_file" ]; then
  cp deploy/single-node/env.example "$env_file"
  chmod 600 "$env_file"
  say "Made $env_file from deploy/single-node/env.example."
fi

need AR_DOMAIN "The name people will open, for example works.example.com"
need AR_BOOTSTRAP_ADMIN_EMAIL "Email address of the first admin"
need AR_BOOTSTRAP_ADMIN_NAME "Full name of the first admin"
domain="$(value AR_DOMAIN)"
if [ -z "$(value AR_ACME_EMAIL)" ] && [ -z "$(value AR_TLS)" ]; then
  put AR_ACME_EMAIL "$(value AR_BOOTSTRAP_ADMIN_EMAIL)"
fi
[ -n "$(value AR_PUBLIC_URL)" ] || put AR_PUBLIC_URL "https://$domain"
if [ -z "$(value AR_BOOTSTRAP_MODEL_BASE_URL)" ]; then
  say "No model is named in $env_file: the admin adds one on the Models screen after signing in."
fi

say "Building the images. The first time takes a while."
docker build -q -f images/python-service.Dockerfile --build-arg SERVICE=api -t "$keys_image" . >/dev/null

# The secrets are made inside the image, so the machine needs nothing but Docker.
docker run --rm --user "$(id -u):$(id -g)" --entrypoint python \
  -e AR_KEYS_ENV_FILE=/install/.env \
  -v "$root/scripts/dev_keys.py:/install/scripts/dev_keys.py:ro" \
  -v "$env_file:/install/.env" \
  "$keys_image" /install/scripts/dev_keys.py >/dev/null
chmod 600 "$env_file"

# The one-shot steps run again on every start: roles, schema, workspace.
docker compose rm -f -s reconcile-roles migrate bootstrap temporal-schema temporal-namespace >/dev/null 2>&1 || true
docker compose up -d --build --wait --wait-timeout 900 || {
  docker compose ps -a
  stop "The install did not come up. 'docker compose logs <service>' shows why."
}

say ""
say "Cura Works is running at $(value AR_PUBLIC_URL)"
say "Workspace: $(value AR_BOOTSTRAP_TENANT_NAME)"
say "Sign in as: $(value AR_BOOTSTRAP_ADMIN_EMAIL)"
say "First password: the AR_BOOTSTRAP_ADMIN_PASSWORD line in $env_file. Change it after signing in."
