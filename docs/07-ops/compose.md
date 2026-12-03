# Compose install

Docker Compose is the install. One node, one `compose.yaml`, for development and for production. Profile `dev` starts the data plane for a process on the host. Profile `production` starts the product's core. A feature the customer uses is one more file (section 3a).

## 1. Layout

| Piece | Where |
|---|---|
| Services, networks, volumes | `compose.yaml` |
| Features a customer switches on | `compose.<feature>.yaml` (section 3a) |
| Air-gap override | `compose.airgap.yaml` |
| Postgres role init | `deploy/compose/postgres/init-roles.sh` |
| Temporal schema and server | `deploy/compose/temporal/` |
| Squid allowlist | `deploy/compose/squid/allowlist.txt` |
| Passwords and keys | `.env`, written by `scripts/dev_keys.py` |
| First install on a server | `deploy/single-node/install.sh` and `deploy/single-node/env.example` (section 3b) |
| HTTPS | `compose.tls.yaml`, `deploy/compose/caddy/Caddyfile` |

`scripts/dev_keys.py` fills `AR_DB_OWNER_PASSWORD`, `AR_DB_PLATFORM_PASSWORD`, `AR_DB_APP_PASSWORD`, `AR_DB_READONLY_PASSWORD`, `AR_DB_TEMPORAL_PASSWORD` and `POSTGRES_PASSWORD`. Staging and production refuse a placeholder or a role name. `AR_ENV=prod` with password sign-in needs `AR_AUTH_MODE=password` and `AR_PASSWORD_LOGIN=true`. OIDC needs `AR_OIDC_ISSUER` and `AR_OIDC_CLIENT_ID`. A model is whatever provider the tenant registers. `ar_testing.model_server` is a test double and is not a Compose service. Loopback and wildcard egress default off; a local checkout sets them in `.env`. Telemetry is off until `AR_OTEL_EXPORTER_OTLP_ENDPOINT` is set.

## 2. Startup order

1. `postgres` is healthy.
2. `reconcile-roles` finishes. It creates or updates `ar_owner`, `ar_app`, `ar_platform`, `ar_readonly` and `ar_temporal`, and the `temporal` and `temporal_visibility` databases. An old volume is updated here.
3. `migrate` finishes. It runs Alembic to head.
3a. `bootstrap` finishes (profile `production`). With `AR_BOOTSTRAP_ADMIN_EMAIL` set it makes the plans, the system roles, the tenant, its first admin and the two built-in agents, and connects the model the install names. It runs on every start and changes nothing once they exist. With no address set it does nothing.
4. `temporal-schema` finishes. `temporalio/admin-tools:1.32.1` applies the Postgres schema.
5. `temporal` is healthy. One `temporalio/server:1.32.1` process uses those databases. `AR_TEMPORAL_NUM_HISTORY_SHARDS` defaults to 4 and is fixed for the life of the databases.
6. The app services start. `/readyz` stays unready until `alembic_version` is the head.

Long-running services use `restart: unless-stopped`, named volumes, and json-file logs capped at 10m by 3 files. Published ports bind to `127.0.0.1` except the web UI and the API.

## 3. Commands

```bash
cp .env.example .env
uv run python scripts/dev_keys.py
docker compose --profile production up -d --build
```

Development data plane, with the apps on the host:

```bash
make up
make migrate
make seed
```

## 3a. The core and the features

`docker compose --profile production up -d` starts the core: what a tenant needs to sign in, build agents, chat with tools, read documents, and run routines and evals.

| Core service | What it does |
|---|---|
| `api`, `web` | The product's API and screens |
| `worker` | Agent runs, routines, evals and housekeeping: the runtime worker and the system worker in one process |
| `ingest-worker` | Reads uploaded documents |
| `mcp-gateway` | Every tool call passes through it |
| `postgres`, `valkey`, `temporal`, `seaweedfs` | Data, shared state, the workflow engine, file bytes |

A feature is a file that starts the feature's services and tells the core where they are. Name the files in `COMPOSE_FILE` in `.env`, separated by `:`, so every `docker compose` command uses them:

```bash
COMPOSE_FILE=compose.yaml:compose.computers.yaml:compose.channels.yaml
```

