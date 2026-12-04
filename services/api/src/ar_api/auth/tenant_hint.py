"""Which workspace a request names. Spec: docs/02-architecture/tenancy-isolation.md §2.

One install serves several workspaces at one host. A page address carries the
workspace's slug (``/t/<slug>/...``) and every API request the web app makes carries it
in the ``X-AR-Tenant`` header; the API addresses themselves do not change.

The header never grants access. It says two things only:

- before sign-in (login, password reset, an invitation, a guest link): which workspace
  the person is signing in to;
- with a browser session: which of the browser's sessions the request means. Each
  workspace's session has its own cookie, so one browser can be signed in to several.

After sign-in the tenant is the principal's and nothing else. A request whose header
names another workspace than its credential's is refused. A request with no header is
the install's only workspace when there is exactly one, so a single-workspace install
and every integration that authenticates with a key work without it.
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import uuid

    from starlette.requests import Request
    from starlette.types import Scope

HEADER = "x-ar-tenant"
# The same shape the ``tenants.slug`` column allows (``ar_domain.identity.addresses``).
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}[a-z0-9]$")
# A slug names one workspace for as long as it exists, so the answer may be kept a
# short while. Each process keeps its own; nothing depends on two agreeing.
_KEEP_S = 60.0
_KNOWN: dict[str, tuple[float, uuid.UUID | None]] = {}


def clean_slug(value: object) -> str:
    """A workspace slug as sent, or empty when it is missing or not a slug."""
    text = str(value or "").strip().lower()
    return text if _SLUG.match(text) else ""


def slug_of_scope(scope: Scope) -> str:
    """The workspace an ASGI request names in its header. Empty when it names none."""
    for key, value in scope.get("headers", []):
        if key.lower() == HEADER.encode():
            return clean_slug(value.decode("latin-1"))
    return ""


def slug_of(request: Request) -> str:
    """The workspace a request names in its header. Empty when it names none."""
    return clean_slug(request.headers.get(HEADER))


def names_nothing_real(request: Request) -> bool:
    """Whether the header is there and is not a workspace name.

    Such a request did name something, so it is not "the install's only workspace": it
    is treated as naming a workspace that does not exist.
    """
    sent = request.headers.get(HEADER)
    return bool(sent and sent.strip()) and not clean_slug(sent)


def session_cookie(slug: str) -> str:
    """The session cookie of one workspace. With no slug, the install's single one."""
    return f"ar_session_{slug}" if slug else "ar_session"


def csrf_cookie(slug: str) -> str:
    """The cookie a page reads its CSRF token from, for one workspace."""
    return f"ar_csrf_{slug}" if slug else "ar_csrf"


async def tenant_named(app: object, slug: str) -> uuid.UUID | None:
    """The tenant a slug names, or None. An empty slug is the install's only tenant."""
    kept = _KNOWN.get(slug)
    now = time.monotonic()
    if kept is not None and kept[0] > now:
        return kept[1]
    found = await _look_up(app, slug)
    if found is not None:
        # Only what exists is kept: a workspace made a moment ago is found at once.
        _KNOWN[slug] = (now + _KEEP_S, found)
    return found


def forget() -> None:
    """Drop what is kept. Tests and the seed call this after changing tenants."""
    _KNOWN.clear()


async def _look_up(app: object, slug: str) -> uuid.UUID | None:
    from ar_domain.durable.bind import (  # noqa: PLC0415
        SchemaNotReadyError,
        TenantBinding,
        TenantNotReadyError,
        binding_from,
    )
    from ar_domain.readmodel.model import RepositoryReadModel  # noqa: PLC0415

    store = getattr(getattr(app, "state", None), "chat", None)
    if isinstance(store, RepositoryReadModel):
        try:
            binding = await store.lookup_tenant(slug)
        except SchemaNotReadyError, TenantNotReadyError:
            return None
    else:
        # The process store holds one tenant: the one it was bound to.
        binding = binding_from(store)
        if isinstance(binding, TenantBinding) and slug and binding.slug != slug:
            return None
    return binding.tenant_id if isinstance(binding, TenantBinding) else None
