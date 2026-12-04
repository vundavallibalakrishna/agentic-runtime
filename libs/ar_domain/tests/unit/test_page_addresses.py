"""A link the product mails names the workspace it is for."""

from __future__ import annotations

import pytest

from ar_domain.identity.addresses import is_slug, page_url
from ar_domain.identity.recovery import reset_link


def test_a_page_address_carries_the_workspace() -> None:
    assert (
        page_url("https://di.example/", "acme", "/invite?token=abc")
        == "https://di.example/t/acme/invite?token=abc"
    )
    assert (
        page_url("https://di.example", "acme", "approvals") == "https://di.example/t/acme/approvals"
    )


@pytest.mark.parametrize("slug", ["", "A", "ab", "-acme", "acme-", "ac me", "a/b", "x" * 51])
def test_an_address_with_no_usable_workspace_names_none(slug: str) -> None:
    # The web app sends such an address on when the install has one workspace.
    assert page_url("https://di.example", slug, "/login") == "https://di.example/login"
    assert not is_slug(slug)


def test_the_reset_link_is_in_the_persons_workspace() -> None:
    assert (
        reset_link("https://di.example", "tok", "acme")
        == "https://di.example/t/acme/reset-password?token=tok"
    )
    assert reset_link("https://di.example", "tok") == "https://di.example/reset-password?token=tok"