| File | Starts | Switch it on when |
|---|---|---|
| `compose.computers.yaml` | `sandbox-manager`, `squid` | Agents run code, a shell or a browser in their own container. Build the image first: `docker build -f images/sandbox/Dockerfile -t ar-sandbox:dev .` |
| `compose.channels.yaml` | `channels` | People reach agents from Slack, Teams or email |
| `compose.opa.yaml` | `opa` | A tenant writes its own Rego rules. Without it the product's own evaluator decides every tool call, with the same rules |
| `compose.vault.yaml` | `openbao` | Secrets are kept in a vault (`AR_SECRETS_BACKEND=vault`). The default keeps them encrypted in the database |
| `compose.model-gateway.yaml` | `model-gateway` | A model provider has no address of its own. A provider registered with its address is called there directly |
| `compose.split-workers.yaml` | `runtime-worker`, `system-worker` in place of `worker` | The install scales agent runs apart from routines and evals |
| `compose.proxy.yaml` | nothing new | A reverse proxy on the same machine already serves HTTPS for other products. Used in place of `compose.tls.yaml`: no host port is published and the web app joins the proxy's network (`AR_PROXY_NETWORK`) as `curaworks-web` |
| `compose.airgap.yaml` | nothing new | The install has no route to the internet (section 6). Use it with `compose.computers.yaml` |

Without `compose.computers.yaml` the install has no computers: a tool that needs one answers "Computers are not switched on for this install" and nothing runs in its place.

### Memory

Measured by `scripts/compose_install.sh` in CI on 21 November 2026 (commit `9a469aac`, a 16 GB runner), idle after one chat turn and after the worker had settled. Parsing a large document adds to `ingest-worker` (939 MiB was seen while a 114-page PDF was read), and each running computer is a container of its own.

| Core service | Memory |
|---|---|
| `api` | 385 MiB |
| `worker` | 275 MiB |
| `postgres` | 249 MiB |
| `ingest-worker` | 182 MiB |
| `mcp-gateway` | 172 MiB |
| `seaweedfs` | 111 MiB |
| `temporal` | 99 MiB |
| `web` | 52 MiB |
| `valkey` | 18 MiB |
| **Core total** | **about 1.5 GiB** |

Run apart (`compose.split-workers.yaml`), `runtime-worker` measured 275 MiB and `system-worker` 350 MiB.

| Feature service | Memory |
|---|---|
| `channels` | 123 MiB |
| `model-gateway` | 120 MiB |
| `openbao` | 19 MiB |
| `opa` | 14 MiB |
| `clamav` (profile `scan`, measured on a laptop) | about 1 GiB |
| `sandbox-manager`, `squid` | not measured |

Size a machine for the core at 4 GB of memory, and 8 GB when documents are parsed often or the virus scanner is on.

Every file together is the full install. `scripts/compose_install.sh` starts the core, proves a chat turn on it, prints each container's memory, then starts every feature except computers and proves a tool call decided by OPA. The plan and the reasons are in [small-install](../09-plan/small-install.md).

## 3b. First install on a server

One machine with Docker (Compose 2.24 or newer), a name that points at it, and ports 80 and 443 open. Nothing else is installed on the machine.

```bash
git clone <this repository> cura-works && cd cura-works
sh deploy/single-node/install.sh        # or: make install
```

The script makes `.env` from `deploy/single-node/env.example` and asks for what is missing: the name people open, and the first admin's email address and name. To have a model connected at first sign-in, fill block 3 of `.env` (endpoint, key, model ids) before running it; otherwise the admin adds the model on the Models screen. The script then:

1. makes every password and key inside a container and writes them to `.env`;
2. builds the images and starts the core behind HTTPS (`compose.tls.yaml`);
3. creates the workspace, its first admin and the two built-in agents (the `bootstrap` step of section 2);
4. waits until every service is healthy and prints the address and the admin's email.

The admin's first password is the `AR_BOOTSTRAP_ADMIN_PASSWORD` line of `.env`. It is used once, to create the admin. A later run never changes the password of a person who exists; `scripts/seed_tenant.py --reset-password` does that on purpose.

| Setting in `.env` | What it decides |
|---|---|
| `AR_DOMAIN`, `AR_ACME_EMAIL` | The name the certificate is issued for, and who gets its expiry notices. `AR_TLS=internal` makes the server sign its own certificate for a name with no public DNS |
| `AR_BOOTSTRAP_TENANT_SLUG`, `AR_BOOTSTRAP_TENANT_NAME` | The one workspace of the install |
| `AR_BOOTSTRAP_ADMIN_EMAIL`, `_NAME`, `_PASSWORD` | Its first admin |
| `AR_BOOTSTRAP_MODEL_BASE_URL`, `_API_KEY`, `_CHAT`, `_EMBED`, `_MAX_TOKENS` | The model endpoint, connected for the workspace when it has none, and the most tokens one reply may be |
| `COMPOSE_FILE`, `COMPOSE_PROFILES` | Which features run (section 3a) |

