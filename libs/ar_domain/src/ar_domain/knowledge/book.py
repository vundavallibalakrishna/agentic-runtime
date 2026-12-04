"""Collections, sources and documents for the dev API.

Postgres tables are revision 0014. A bound process flushes this cache (OQ-38).
It uses the same ingest and retrieval functions as the worker.
"""

import hashlib
import os
import uuid
from typing import TYPE_CHECKING, Any

from ar_common.errors import ArError, ConflictError, ErrorCode, NotFoundError, ValidationFailedError
from ar_common.ids import new_id
from ar_common.time import utcnow
from ar_domain.audit.memory import remember
from ar_domain.durable.tracking import keep
from ar_domain.knowledge.access import can_manage, can_read_document, can_see
from ar_domain.knowledge.acl import collection_acl
from ar_domain.knowledge.embedding import choose_model, collection_dims
from ar_domain.knowledge.fetchers import check
from ar_domain.knowledge.pipeline import ingest_or_enqueue, stored_bytes
from ar_domain.knowledge.raw import revisions_of
from ar_domain.knowledge.searching import search as run_search
from ar_domain.knowledge.store import memory_index
from ar_domain.knowledge.store_types import SUPPORTED_DIMS, PhysicalCollectionSpec
from ar_domain.knowledge.syncing import (
    acl_sync,
    by_external,
    close_jobs,
    delete_document,
    finish_job,
    open_job,
    sync_source,
)
from ar_domain.knowledge.syncutil import run_sync
from ar_domain.models.embedding import EMBED_ALIAS

if TYPE_CHECKING:
    from ar_domain.agents.access import Actor

_KINDS = frozenset(
    {
        "upload",
        "web",
        "s3",
        "sharepoint",
        "confluence",
        "google_drive",
        "database",
        "mcp_resource",
    }
)
_VISIBILITY = frozenset({"private", "team", "tenant"})
_CLASS = frozenset({"public", "internal", "confidential", "restricted"})


def _whole_number(value: object, default: int) -> int:
    """A positive integer argument. Blank text from a tool call keeps the default."""
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, int):
        number = value
    elif isinstance(value, float):
        number = int(value)
    elif isinstance(value, str):
        try:
            number = int(value.strip())
        except ValueError:
            return default
    else:
        return default
    return number if number > 0 else default


def _bar(value: object) -> float | None:
    """A caller's own rerank bar, or none to take the rerank model's."""
    if value is None or value == "":
        return None
    try:
        bar = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValidationFailedError("min_score must be a number between 0 and 1") from exc
    if not 0.0 <= bar <= 1.0:
        raise ValidationFailedError("min_score must be a number between 0 and 1")
    return bar


def _document_ids(value: object) -> list[uuid.UUID] | None:
    if not isinstance(value, list) or not value:
        return None
    if len(value) > 50:
        raise ValidationFailedError("name at most 50 documents")
    return [uuid.UUID(str(item)) for item in value]


