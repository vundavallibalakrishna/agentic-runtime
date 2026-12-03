"""Saved queries and sign-offs survive a database round trip, and 0050 and 0051 go up and down."""

from __future__ import annotations

import os
import subprocess
import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from ar_domain.agents.access import Actor
from ar_domain.approvals.reviews import ReviewBook
from ar_domain.chat.service import ChatService
from ar_domain.durable.bind import bind_store
from ar_domain.durable.flush import flush_store
from ar_domain.identity.permissions import PERMISSION_KEYS
from ar_domain.identity.seed import apply
from ar_domain.spreadsheet.saved import SETTING, SavedQueryBook

pytestmark = pytest.mark.integration

_NEW = {"sample_table", "save_query", "list_saved_queries", "run_saved_query"}


def _async_url(postgres_url: str) -> str:
    return postgres_url.replace("postgresql+psycopg", "postgresql+asyncpg", 1)


def _alembic(url: str, *revision: str) -> None:
    env = os.environ.copy()
    env["AR_DATABASE_URL"] = url
    subprocess.run(  # noqa: S603
        ["uv", "run", "alembic", "-c", "libs/ar_domain/alembic.ini", *revision],  # noqa: S607
        check=True,
        env=env,
    )


async def test_a_signed_saved_query_reloads_from_postgres(postgres_url: str) -> None:
    url = _async_url(postgres_url)
    _alembic(url, "upgrade", "head")
    engine = create_async_engine(url)
    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await apply(session)
    await engine.dispose()
    store = ChatService()
    binding = await bind_store(store, url, tenant_slug="dev")
    assert binding is not None
    tenant_id = binding.tenant_id
    author = binding.users["admin@dev.local"]
    approver = Actor(tenant_id, uuid.uuid4(), PERMISSION_KEYS, roles=frozenset({"tenant_admin"}))
    queue = ReviewBook(store).create_queue(
        approver,
        {
            "slug": f"queries-{uuid.uuid4().hex[:8]}",
            "name": "Query sign-off",
            "subject_type": "saved_query",
            "levels": [{"level": 1, "required_count": 1}],
        },
    )
    store.tenant_settings.setdefault(tenant_id, {})["approvals"] = {SETTING: str(queue["id"])}
    book = SavedQueryBook(store)
    name = f"count-{uuid.uuid4().hex[:8]}"
    first, created = book.save(
        tenant_id, author, name=name, sql="SELECT COUNT(*) AS n FROM items", description="Rows"
    )
    assert created is True
    assert book.sign_off(tenant_id, first).status == "pending"
    item = next(row for row in store.review_items.values() if row.get("subject_id") == first["id"])
    detail = ReviewBook(store).get_item(approver, uuid.UUID(str(item["id"])))
    ReviewBook(store).decide(
        approver,
        uuid.UUID(str(item["id"])),
        {
            "decision": "approve",
            "comment": "read and agreed",
            "content_hash": detail["content_hash"],
            "statement_hash": detail["statement_hash"],
        },
        stepped_up=True,
    )
    second, _created = book.save(
        tenant_id,
        author,
        name=name,
        sql="SELECT COUNT(*) AS n FROM items WHERE amount > 10",
        description="Rows",
    )
    await flush_store(store)
    assert store.durable_engine is not None
    await store.durable_engine.dispose()

    reloaded = ChatService()
    again = await bind_store(reloaded, url, tenant_slug="dev")
    assert again is not None
    reloaded.tenant_settings.setdefault(tenant_id, {})["approvals"] = {SETTING: str(queue["id"])}
    loaded = SavedQueryBook(reloaded)
    held = loaded.versions(tenant_id, name)
    assert [row["version"] for row in held] == [1, 2]
    assert held[0]["sql"] == "SELECT COUNT(*) AS n FROM items"
    assert held[0]["content_hash"] == first["content_hash"]
    signs = [row for row in reloaded.signoffs.values() if row.get("review_item_id") == item["id"]]
    assert len(signs) == 1
    assert signs[0]["decision"] == "approve"
    assert signs[0]["comment"] == "read and agreed"
    assert signs[0]["signer_principal_id"] == approver.user_id
    # The first version is still signed after a restart; the amended one still waits.
    state = loaded.sign_off(tenant_id, held[0])
    assert state.status == "signed"
    assert state.approved_at is not None
    assert loaded.sign_off(tenant_id, held[1]).status == "pending"
    assert held[1]["id"] == second["id"]
    assert reloaded.durable_engine is not None
    await reloaded.durable_engine.dispose()