**Behind a proxy that is already there.** When the machine already has a reverse proxy doing HTTPS, set `COMPOSE_FILE=compose.yaml:compose.proxy.yaml` and `AR_PROXY_NETWORK` to the proxy's Docker network, and set `AR_PUBLIC_URL` to the https address. Then send the product's host name to `http://curaworks-web:3000` in the proxy, with response buffering off and a read timeout of several minutes, so a streamed answer arrives as it is written. An nginx server block:

```nginx
server {
    listen 80;
    server_name works.example.com;
    client_max_body_size 100M;
    resolver 127.0.0.11 valid=10s ipv6=off;
    location / {
        set $curaworks_web http://curaworks-web:3000;
        proxy_pass $curaworks_web;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 600s;
        proxy_buffering off;
        proxy_request_buffering off;
    }
}
```

Keep `.env` private and back it up. Without `AR_DB_ENCRYPTION_KEYS` the stored model key and every other stored secret cannot be read.

Only the HTTPS server is published. The web app, the API, the database and the file store are reached through it or not at all; downloads are streamed by the API (`AR_FILES_PROXY_DOWNLOADS=true`). Run the script again after `git pull` to update: it rebuilds, applies role and schema changes, and restarts.

## 4. Upgrade

```bash
bash scripts/compose_upgrade.sh
```

That pulls images, removes the one-shot role, migrate, bootstrap and Temporal schema containers, and starts the stack again. On a server installed with `deploy/single-node/install.sh`, run that script again instead. `reconcile-roles` runs before migrate, including on a volume created by an older init script.

Do not change `AR_TEMPORAL_NUM_HISTORY_SHARDS` after the first successful Temporal start.

**How long a rebuild takes.** The first build installs every dependency and is slow: about 40 minutes on a 2-core server, most of it the `ingest-worker` image, whose document-reading packages are several gigabytes. After that, each image installs its dependencies from the lock file before any source is copied, and keeps what it downloaded (`images/python-service.Dockerfile`, `images/ingest/Dockerfile`, `images/web.Dockerfile`). A change to source code repeats only the copy of the source and, for the web app, its compile. A change to `uv.lock`, a `pyproject.toml`, `pnpm-lock.yaml` or a `package.json` repeats that image's install, fetching only what changed. `docker builder prune` throws this away, and the next build is a first build again.

## 5. Backup and restore

```bash
bash scripts/backup_postgres.sh ./backups/nightly
docker compose --profile production stop
bash scripts/restore_postgres.sh ./backups/nightly
docker compose --profile production up -d
```

The backup is three `pg_dump -Fc` files: `agentic_runtime`, `temporal` and `temporal_visibility`. A cron line can call `scripts/backup_postgres.sh` with an absolute directory. There is no database operator.

## 6. Networks and egress

Network `agentic-runtime_app` carries the product. Model calls leave from `api` and `runtime-worker` on that network.

Network `agentic-runtime_sandbox` is internal and is used by the computers feature (`compose.computers.yaml`). Sandbox containers join it and no other network. `sandbox-manager`, which waits for a computer to start, and `mcp-gateway`, which runs tools on it, join it as well as the app network; no other service does. Their HTTP and HTTPS go through Squid (`AR_SANDBOX_EGRESS_PROXY`, default `http://squid:3128`) with the sandbox token. The docker driver drops all capabilities, sets a read-only root with tmpfs for `/tmp`, `/workspace` and `/home/sandbox`, and sets cpu, memory and pid limits. `sandbox-manager` is the only service that mounts the docker socket, and the only creator of those containers.

`AR_SANDBOX_ALLOW_UNISOLATED` is not required for that default. It allows a host process instead of a container.

Air gap:

```bash
docker compose -f compose.yaml -f compose.computers.yaml -f compose.airgap.yaml --profile production up -d
```

`app` becomes internal. Squid is the only service on an external network. Put allowed model hosts in `deploy/compose/squid/allowlist.txt`, one domain per line. `api`, `model-gateway` and `runtime-worker` then use the proxy.

## 7. Architecture invariants

- `sandbox-manager` is the only creator of sandbox containers, and it uses the docker driver.
- An install without `sandbox-manager` has no computers. It never runs a computer's work in another process.
- One install decides policy one way: every process uses the OPA server when its address is set, and the built-in evaluator when it is not.
- `mcp-gateway` is the only tool path.
- Temporal runs one activity per step.
- Postgres is the source of truth.