class KnowledgeBook:
    """Object-level access. A missing or foreign row is 404."""

    def __init__(self, store: Any) -> None:
        self.store = store
        for name in (
            "knowledge_collections",
            "knowledge_sources",
            "knowledge_documents",
            "document_chunks",
            "ingestion_jobs",
            "user_emails",
            "user_clearance",
            "user_groups",
            "group_keys",
        ):
            if not isinstance(getattr(store, name, None), dict):
                setattr(store, name, {})

    def list_collections(self, actor: Actor) -> list[dict[str, object]]:
        from ar_domain.knowledge.uploads import is_system  # noqa: PLC0415

        rows = [
            self._collection_view(actor, row)
            for row in self.store.knowledge_collections.values()
            if can_see(actor, row) and not (isinstance(row, dict) and is_system(row))
        ]
        rows.sort(key=lambda item: str(item["name"]).lower())
        return rows

    def create_collection(self, actor: Actor, body: dict[str, object]) -> dict[str, object]:
        self._require_manage(actor)
        slug = str(body.get("slug") or "").strip().lower()
        name = str(body.get("name") or "").strip()
        if not slug or not name or any(char.isspace() for char in slug):
            raise ValidationFailedError("slug and name are required")
        if any(
            row.get("tenant_id") == actor.tenant_id and str(row.get("slug")) == slug
            for row in self.store.knowledge_collections.values()
        ):
            raise ConflictError("slug is already in use")
        self._limits(actor, adding=1)
        visibility = str(body.get("visibility") or "tenant")
        if visibility not in _VISIBILITY:
            raise ValidationFailedError("visibility is invalid")
        classification = str(body.get("classification") or "internal")
        if classification not in _CLASS:
            raise ValidationFailedError("classification is invalid")
        chunking = _chunking(body.get("chunking"))
        # The model is chosen, and asked for a vector, before anything is created.
        model = _embedding_fields(self.store, actor.tenant_id, body)
        dims = int(model["dims"])  # type: ignore[call-overload]
        if dims not in SUPPORTED_DIMS:
            raise _too_wide(dims)
        chunking.update(_sizes(model))
        collection_id = new_id()
        backend = os.environ.get("AR_VECTOR_BACKEND", "pgvector").strip() or "pgvector"
        if backend not in {"pgvector", "qdrant"}:
            backend = "pgvector"
        store_collection = run_sync(
            memory_index(self.store).ensure_collection(
                PhysicalCollectionSpec(
                    tenant_id=actor.tenant_id,
                    collection_id=collection_id,
                    model_key=str(model["embedding_alias"]),
                    dims=dims,
                )
            )
        )
        now = utcnow()
        row = {
            "id": collection_id,
            "tenant_id": actor.tenant_id,
            "slug": slug,
            "name": name,
            "description": str(body.get("description") or ""),
            "owner_team_id": body.get("owner_team_id"),
            "visibility": visibility,
            "acl_mode": str(body.get("acl_mode") or "source"),
            "sensitivity": str(body.get("sensitivity") or "normal"),
            "classification": classification,
            "embedding_alias": model["embedding_alias"],
            "embedding_model": model["embedding_model"],
            "embedding_model_id": model["embedding_model_id"],
            "dims": dims,
            "index_version": 1,
            "store_backend": backend,
            "store_collection": store_collection,
            "text_search_config": str(body.get("text_search_config") or "simple"),
            "chunking": chunking,
            "stats": {"documents": 0, "chunks": 0, "bytes": 0, "failed": 0},
            "created_by": actor.user_id,
            "created_at": now,
            "updated_at": now,
        }
        self.store.knowledge_collections[collection_id] = row
        self._upload_source(actor, row)
        remember(
            self.store,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="collection.created",
            target_type="knowledge_collection",
            target_id=collection_id,
            detail={"slug": slug},
        )
        return self._collection_view(actor, row)

    def get_collection(self, actor: Actor, collection_id: uuid.UUID) -> dict[str, object]:
        return self._collection_view(actor, self._visible(actor, collection_id))

    def patch_collection(
        self, actor: Actor, collection_id: uuid.UUID, body: dict[str, object]
    ) -> dict[str, object]:
        row = self._managed(actor, collection_id)
        for key in ("name", "description", "visibility", "sensitivity", "classification"):
            if key in body and body[key] is not None:
                row[key] = body[key]
        if "owner_team_id" in body:
            row["owner_team_id"] = body["owner_team_id"]
        row["updated_at"] = utcnow()
        remember(
            self.store,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="collection.updated",
            target_type="knowledge_collection",
            target_id=collection_id,
            detail={"fields": sorted(body)},
        )
        return self._collection_view(actor, row)

    def delete_collection(self, actor: Actor, collection_id: uuid.UUID) -> dict[str, object]:
        row = self._managed(actor, collection_id)
        if self._bound(row):
            raise ConflictError("a published agent still uses this collection")
        for document in list(self.store.knowledge_documents.values()):
            same = document.get("collection_id") == collection_id
            if same and document.get("status") != "deleted":
                delete_document(self.store, document, actor_id=actor.user_id)
        run_sync(
            memory_index(self.store).drop_collection(
                str(row.get("store_collection")), actor.tenant_id, collection_id
            )
        )
        # The database removes a collection's sources, jobs and documents with it
        # (ON DELETE CASCADE). They leave the store too: a document left behind as
        # "deleted" was written back after the collection was gone, and the save failed.
        for bucket in ("knowledge_documents", "knowledge_sources", "ingestion_jobs"):
            rows = getattr(self.store, bucket)
            for key in [k for k, v in rows.items() if v.get("collection_id") == collection_id]:
                rows.pop(key, None)
        self.store.knowledge_collections.pop(collection_id, None)
        remember(
            self.store,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="collection.deleted",
            target_type="knowledge_collection",
            target_id=collection_id,
            detail={"slug": str(row.get("slug"))},
        )
        return {"id": str(collection_id), "status": "deleted"}

    async def reindex_collection(
        self, actor: Actor, collection_id: uuid.UUID, body: dict[str, object]
    ) -> dict[str, object]:
        """Queue a re-index with the settings asked for, and return its job id at once.

        The settings are checked here, so a mistake is answered now, and travel with the
        job. The collection keeps the settings and the index it is searched with until
        the ingest worker has built the new version (``knowledge.reindexing``).
        """
        from ar_domain.knowledge.dispatch import request_reindex  # noqa: PLC0415

        row = self._managed(actor, collection_id)
        target = self._reindex_target(actor, row, body)
        job = await request_reindex(self.store, row, target, actor_id=actor.user_id)
        return {"job_id": str(job["id"])}

    def _reindex_target(
        self, actor: Actor, row: dict[str, object], body: dict[str, object]
    ) -> dict[str, object]:
        """The collection settings a re-index builds its new version with."""
        backend = body.get("target_backend")
        if backend and backend != str(row.get("store_backend") or "pgvector"):
            raise ValidationFailedError(
                "moving a collection to another vector store is a store migration, not a re-index"
            )
        target: dict[str, object] = {
            "embedding_alias": row.get("embedding_alias"),
            "embedding_model": row.get("embedding_model"),
            "embedding_model_id": row.get("embedding_model_id"),
            "store_collection": row.get("store_collection"),
            "text_search_config": row.get("text_search_config") or "simple",
            "chunking": _sizes(row.get("chunking")) | _chunk_settings(row.get("chunking")),
        }
        if body.get("embedding_alias"):
            target.update(self._model_fields(actor, row, str(body["embedding_alias"])))
        if isinstance(body.get("chunking"), dict):
            target["chunking"] = {**_chunking(body["chunking"]), **_sizes(target["chunking"])}
        if body.get("text_search_config") in {"simple", "english"}:
            target["text_search_config"] = body["text_search_config"]
        from ar_domain.knowledge.index_text import chunking_with_text_version  # noqa: PLC0415

        held = target.get("chunking")
        target["chunking"] = chunking_with_text_version(held if isinstance(held, dict) else {})
        model_id = target.get("embedding_model_id")
        target["embedding_model_id"] = None if model_id is None else str(model_id)
        return target

    def _model_fields(self, actor: Actor, row: dict[str, object], alias: str) -> dict[str, object]:
        """The collection fields of the model ``alias`` names now, for a re-index into it."""
        model = choose_model(self.store, actor.tenant_id, alias)
        dims = int(model["dims"])  # type: ignore[call-overload]
        if dims not in SUPPORTED_DIMS:
            raise _too_wide(dims)
        store_collection = row.get("store_collection")
        if dims != collection_dims(row):
            # Vectors of another length live in another physical collection.
            store_collection = run_sync(
                memory_index(self.store).ensure_collection(
                    PhysicalCollectionSpec(
                        tenant_id=actor.tenant_id,
                        collection_id=uuid.UUID(str(row["id"])),
                        model_key=alias,
                        dims=dims,
                    )
                )
            )
        raw = row.get("chunking")
        chunking = dict(raw) if isinstance(raw, dict) else {}
        chunking.pop("request_dims", None)
        chunking.pop("embedding_model", None)
        return {
            "embedding_alias": model["embedding_alias"],
            "embedding_model": model["embedding_model"],
            "embedding_model_id": model["embedding_model_id"],
            "store_collection": store_collection,
            "chunking": {**chunking, **_sizes(model)},
        }

    def list_sources(self, actor: Actor, collection_id: uuid.UUID) -> list[dict[str, object]]:
        self._visible(actor, collection_id)
        return [
            self._source_view(row)
            for row in self.store.knowledge_sources.values()
            if row.get("collection_id") == collection_id
        ]

    def create_source(
        self,
        actor: Actor,
        collection_id: uuid.UUID,
        body: dict[str, object],
        *,
        first_sync: bool = True,
    ) -> dict[str, object]:
        """Make a source. ``first_sync`` reads it at once, here; a caller that hands the
        sync to a worker passes False and starts it with ``start_sync``."""
        collection = self._managed(actor, collection_id)
        kind = str(body.get("kind") or "")
        if kind not in _KINDS:
            raise ValidationFailedError("kind is invalid")
        owned = [
            row
            for row in self.store.knowledge_sources.values()
            if row.get("collection_id") == collection_id
        ]
        if len(owned) >= 20:
            raise ArError(ErrorCode.PLAN_LIMIT_REACHED, "a collection can have 20 sources")
        now = utcnow()
        source_id = new_id()
        row = {
            "id": source_id,
            "tenant_id": actor.tenant_id,
            "collection_id": collection_id,
            "name": str(body.get("name") or kind),
            "kind": kind,
            "config": body.get("config") if isinstance(body.get("config"), dict) else {},
            "secret_ref_id": body.get("secret_id"),
            "data_connection_id": body.get("data_connection_id"),
            "sync_schedule": body.get("sync_schedule"),
            "acl_sync_schedule": body.get("acl_sync_schedule") or "*/10 * * * *",
            "temporal_schedule_id": f"ks-sync-{source_id}",
            "status": "active",
            "last_sync_at": None,
            "last_sync_status": None,
            "cursor": {},
            "created_by": actor.user_id,
            "created_at": now,
            "updated_at": now,
        }
        # Keep the stored row: the first sync below writes the cursor and sync state onto
        # it, and the production store would otherwise hold a copy that never sees them.
        row = keep(self.store.knowledge_sources, source_id, row)
        remember(
            self.store,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="source.created",
            target_type="knowledge_source",
            target_id=source_id,
            detail={"kind": kind},
        )
        if kind != "upload" and first_sync:
            sync_source(self.store, row, mode="full", actor_id=actor.user_id)
        del collection
        return self._source_view(row)

    def get_source(self, actor: Actor, source_id: uuid.UUID) -> dict[str, object]:
        return self._source_view(self._source(actor, source_id))

    def patch_source(
        self, actor: Actor, source_id: uuid.UUID, body: dict[str, object]
    ) -> dict[str, object]:
        row = self._source(actor, source_id, manage=True)
        if isinstance(body.get("config"), dict):
            row["config"] = body["config"]
        if body.get("name"):
            row["name"] = body["name"]
        if "sync_schedule" in body:
            row["sync_schedule"] = body["sync_schedule"]
        row["updated_at"] = utcnow()
        remember(
            self.store,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="source.updated",
            target_type="knowledge_source",
            target_id=source_id,
            detail={},
        )
        return self._source_view(row)

    def delete_source(self, actor: Actor, source_id: uuid.UUID) -> dict[str, object]:
        row = self._source(actor, source_id, manage=True)
        if row.get("kind") == "upload":
            raise ConflictError("the uploads source stays with the collection")
        for document in list(self.store.knowledge_documents.values()):
            if document.get("source_id") == source_id and document.get("status") != "deleted":
                delete_document(self.store, document, actor_id=actor.user_id)
        # The database removes a source's documents with the source. The copies here go
        # too: one left behind, marked deleted, was saved again after its source was gone,
        # which the database refused, so a source could not be deleted at all.
        gone = {
            key
            for key, document in self.store.knowledge_documents.items()
            if document.get("source_id") == source_id
        }
        for bucket, owner in (
            ("document_chunks", "document_id"),
            ("document_revisions", "document_id"),
        ):
            held = getattr(self.store, bucket, None)
            if isinstance(held, dict):
                for key in [key for key, row in held.items() if row.get(owner) in gone]:
                    held.pop(key, None)
        for key in gone:
            self.store.knowledge_documents.pop(key, None)
        self.store.knowledge_sources.pop(source_id, None)
        remember(
            self.store,
            tenant_id=actor.tenant_id,
            actor_id=actor.user_id,
            action="source.deleted",
            target_type="knowledge_source",
            target_id=source_id,
            detail={},
        )
        return {"id": str(source_id), "status": "deleted"}

    def test_source(self, actor: Actor, source_id: uuid.UUID) -> dict[str, object]:
        return check({**self._source(actor, source_id, manage=True), "store": self.store})

    async def start_sync(self, actor: Actor, source_id: uuid.UUID, mode: str) -> dict[str, object]:
        """Start a sync where this install runs them, and return its job id."""
        from ar_domain.knowledge.dispatch import request_sync  # noqa: PLC0415

        row = self._source(actor, source_id, manage=True)
        if mode not in {"incremental", "full"}:
            raise ValidationFailedError("mode must be incremental or full")
        stored = self.store.knowledge_sources.get(source_id)
        job = await request_sync(
            self.store,
            stored if isinstance(stored, dict) else row,
            mode=mode,
            actor_id=actor.user_id,
        )
        return {"job_id": str(job["id"])}

    def sync(self, actor: Actor, source_id: uuid.UUID, mode: str) -> dict[str, object]:
        row = self._source(actor, source_id, manage=True)
        if mode not in {"incremental", "full"}:
            raise ValidationFailedError("mode must be incremental or full")
        job = sync_source(self.store, row, mode=mode, actor_id=actor.user_id)
        return {"job_id": str(job["id"])}

    def pause(self, actor: Actor, source_id: uuid.UUID) -> dict[str, object]:
        row = self._source(actor, source_id, manage=True)
        row["status"] = "paused"
        return self._source_view(row)

    def resume(self, actor: Actor, source_id: uuid.UUID) -> dict[str, object]:
        row = self._source(actor, source_id, manage=True)
        row["status"] = "active"
        return self._source_view(row)

    def acl(self, actor: Actor, source_id: uuid.UUID) -> dict[str, object]:
        row = self._source(actor, source_id, manage=True)
        job = acl_sync(self.store, row, actor_id=actor.user_id)
        return {"job_id": str(job["id"])}

    def list_documents(
        self,
        actor: Actor,
        collection_id: uuid.UUID,
        *,
        query: str = "",
        status: str = "",
        source_id: uuid.UUID | None = None,
    ) -> list[dict[str, object]]:
        collection = self._visible(actor, collection_id)
        manager = can_manage(actor, collection)
        found: list[dict[str, object]] = []
        for row in self.store.knowledge_documents.values():
            if row.get("collection_id") != collection_id or row.get("status") == "deleted":
                continue
            if status and row.get("status") != status:
                continue
            if source_id is not None and row.get("source_id") != source_id:
                continue
            if query and query.lower() not in str(row.get("title") or "").lower():
                continue
            readable = can_read_document(self.store, actor, row, collection)
            if not readable and not manager:
                continue
            view = self._document_view(row)
            view["can_read"] = readable
            found.append(view)
        return found

    async def add_documents(
        self, actor: Actor, collection_id: uuid.UUID, body: dict[str, object]
    ) -> dict[str, object]:
        collection = self._managed(actor, collection_id)
        file_ids = body.get("file_ids")
        if not isinstance(file_ids, list) or not file_ids or len(file_ids) > 100:
            raise ValidationFailedError("file_ids must contain 1 to 100 files")
        source = self._uploads(collection_id)
        requested = body.get("acl_principals")
        if isinstance(requested, list) and requested:
            principals = [str(item) for item in requested]
        else:
            principals = collection_acl(
                visibility=str(collection.get("visibility") or "tenant"),
                owner_team_id=None
                if collection.get("owner_team_id") is None
                else str(collection.get("owner_team_id")),
                created_by=str(collection.get("created_by") or actor.user_id),
            )
            if collection.get("acl_mode") == "source" and not requested:
                principals = [f"user:{actor.user_id}", "tenant:*"]
        from ar_domain.durable.intake import ingest_workflow_id  # noqa: PLC0415

        added: list[dict[str, object]] = []
        for raw_id in dict.fromkeys(str(item) for item in file_ids):
            file_id = uuid.UUID(raw_id)
            file_row = self.store.files.get(file_id)
            if (
                not isinstance(file_row, dict)
                or file_row.get("tenant_id") != actor.tenant_id
                or file_row.get("owner_user_id") != actor.user_id
                or file_row.get("status") != "ready"
            ):
                raise ValidationFailedError("files must be ready and owned by you")
            self._byte_limit(actor, int(file_row.get("size_bytes") or 0))
            # One file is one document in a collection. A re-send (the first answer was
            # lost on the way, or the person sent it twice) gets the document it made.
            document = by_external(self.store, source["id"], raw_id)
            if document is not None and document.get("status") != "deleted":
                added.append(document)
                continue
            if document is None:
                document = self._new_document(
                    actor, collection, source, file_row, principals, external_id=raw_id
                )
            else:
                # Removed earlier and sent again: the same row comes back and is indexed again.
                document.update(
                    status="pending",
                    error=None,
                    version_hash="",
                    indexed_at=None,
                    acl_principals=principals,
                    acl_hash=hashlib.sha256("|".join(sorted(principals)).encode()).hexdigest(),
                    updated_at=utcnow(),
                )
                keep(self.store.knowledge_documents, document["id"], document)
            open_job(
                self.store,
                tenant_id=actor.tenant_id,
                collection_id=collection_id,
                source_id=source["id"],  # type: ignore[arg-type]
                kind="single_document",
                triggered_by="upload",
                workflow_id=ingest_workflow_id(document["id"]),
            )
            remember(
                self.store,
                tenant_id=actor.tenant_id,
                actor_id=actor.user_id,
                action="document.added",
                target_type="document",
                target_id=document["id"],
                detail={"title": document["title"]},
            )
            added.append(document)
        documents = []
        for document in added:
            # Saved first, then handed to the worker: the request does not index.
            if document.get("status") == "pending":
                status = await ingest_or_enqueue(self.store, uuid.UUID(str(document["id"])))
                close_jobs(self.store, document, status)
            view = self._document_view(self.store.knowledge_documents[document["id"]])
            view["can_read"] = True
            documents.append(view)
        return {"documents": documents}

    def get_document(self, actor: Actor, document_id: uuid.UUID) -> dict[str, object]:
        document, collection = self._document(actor, document_id)
        view = self._document_view(document)
        view["summary"] = document.get("summary") or ""
        view["language"] = document.get("language")
        view["can_read"] = can_read_document(self.store, actor, document, collection)
        view["revisions"] = [
            {
                "id": str(row["id"]),
                "file_id": None if row.get("file_id") is None else str(row["file_id"]),
                "version_hash": row.get("version_hash"),
                "size_bytes": row.get("size_bytes"),
                "captured_at": str(row.get("captured_at") or ""),
                "metadata": row.get("metadata") if isinstance(row.get("metadata"), dict) else {},
            }
            for row in revisions_of(self.store, document["id"])
        ]
        view["jobs"] = [
            self._job_view(row)
            for row in self.store.ingestion_jobs.values()
            if row.get("source_id") == document.get("source_id")
        ][-10:]
        return view

    def document_text(
        self, actor: Actor, document_id: uuid.UUID, *, offset: int = 0, max_chars: int = 0
    ) -> dict[str, object]:
        """A document's indexed text, for anyone who may read it, a part at a time.

        The text is the document's passages in order, with the overlap between one passage
        and the next removed. ``max_chars`` is at most ``DOCUMENT_PAGE_MAX`` (spec 08 §6), the
        default; ``next_offset`` is where the following part starts, or None at the end.
        """

        document, collection = self._document(actor, document_id)
        version = str(collection.get("index_version") or 1)
        rows = sorted(
            (
                row
                for row in self.store.document_chunks.values()
                if isinstance(row, dict)
                and row.get("document_id") == document["id"]
                and str(row.get("index_version") or 1) == version
            ),
            key=lambda row: str(row.get("ordinal") or 0).zfill(9),
        )
        text = _joined([str(row.get("text") or "") for row in rows])
        size = min(max_chars, DOCUMENT_PAGE_MAX) if max_chars > 0 else DOCUMENT_PAGE_MAX
        start = min(max(offset, 0), len(text))
        end = min(start + size, len(text))
        return {
            "id": str(document["id"]),
            "title": document.get("title"),
            "uri": document.get("uri"),
            "text": text[start:end],
            "offset": start,
            "next_offset": end if end < len(text) else None,
            "total_chars": len(text),
        }

    def chunks(self, actor: Actor, document_id: uuid.UUID) -> list[dict[str, object]]:
        document, collection = self._document(actor, document_id)
        if not can_manage(actor, collection):
            raise NotFoundError()
        rows = [
            {
                "id": str(row["id"]),
                "ordinal": row["ordinal"],
                "text": row["text"],
                "context_prefix": row.get("context_prefix") or "",
                "heading_path": row.get("heading_path") or [],
                "page_from": row.get("page_from"),
                "page_to": row.get("page_to"),
                "token_count": row["token_count"],
            }
            for row in self.store.document_chunks.values()
            if row.get("document_id") == document["id"]
            and int(row.get("index_version") or 1) == _in_use(collection)
        ]
        rows.sort(key=lambda item: int(item["ordinal"]))
        return rows

    async def add_member(
        self, actor: Actor, collection_id: uuid.UUID, body: dict[str, object]
    ) -> dict[str, object]:
        from ar_domain.knowledge.members import add_member  # noqa: PLC0415

        return await add_member(self.store, actor, collection_id, body)

    async def refresh_document(self, actor: Actor, document_id: uuid.UUID) -> dict[str, object]:
        from ar_domain.knowledge.members import refresh_document  # noqa: PLC0415

        return await refresh_document(self.store, actor, document_id)

    async def reingest(self, actor: Actor, document_id: uuid.UUID) -> dict[str, object]:
        document, _collection = self._document(actor, document_id, manage=True)
        raw = stored_bytes(self.store, uuid.UUID(str(document["id"])))
        document["version_hash"] = ""
        await ingest_or_enqueue(self.store, uuid.UUID(str(document["id"])), raw)
        return self._document_view(document)

    def remove_document(self, actor: Actor, document_id: uuid.UUID) -> dict[str, object]:
        document, _collection = self._document(actor, document_id, manage=True)
        source = self.store.knowledge_sources.get(document.get("source_id"))
        if not isinstance(source, dict) or source.get("kind") != "upload":
            raise ConflictError("delete a synced document at its source")
        delete_document(self.store, document, actor_id=actor.user_id)
        return {"id": str(document_id), "status": "deleted"}

    def list_jobs(self, actor: Actor, collection_id: uuid.UUID) -> list[dict[str, object]]:
        self._visible(actor, collection_id)
        return [
            self._job_view(row)
            for row in self.store.ingestion_jobs.values()
            if row.get("collection_id") == collection_id
        ]

    def get_job(self, actor: Actor, job_id: uuid.UUID) -> dict[str, object]:
        row = self.store.ingestion_jobs.get(job_id)
        if not isinstance(row, dict) or row.get("tenant_id") != actor.tenant_id:
            raise NotFoundError()
        self._visible(actor, uuid.UUID(str(row["collection_id"])))
        return self._job_view(row)

    def cancel_job(self, actor: Actor, job_id: uuid.UUID) -> dict[str, object]:
        row = self.store.ingestion_jobs.get(job_id)
        if not isinstance(row, dict) or row.get("tenant_id") != actor.tenant_id:
            raise NotFoundError()
        self._managed(actor, uuid.UUID(str(row["collection_id"])))
        if row.get("status") in {"queued", "running"}:
            finish_job(row, status="cancelled")
        return self._job_view(row)

    def search(self, actor: Actor, body: dict[str, object]) -> dict[str, object]:
        raw_ids = body.get("collection_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            raise ValidationFailedError("collection_ids is required")
        from ar_common.settings import get_settings  # noqa: PLC0415
        from ar_domain.knowledge.retrieval import result_count  # noqa: PLC0415

        most = int(get_settings().knowledge_search_max_hits)
        asked = body.get("top_k", body.get("topK"))
        top_k = _whole_number(asked, result_count())
        if top_k < 1 or top_k > most:
            raise ValidationFailedError(f"top_k must be between 1 and {most}")
        return run_search(
            self.store,
            actor,
            query=str(body.get("query") or ""),
            collection_ids=[uuid.UUID(str(item)) for item in raw_ids],
            top_k=top_k,
            debug=bool(body.get("debug")),
            min_score=_bar(body.get("min_score", body.get("minScore"))),
            document_ids=_document_ids(body.get("document_ids", body.get("documentIds"))),
            candidate_k=_optional_positive(body.get("candidate_k", body.get("candidateK"))),
            max_passages_per_document=_optional_positive(
                body.get("max_per_document", body.get("maxPerDocument"))
            ),
        )

    def _upload_source(self, actor: Actor, collection: dict[str, object]) -> dict[str, object]:
        return self.create_source(
            actor,
            uuid.UUID(str(collection["id"])),
            {"name": "uploads", "kind": "upload", "config": {}},
        )

    def _new_document(
        self,
        actor: Actor,
        collection: dict[str, object],
        source: dict[str, object],
        file_row: dict[str, object],
        principals: list[str],
        *,
        external_id: str,
    ) -> dict[str, object]:
        document_id = new_id()
        now = utcnow()
        row = {
            "id": document_id,
            "tenant_id": actor.tenant_id,
            "collection_id": collection["id"],
            "source_id": source["id"],
            "external_id": external_id,
            "uri": f"file:{file_row.get('id')}",
            "title": str(file_row.get("name") or "Untitled"),
            "mime_type": str(file_row.get("mime_type") or "text/markdown"),
            "version_hash": "",
            "size_bytes": int(file_row.get("size_bytes") or 0),  # type: ignore[call-overload]
            "language": None,
            "classification": str(collection.get("classification") or "internal"),
            "acl_principals": principals,
            "acl_hash": hashlib.sha256("|".join(sorted(principals)).encode()).hexdigest(),
            "raw_file_id": file_row.get("id"),
            "summary": "",
            "status": "pending",
            "error": None,
            "indexed_at": None,
            "created_at": now,
            "updated_at": now,
        }
        return keep(self.store.knowledge_documents, document_id, row)

    def _visible(self, actor: Actor, collection_id: uuid.UUID) -> dict[str, object]:
        row = self.store.knowledge_collections.get(collection_id)
        if not isinstance(row, dict) or not can_see(actor, row):
            raise NotFoundError()
        return row

    def _managed(self, actor: Actor, collection_id: uuid.UUID) -> dict[str, object]:
        row = self._visible(actor, collection_id)
        if not can_manage(actor, row):
            raise ArError(ErrorCode.FORBIDDEN, "you cannot manage this collection")
        return row

    def _source(
        self, actor: Actor, source_id: uuid.UUID, *, manage: bool = False
    ) -> dict[str, object]:
        row = self.store.knowledge_sources.get(source_id)
        if not isinstance(row, dict) or row.get("tenant_id") != actor.tenant_id:
            raise NotFoundError()
        if manage:
            self._managed(actor, uuid.UUID(str(row["collection_id"])))
        else:
            self._visible(actor, uuid.UUID(str(row["collection_id"])))
        return row

    def _uploads(self, collection_id: uuid.UUID) -> dict[str, object]:
        for row in self.store.knowledge_sources.values():
            if row.get("collection_id") == collection_id and row.get("kind") == "upload":
                return row  # type: ignore[no-any-return]
        raise NotFoundError()

    def _document(
        self, actor: Actor, document_id: uuid.UUID, *, manage: bool = False
    ) -> tuple[dict[str, object], dict[str, object]]:
        row = self.store.knowledge_documents.get(document_id)
        if not isinstance(row, dict) or row.get("tenant_id") != actor.tenant_id:
            raise NotFoundError()
        collection = self.store.knowledge_collections.get(row.get("collection_id"))
        if not isinstance(collection, dict) or not can_see(actor, collection):
            raise NotFoundError()
        if manage and not can_manage(actor, collection):
            raise ArError(ErrorCode.FORBIDDEN, "you cannot manage this document")
        if (
            not manage
            and not can_manage(actor, collection)
            and not can_read_document(self.store, actor, row, collection)
        ):
            raise NotFoundError()
        return row, collection

    def _limits(self, actor: Actor, *, adding: int) -> None:
        from ar_domain.identity.plan_limits import guard  # noqa: PLC0415

        owned = [
            row
            for row in self.store.knowledge_collections.values()
            if row.get("tenant_id") == actor.tenant_id
        ]
        if adding:
            guard(self.store, actor.tenant_id, "max_collections", adding, current=len(owned))

    def _byte_limit(self, actor: Actor, extra: int) -> None:
        from ar_domain.identity.plan_limits import guard  # noqa: PLC0415

        documents = [
            row
            for row in self.store.knowledge_documents.values()
            if row.get("tenant_id") == actor.tenant_id and row.get("status") != "deleted"
        ]
        total = sum(int(row.get("size_bytes") or 0) for row in documents)
        guard(self.store, actor.tenant_id, "max_knowledge_documents", 1, current=len(documents))
        guard(self.store, actor.tenant_id, "max_knowledge_bytes", extra, current=total)

    def _bound(self, collection: dict[str, object]) -> bool:
        slug = str(collection.get("slug"))
        for version in self.store.versions.values():
            if version.get("state") != "published":
                continue
            definition = version.get("definition")
            if not isinstance(definition, dict):
                continue
            knowledge = definition.get("knowledge")
            if isinstance(knowledge, dict) and slug in set(knowledge.get("collections") or []):
                return True
        return False

    def _collection_view(self, actor: Actor, row: dict[str, object]) -> dict[str, object]:
        sources = [
            item
            for item in self.store.knowledge_sources.values()
            if item.get("collection_id") == row.get("id")
        ]
        synced = (item.get("last_sync_at") for item in sources if item.get("last_sync_at"))
        last = max(synced, default=None)
        stats = row.get("stats") if isinstance(row.get("stats"), dict) else {}
        return {
            "id": str(row["id"]),
            "slug": row["slug"],
            "name": row["name"],
            "description": row.get("description") or "",
            "visibility": row.get("visibility"),
            "acl_mode": row.get("acl_mode"),
            "sensitivity": row.get("sensitivity"),
            "classification": row.get("classification"),
            "embedding_alias": row.get("embedding_alias"),
            "embedding_model": row.get("embedding_model"),
            "dims": collection_dims(row),
            "index_version": row.get("index_version"),
            "store_backend": row.get("store_backend"),
            "owner_team": None
            if row.get("owner_team_id") is None
            else str(row.get("owner_team_id")),
            "stats": {
                "documents": int(stats.get("documents") or 0),  # type: ignore[attr-defined]
                "chunks": int(stats.get("chunks") or 0),  # type: ignore[attr-defined]
                "bytes": int(stats.get("bytes") or 0),  # type: ignore[attr-defined]
                "failed": int(stats.get("failed") or 0),  # type: ignore[attr-defined]
            },
            "sources_count": len(sources),
            "last_sync_at": None if last is None else str(last),
            "can_manage": can_manage(actor, row),
        }

    def _source_view(self, row: dict[str, object]) -> dict[str, object]:
        return {
            "id": str(row["id"]),
            "collection_id": str(row["collection_id"]),
            "name": row["name"],
            "kind": row["kind"],
            "config": row.get("config") or {},
            "status": row.get("status"),
            "sync_schedule": row.get("sync_schedule"),
            "acl_sync_schedule": row.get("acl_sync_schedule"),
            "last_sync_at": None if row.get("last_sync_at") is None else str(row["last_sync_at"]),
            "last_sync_status": row.get("last_sync_status"),
        }

    def _document_view(self, row: dict[str, object]) -> dict[str, object]:
        source = self.store.knowledge_sources.get(row.get("source_id"), {})
        collection = self.store.knowledge_collections.get(row.get("collection_id"))
        acl = row.get("acl_principals")
        return {
            "id": str(row["id"]),
            "title": row.get("title"),
            "uri": row.get("uri"),
            "mime_type": row.get("mime_type"),
            "size_bytes": row.get("size_bytes"),
            "status": row.get("status"),
            "error": row.get("error"),
            "source": {
                "id": str(source.get("id") or ""),
                "name": source.get("name"),
                "kind": source.get("kind"),
            },
            "classification": row.get("classification"),
            "acl_principal_count": len(acl) if isinstance(acl, list) else 0,
            "source_modified_at": row.get("source_modified_at"),
            "indexed_at": None if row.get("indexed_at") is None else str(row.get("indexed_at")),
            "summary": row.get("summary") or "",
            "chunk_count": sum(
                1
                for chunk in self.store.document_chunks.values()
                if chunk.get("document_id") == row.get("id")
                and int(chunk.get("index_version") or 1) == _in_use(collection)
            ),
        }

    def _job_view(self, row: dict[str, object]) -> dict[str, object]:
        return {
            "id": str(row["id"]),
            "kind": row.get("kind"),
            "status": row.get("status"),
            "stats": row.get("stats") or {},
            "error": row.get("error"),
            "triggered_by": row.get("triggered_by"),
            "started_at": None if row.get("started_at") is None else str(row.get("started_at")),
            "finished_at": None if row.get("finished_at") is None else str(row.get("finished_at")),
            "failures": row.get("failures") or [],
        }

    def _require_manage(self, actor: Actor) -> None:
        if "knowledge:manage" not in actor.permissions:
            raise ArError(ErrorCode.FORBIDDEN, "knowledge:manage is required")


def _embedding_fields(
    store: Any, tenant_id: uuid.UUID, body: dict[str, object]
) -> dict[str, object]:
    raw = body.get("dims")
    asked = raw if isinstance(raw, int) and not isinstance(raw, bool) else None
    if asked is not None and asked not in SUPPORTED_DIMS:
        raise _too_wide(asked)
    alias = str(body.get("embedding_alias") or EMBED_ALIAS)
    return choose_model(store, tenant_id, alias, dimensions=asked)


def _in_use(collection: object) -> int:
    """The version of a collection's index that searches read. A re-index builds the next."""
    raw = collection.get("index_version") if isinstance(collection, dict) else None
    return int(raw or 1)


def _chunk_settings(source: object) -> dict[str, object]:
    """A collection's chunking as it is stored, with every key it has."""
    return {str(key): value for key, value in source.items()} if isinstance(source, dict) else {}


def _sizes(source: object) -> dict[str, object]:
    """The vector length a collection keeps in ``chunking``, the column that holds it."""
    if not isinstance(source, dict):
        return {}
    return {key: source[key] for key in ("dims", "request_dims") if source.get(key) is not None}


def _too_wide(dims: int) -> ArError:
    sizes = ", ".join(str(item) for item in sorted(SUPPORTED_DIMS))
    return ArError(
        ErrorCode.VALIDATION_FAILED,
        f"unsupported_embedding_dims: the embedding model returns vectors of {dims} numbers "
        f"and a collection holds vectors of {sizes}",
    )


def _optional_positive(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def _chunking(value: object) -> dict[str, object]:
    raw = value if isinstance(value, dict) else {}
    target = int(raw.get("target_tokens") or 512)
    overlap = int(raw.get("overlap_pct") or 12)
    if target < 128 or target > 2048 or overlap < 0 or overlap > 30:
        raise ValidationFailedError("chunking is outside the allowed range")
    from ar_domain.knowledge.index_text import chunking_with_text_version  # noqa: PLC0415

    body: dict[str, object] = {
        "target_tokens": target,
        "overlap_pct": overlap,
        "contextual": bool(raw.get("contextual") or False),
    }
    for key in ("repeated_block_share", "repeated_block_min_chars"):
        if key in raw:
            body[key] = raw[key]
    return chunking_with_text_version(body)


# The largest page of a document's text one read returns (spec 08 §6, knowledge.get_document).
DOCUMENT_PAGE_MAX = 20_000


def _joined(passages: list[str]) -> str:
    """Passages in order as one text, without the words each repeats from the one before.

    Chunking repeats the end of a passage at the start of the next (``overlap_pct``). The
    longest end of the text so far that the next passage starts with is dropped from it.
    """
    out = ""
    for passage in passages:
        piece = passage.strip()
        if not piece:
            continue
        if not out:
            out = piece
            continue
        tail = out[-len(piece) :]
        overlap = 0
        for size in range(min(len(tail), len(piece)), 0, -1):
            if piece.startswith(tail[-size:]):
                overlap = size
                break
        rest = piece[overlap:].lstrip()
        if rest:
            out = f"{out}\n{rest}" if overlap == 0 else f"{out} {rest}"
    return out
