"""A save never rewrites an approved tool version, against real Postgres.

A built-in tool's loaded row carries the text this release ships (``refresh_builtins``),
which is not written back. When something else marked the row changed, the save wrote
the whole row, the database refused it (``approved tool version is immutable``) and
every later save of the process failed: each request answered 500. Proof: integration.
"""

import os
import subprocess
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from ar_domain.chat.service import ChatService
from ar_domain.durable.bind import bind_store
from ar_domain.durable.flush import flush_store
from ar_domain.identity.seed import apply
from ar_testing.objects import MemoryObjectStore

pytestmark = pytest.mark.integration


def _async_url(postgres_url: str) -> str:
    url = postgres_url.replace("postgresql+psycopg", "postgresql+asyncpg", 1)
    return url.replace("postgresql+psycopg2", "postgresql+asyncpg", 1)


@pytest.fixture(scope="module")
def database_url(postgres_url: str) -> str:
    url = _async_url(postgres_url)
    env = os.environ.copy()
    env["AR_DATABASE_URL"] = url
    subprocess.run(
        ["uv", "run", "alembic", "-c", "libs/ar_domain/alembic.ini", "upgrade", "head"],  # noqa: S607
        check=True,
        env=env,
    )
    return url


async def test_a_changed_built_in_tool_row_is_saved_without_rewriting_it(
    database_url: str,
) -> None:
    engine = create_async_engine(database_url)
    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await apply(session)
    store = ChatService()
    store.objects = MemoryObjectStore()
    assert await bind_store(store, database_url, tenant_slug="dev") is not None
    await flush_store(store)
    async with engine.connect() as connection:
        found = await connection.execute(
            text(
                "SELECT v.id, v.description FROM tool_versions v "
                "JOIN tool_server_versions s ON s.id = v.tool_server_version_id "
                "WHERE s.review_status = 'approved' LIMIT 1"
            )
        )
        version_id, stored = found.one()
    row: Any = store.tool_versions[version_id]
    # Outside a reload this marks the row changed, as any later write to it does.
    row["description"] = "Text this release ships, which is never written back."
    await flush_store(store)
    # The process can still save: a later change of another kind goes through.
    await flush_store(store)
    async with engine.connect() as connection:
        found = await connection.execute(
            text("SELECT description FROM tool_versions WHERE id = :id"), {"id": version_id}
        )
        assert found.scalar_one() == stored
    await engine.dispose()
