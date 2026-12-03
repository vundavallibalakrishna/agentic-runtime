# Each workspace package's package.json and nothing else. A change to source leaves this
# stage's output the same, so the dependency install in the build stage is reused.
FROM node:24.22.0-bookworm-slim AS manifests
WORKDIR /src
COPY apps apps
COPY packages packages
RUN find apps packages -type f ! -name package.json -delete \
    && find apps packages -type d -empty -delete

FROM node:24.22.0-bookworm-slim AS build
WORKDIR /app
RUN corepack enable \
    && for attempt in 1 2 3 4; do \
         corepack prepare pnpm@12.14.0 --activate && break; \
         if [ "$attempt" = 4 ]; then exit 1; fi; \
         sleep $((attempt * 15)); \
       done
# 1. Dependencies, from the lock file and each package's package.json alone, so a change
#    to source code does not install them again. The store is kept between builds.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY --from=manifests /src/apps apps
COPY --from=manifests /src/packages packages
RUN --mount=type=cache,id=pnpm-store,target=/pnpm/store set -eu; \
    ok=0; \
    for attempt in 1 2 3 4; do \
      if pnpm install --frozen-lockfile --store-dir /pnpm/store; then ok=1; break; fi; \
      echo "pnpm install failed (attempt ${attempt})"; \
      sleep $((attempt * 15)); \
    done; \
    test "$ok" = 1

# 2. The source, then the build. Next keeps its compile cache between builds.
COPY apps/web apps/web
COPY packages packages
RUN --mount=type=cache,id=next-cache,target=/app/apps/web/.next/cache \
    pnpm --filter @ar/web build

FROM node:24.22.0-bookworm-slim
WORKDIR /app
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin app
COPY --from=build /app/apps/web/.next/standalone ./
COPY --from=build /app/apps/web/.next/static ./apps/web/.next/static
USER 10001
ENV HOSTNAME=0.0.0.0 PORT=3000 NODE_ENV=production
EXPOSE 3000
CMD ["node", "apps/web/server.js"]
