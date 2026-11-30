"""A knowledge document's dates are saved and read back, against real Postgres.

The save wrote neither ``metadata`` nor ``source_modified_at`` for a knowledge document,
so dates read from a page were lost when the process restarted. Proof: integration.
"""

import os
import subprocess
import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from ar_domain.agents.access import Actor
from ar_domain.chat.service import ChatService
from ar_domain.durable.bind import bind_store
from ar_domain.durable.flush import flush_store
from ar_domain.identity.permissions import PERMISSION_KEYS
from ar_domain.identity.seed import apply
from ar_domain.knowledge.book import KnowledgeBook
from ar_domain.knowledge.dates import note_dates
from ar_domain.knowledge.syncing import _stub
from ar_testing.objects import MemoryObjectStore
from ar_testing.stand_in import shared

pytestmark = pytest.mark.integration

_PAGE = (
    b'<!doctype html><html><head><meta property="article:published_time" '
    b'content="2018-07-03T10:12:01+00:00" /></head><body><p>Third-party risk.</p></body></html>'
)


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


async def _bound(database_url: str, objects: MemoryObjectStore) -> ChatService:
    store = ChatService()
    store.objects = objects
    assert await bind_store(store, database_url, tenant_slug="dev") is not None
    return store


async def test_dates_read_from_a_page_survive_a_restart(database_url: str) -> None:
    engine = create_async_engine(database_url)
    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await apply(session)
    await engine.dispose()
    objects = MemoryObjectStore()
    first = await _bound(database_url, objects)
    binding: Any = first.tenant_binding
    tenant, admin = binding.tenant_id, next(iter(binding.users.values()))
    await shared().save_embeddings(first, tenant)
    actor = Actor(tenant, admin, PERMISSION_KEYS, roles=frozenset({"tenant_admin"}))
    book = KnowledgeBook(first)
    slug = f"dated-{uuid.uuid4().hex[:8]}"
    collection = book.create_collection(actor, {"name": slug, "slug": slug})
    made = book.create_source(
        actor, uuid.UUID(str(collection["id"])), {"name": "Site", "kind": "web", "config": {}}
    )
    source = first.knowledge_sources[uuid.UUID(str(made["id"]))]
    item: dict[str, object] = {"external_id": "https://example.org/a", "title": "A"}
    document = _stub(first, source, item, "text/html", [f"tenant:{tenant}"])
    note_dates(document, _PAGE)
    await flush_store(first)

    second = await _bound(database_url, objects)
    loaded = second.knowledge_documents[uuid.UUID(str(document["id"]))]
    metadata: Any = loaded["metadata"]
    assert metadata["published_at"] == "2018-07-03"
    assert loaded["source_modified_at"] is not None
