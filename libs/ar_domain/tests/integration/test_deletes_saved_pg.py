"""Deleting a collection or a library document is saved, against real Postgres.

Both failed and rolled back the whole save. A deleted collection's documents were kept in
the store as "deleted" and written back after the cascade had removed them (foreign key
violation). A deleted library document was removed from ``library_documents``, a table
migration 0058 retired. Proof: integration (testcontainers Postgres, migrated to head).
"""

import os
import subprocess
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from ar_common.time import utcnow
from ar_domain.agents.access import Actor
from ar_domain.chat.service import ChatService
from ar_domain.documents.lifecycle import delete_library
from ar_domain.durable.bind import bind_store
from ar_domain.durable.flush import TABLE_OF_BUCKET, flush_store
from ar_domain.durable.tracking import BUCKETS
from ar_domain.identity.permissions import PERMISSION_KEYS
from ar_domain.identity.seed import apply
from ar_domain.knowledge.book import KnowledgeBook
from ar_domain.knowledge.syncing import _stub
from ar_testing.objects import MemoryObjectStore
from ar_testing.stand_in import shared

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


async def _ready(database_url: str) -> tuple[ChatService, Actor]:
    engine = create_async_engine(database_url)
    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await apply(session)
    await engine.dispose()
    store = ChatService()
    store.objects = MemoryObjectStore()
    assert await bind_store(store, database_url, tenant_slug="dev") is not None
    binding: Any = store.tenant_binding
    tenant, admin = binding.tenant_id, next(iter(binding.users.values()))
    await shared().save_embeddings(store, tenant)
    return store, Actor(tenant, admin, PERMISSION_KEYS, roles=frozenset({"tenant_admin"}))


async def _count(database_url: str, sql: str, **params: object) -> int:
    engine = create_async_engine(database_url)
    async with engine.connect() as connection:
        found = await connection.execute(text(sql), params)
        value = int(found.scalar_one())
    await engine.dispose()
    return value


async def test_every_store_bucket_names_a_table(database_url: str) -> None:
    engine = create_async_engine(database_url)
    async with engine.connect() as connection:
        found = await connection.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        )
        tables = {row[0] for row in found}
    await engine.dispose()
    missing = sorted(
        bucket for bucket in BUCKETS if TABLE_OF_BUCKET.get(bucket, bucket) not in tables
    )
    assert missing == []


async def test_a_deleted_collection_is_saved_with_its_documents_gone(database_url: str) -> None:
    store, actor = await _ready(database_url)
    book = KnowledgeBook(store)
    slug = f"gone-{uuid.uuid4().hex[:8]}"
    collection = book.create_collection(actor, {"name": slug, "slug": slug})
    collection_id = uuid.UUID(str(collection["id"]))
    made = book.create_source(actor, collection_id, {"name": "Site", "kind": "web", "config": {}})
    source = store.knowledge_sources[uuid.UUID(str(made["id"]))]
    item: dict[str, object] = {"external_id": "https://example.org/page", "title": "Page"}
    document = _stub(store, source, item, "text/html", [f"tenant:{actor.tenant_id}"])
    await flush_store(store)
    assert (
        await _count(
            database_url,
            "SELECT count(*) FROM documents WHERE collection_id = :id",
            id=collection_id,
        )
        == 1
    )

    book.delete_collection(actor, collection_id)
    await flush_store(store)

    assert document["id"] not in store.knowledge_documents
    checks = {
        "collection": "SELECT count(*) FROM knowledge_collections WHERE id = :id",
        "sources": "SELECT count(*) FROM knowledge_sources WHERE collection_id = :id",
        "documents": "SELECT count(*) FROM documents WHERE collection_id = :id",
    }
    for name, sql in checks.items():
        assert await _count(database_url, sql, id=collection_id) == 0, name


async def test_a_deleted_library_document_is_saved(database_url: str) -> None:
    store, actor = await _ready(database_url)
    document_id = uuid.uuid4()
    store.library_documents[document_id] = {
        "id": document_id,
        "tenant_id": actor.tenant_id,
        "owner_user_id": actor.user_id,
        "title": "Report",
        "filename": "report.txt",
        "content_hash": uuid.uuid4().hex,
        "passages": [{"text": "The report.", "page": 1, "anchor": "p1"}],
        "status": "ready",
        "created_at": utcnow(),
        "updated_at": utcnow(),
    }
    await flush_store(store)
    assert (
        await _count(database_url, "SELECT count(*) FROM documents WHERE id = :id", id=document_id)
        == 1
    )

    delete_library(store, actor, document_id)
    await flush_store(store)

    assert (
        await _count(database_url, "SELECT count(*) FROM documents WHERE id = :id", id=document_id)
        == 0
    )
