"""A request names its workspace in a header; the header never grants access.

One install serves several workspaces at one host. The page address carries the slug and
the web app sends it as ``X-AR-Tenant``. It chooses the workspace to sign in to and which
of the browser's sessions a request means. The tenant itself is always the credential's.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ar_api.auth.lockout import lockout_subject
from ar_api.auth.tenant_hint import clean_slug, csrf_cookie, forget, session_cookie
from ar_api.main import _in_named_workspace
from ar_common.errors import ForbiddenError
from ar_testing.demo import demo_application

ADMIN = {"email": "admin@dev.local", "password": "dev-password"}


@pytest.fixture(autouse=True)
def _nothing_kept() -> None:
    forget()


def _client() -> tuple[TestClient, str]:
    """A browser at an install with one workspace, and that workspace's slug."""
    client = TestClient(demo_application(), follow_redirects=False)
    slug = client.get("/api/v1/meta").json()["workspace"]["soleSlug"]
    assert slug
    return client, slug


def _named(slug: str) -> dict[str, str]:
    return {"x-ar-tenant": slug}


@pytest.mark.parametrize(
    ("sent", "read"),
    [
        ("acme", "acme"),
        (" Acme ", "acme"),
        ("a-b-9", "a-b-9"),
        ("-acme", ""),
        ("a/b", ""),
        ("", ""),
    ],
)
def test_a_slug_is_lower_case_letters_digits_and_hyphens(sent: str, read: str) -> None:
    assert clean_slug(sent) == read


def test_each_workspace_has_its_own_cookies_and_none_named_has_the_plain_ones() -> None:
    assert (session_cookie("acme"), csrf_cookie("acme")) == ("ar_session_acme", "ar_csrf_acme")
    assert (session_cookie(""), csrf_cookie("")) == ("ar_session", "ar_csrf")


def test_a_sign_in_that_names_its_workspace_gets_that_workspaces_session() -> None:
    client, slug = _client()

    answer = client.post("/api/v1/auth/login", json=ADMIN, headers=_named(slug))

    assert answer.status_code == 200
    assert session_cookie(slug) in answer.cookies
    assert csrf_cookie(slug) in answer.cookies
    assert "ar_session" not in answer.cookies
    # The session is read when the request names the workspace, and only then: a request
    # that names none means the plain cookie, which this browser does not have.
    assert client.get("/api/v1/auth/session", headers=_named(slug)).status_code == 200
    assert client.get("/api/v1/auth/session").status_code == 401


def test_a_sign_in_that_names_no_workspace_is_the_installs_only_one() -> None:
    client, _slug = _client()

    answer = client.post("/api/v1/auth/login", json=ADMIN)

    assert answer.status_code == 200
    assert "ar_session" in answer.cookies
    assert client.get("/api/v1/auth/session").status_code == 200


@pytest.mark.parametrize("named", ["somewhere-else", "-bad", "a b"])
def test_a_sign_in_to_a_workspace_that_is_not_here_is_a_wrong_password(named: str) -> None:
    client, _slug = _client()

    answer = client.post("/api/v1/auth/login", json=ADMIN, headers=_named(named))
    wrong = client.post("/api/v1/auth/login", json={**ADMIN, "password": "no"})

    # The same answer as a wrong password, so a workspace name cannot be probed.
    assert answer.status_code == 401
    assert answer.json()["code"] == wrong.json()["code"]
    assert answer.json()["detail"] == wrong.json()["detail"]
    assert not answer.cookies


def test_a_session_carried_under_another_workspaces_name_is_signed_out() -> None:
    client, slug = _client()
    signed = client.post("/api/v1/auth/login", json=ADMIN, headers=_named(slug))
    stolen_name = "somewhere-else"
    client.cookies.set(session_cookie(stolen_name), signed.cookies[session_cookie(slug)])

    # The session is this workspace's. Presented as another's, it opens nothing.
    assert client.get("/api/v1/auth/session", headers=_named(stolen_name)).status_code == 401


def test_signing_out_ends_the_named_workspaces_session_only() -> None:
    client, slug = _client()
    client.post("/api/v1/auth/login", json=ADMIN, headers=_named(slug))
    client.post("/api/v1/auth/login", json=ADMIN)  # the plain session, beside it
    csrf = client.cookies[csrf_cookie(slug)]

    out = client.post("/api/v1/auth/logout", headers={**_named(slug), "x-csrf-token": csrf})

    assert out.status_code == 200
    assert client.get("/api/v1/auth/session", headers=_named(slug)).status_code == 401
    assert client.get("/api/v1/auth/session").status_code == 200


def test_before_sign_in_a_page_learns_only_about_the_workspace_it_names() -> None:
    client, slug = _client()

    named = client.get("/api/v1/meta", headers=_named(slug)).json()["workspace"]
    unknown = client.get("/api/v1/meta", headers=_named("somewhere-else")).json()["workspace"]

    assert named["known"] is True
    assert named["slug"] == slug
    assert named["name"]
    # Naming a workspace says nothing about any other.
    assert named["soleSlug"] == ""
    assert unknown == {"slug": "somewhere-else", "known": False, "name": "", "soleSlug": ""}


def test_failures_in_one_workspace_do_not_lock_the_same_address_in_another() -> None:
    assert lockout_subject("ada@acme.example", "acme") != lockout_subject(
        "ada@acme.example", "globex"
    )
    assert lockout_subject("Ada@Acme.example ", "acme") == lockout_subject(
        "ada@acme.example", "acme"
    )


def _scope(app: object, slug: str | None) -> dict[str, object]:
    headers = [] if slug is None else [(b"x-ar-tenant", slug.encode())]
    return {"type": "http", "app": app, "headers": headers}


async def test_a_key_is_held_to_the_workspace_its_request_names() -> None:
    app = demo_application()
    client = TestClient(app, follow_redirects=False)
    slug = client.get("/api/v1/meta").json()["workspace"]["soleSlug"]
    signed = client.post("/api/v1/auth/login", json=ADMIN)
    tenant_id = uuid.UUID(client.get("/api/v1/auth/session").json()["tenant"]["id"])
    assert signed.status_code == 200
    key = SimpleNamespace(tenant_id=tenant_id)
    forget()

    # Named rightly or not at all, the key is taken as it is: integrations send no header.
    assert await _in_named_workspace(_scope(app, slug), "api_key", key) is key
    assert await _in_named_workspace(_scope(app, None), "api_key", key) is key
    # Named for another workspace, it is refused in words.
    with pytest.raises(ForbiddenError):
        await _in_named_workspace(_scope(app, "somewhere-else"), "api_key", key)
    # A session in the same position is simply signed out.
    assert await _in_named_workspace(_scope(app, "somewhere-else"), "session", key) is None
