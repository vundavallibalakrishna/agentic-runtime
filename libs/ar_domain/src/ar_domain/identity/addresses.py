"""Page addresses the product sends to people. Spec: docs/02-architecture/tenancy-isolation.md §2.

One install serves several workspaces at one host, and a page address says which one:
``{AR_PUBLIC_URL}/t/<slug>/<page>``. A link in a mail is followed before anyone is signed
in, so it has to carry the workspace itself.
"""

from __future__ import annotations

import re

# The same shape the ``tenants.slug`` column allows.
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}[a-z0-9]$")
PREFIX = "/t"


def is_slug(value: object) -> bool:
    """Whether ``value`` is shaped like a workspace slug."""
    return isinstance(value, str) and bool(SLUG.match(value))


def page_url(public_url: str, slug: str, path: str) -> str:
    """The address of a page of one workspace.

    ``path`` starts with ``/`` and may carry a query. With no usable slug the address
    carries no workspace: the web app sends it on when the install has one workspace
    and asks for the workspace's name otherwise.
    """
    base = public_url.strip().rstrip("/")
    page = path if path.startswith("/") else f"/{path}"
    if not is_slug(slug):
        return f"{base}{page}"
    return f"{base}{PREFIX}/{slug}{page}"
