"""Scoped permissions and revision 0046 survive a database round trip."""

from __future__ import annotations

import os
import subprocess
import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from ar_domain.chat.service import ChatService
from ar_domain.durable.bind import bind_store
from ar_domain.durable.flush import flush_store
from ar_domain.identity.seed import apply
from ar_domain.runs.request import permissions_of

pytestmark = pytest.mark.integration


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


async def test_scoped_permissions_reload_from_postgres(postgres_url: str) -> None:
    url = _async_url(postgres_url)
    _alembic(url, "upgrade", "head")
    engine = create_async_engine(url)
    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await apply(session)
    await engine.dispose()
    store = ChatService()
    binding = await bind_store(store, url, tenant_slug="dev")
    assert binding is not None
    from ar_domain.agents.service import AgentLifecycle

    admin = binding.users["admin@dev.local"]
    AgentLifecycle(store).ensure_builtins(binding.tenant_id, admin)
    agent = next(row for row in store.agents.values() if row.get("slug") == "assistant")
    posted = store.create_api_run(
        binding.tenant_id,
        admin,
        uuid.UUID(str(agent["id"])),
        "scoped",
        callback_url=None,
        on_behalf_of=None,
        allow_on_behalf=False,
        permissions=["chat:use"],
    )
    run_id = uuid.UUID(str(posted["run"]["id"]))  # type: ignore[index]
    await flush_store(store)
    await store.durable_engine.dispose()  # type: ignore[attr-defined]

    reloaded = ChatService()
    again = await bind_store(reloaded, url, tenant_slug="dev")
    assert again is not None
    loaded = reloaded.runs[run_id]
    assert "permissions" not in loaded or loaded.get("permissions") == ["chat:use"]
    assert permissions_of(loaded) == ["chat:use"]
    await reloaded.durable_engine.dispose()  # type: ignore[attr-defined]
