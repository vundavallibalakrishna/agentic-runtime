"""Browser session cookies.

Outside dev and CI the cookies are ``Secure``. The session cookie is always
``HttpOnly`` and ``SameSite=Lax``. The CSRF cookie is readable by the page and
``SameSite=Strict``. Each workspace has its own pair (``ar_session_<slug>``,
``ar_csrf_<slug>``), so one browser can be signed in to several workspaces of one
install; a request that names no workspace uses the plain names.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ar_api.auth.mode import cookies_are_secure
from ar_api.auth.tenant_hint import csrf_cookie, session_cookie

if TYPE_CHECKING:
    from fastapi.responses import Response

    from ar_api.main import Settings


def write_session_cookies(
    response: Response, settings: Settings, session_id: str, csrf: str, *, slug: str = ""
) -> None:
    """Set the two sign-in cookies of the workspace ``slug`` names."""
    secure = cookies_are_secure(settings)
    response.set_cookie(
        session_cookie(slug),
        session_id,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        csrf_cookie(slug),
        csrf,
        httponly=False,
        secure=secure,
        samesite="strict",
        path="/",
    )


def clear_session_cookies(response: Response, settings: Settings, *, slug: str = "") -> None:
    """Drop one workspace's sign-in cookies. The flags match the ones used to set them."""
    secure = cookies_are_secure(settings)
    response.delete_cookie(
        session_cookie(slug), path="/", secure=secure, httponly=True, samesite="lax"
    )
    response.delete_cookie(
        csrf_cookie(slug), path="/", secure=secure, httponly=False, samesite="strict"
    )
