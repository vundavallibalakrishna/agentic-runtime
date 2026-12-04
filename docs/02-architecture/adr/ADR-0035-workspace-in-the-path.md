# ADR-0035: The workspace is named in the page address and in a request header

- Status: Accepted
- Date: 2026-12-04

## Context

One install served one tenant. Sign-in, password reset, invitations and guest links took
"the tenant this install serves" from `AR_BOOTSTRAP_TENANT_SLUG`, and a second tenant row
made sign-in fail for everyone. API keys and sessions already carried their tenant, and
each request already opened only that tenant's data. What was missing was a way to say,
before anyone is signed in, which workspace a request is about.

The owner wants several workspaces on one install at one host, with no change to the API
request addresses, and one browser signed in to several workspaces at once.

## Decision

- **Page address.** `https://host/t/<slug>/<page>`. The slug is the tenant's `slug`. A
  subdomain per workspace was not chosen: it needs wildcard DNS and a wildcard
  certificate, and the proxy in front of an install to pass the host through.
- **Request header.** The web app sends `X-AR-Tenant: <slug>` on every API call. API
  addresses are unchanged.
- **The header never grants access.** It says which workspace to sign in to, and which of
  the browser's sessions a request means. After sign-in the tenant is the principal's and
  nothing else, as before. A credential used under another workspace's name is refused: a
  session is treated as signed out, a key is told it belongs elsewhere.
- **No header.** The install's only workspace when it has exactly one. A single-workspace
  install, and every integration that authenticates with a key, work without it.
- **One session cookie per workspace** (`ar_session_<slug>`, `ar_csrf_<slug>`), not one
  cookie holding several sessions. Each sign-in then gets a fresh session id, which a
  shared cookie can only give by re-issuing and moving the other workspaces' sessions at
  every sign-in; and signing out of, or expiring in, one workspace cannot touch another.
- **Links the product mails** (password reset, invitation) carry the workspace, because
  they are opened before anyone is signed in.
- **Tokens that already name their tenant** (a review link, a widget, a routine's webhook)
  need no slug and keep their addresses.
- **Deployment mode** no longer limits the number of tenants. It decides platform-admin
  features only.

## Consequences

Everyone signs in once after the update, because the cookie name changes for a browser
whose page address now names its workspace. A workspace is made with the seed command
(`scripts/seed_tenant.py`); platform-admin screens to create one are later work, as are a
workspace's own domain (`tenant_domains`) and its own identity provider. Links in
approval cards and notifications do not carry the workspace yet: on an install with
several workspaces they open the page that asks for the workspace's name.
