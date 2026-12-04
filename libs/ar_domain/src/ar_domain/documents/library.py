"""Tenant document library.

Original bytes live in the object store under the row's key. The row keeps the
sha256 and the derived passages. Retrieval and citations point at those passages.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import TYPE_CHECKING

from sqlalchemy.exc import IntegrityError

from ar_common.errors import (
    ArError,
    ConflictError,
    ErrorCode,
    NotFoundError,
    PayloadTooLargeError,
    ValidationFailedError,
)
from ar_common.ids import new_id
from ar_common.settings import get_settings
from ar_common.time import utcnow
from ar_domain.documents.chunk import passage_dicts, retrieve, score
from ar_domain.documents.extract import Extracted, ExtractError
from ar_domain.documents.layout import parse_layout
from ar_domain.documents.model import ModelAsk
from ar_domain.documents.originals import read_original, store_original
from ar_domain.files.logic import scan_bytes

if TYPE_CHECKING:
    from typing import Any

    from ar_domain.agents.access import Actor


def max_document_bytes() -> int:
    """The configured upload cap. A larger file is refused with its size."""
    return int(get_settings().document_max_bytes)


def _holds_hash(files: object, document: dict[str, object], digest: str | set[str]) -> bool:
    """Whether this knowledge document is the named bytes.

    ``files`` is keyed by id. The document names one file, or carries the hash
    itself. Neither path walks the file table.
    """
    wanted = {digest} if isinstance(digest, str) else digest
    version = str(document.get("version_hash") or "")
    if version and version in wanted:
        return True
    file_id = document.get("raw_file_id")
    meta = files.get(file_id) if isinstance(files, dict) else None
    if not isinstance(meta, dict) or meta.get("deleted_at"):
        return False
    return str(meta.get("sha256") or "") in wanted


def _quality(extracted: Extracted) -> dict[str, object]:
    """The extract's own metadata plus the read-quality record."""
    from ar_domain.documents.quality import quality_record  # noqa: PLC0415

    pages = extracted.metadata.get("pagesOcr")
    record = quality_record(
        page_count=extracted.page_count,
        passages=list(extracted.passages),
        tables=list(extracted.tables),
        pages_ocr=pages if isinstance(pages, int) and not isinstance(pages, bool) else 0,
        engine=str(extracted.metadata.get("ocrEngine") or "none"),
    )
    return {**extracted.metadata, **record}


async def ingest_bytes(
    store: Any,
    actor: Actor,
    *,
    data: bytes,
    filename: str,
    media_type: str = "",
    source: str = "upload",
) -> dict[str, object]:
    """Store ``data`` once per tenant. A second upload of the same bytes returns the first."""
    library = DocumentLibrary(store)
    digest = hashlib.sha256(data).hexdigest()
    existing = library._by_hash(actor.tenant_id, digest)
    if existing is None:
        loaded = await _load_library_hash(store, actor.tenant_id, digest)
        if loaded is not None:
            _install_library_row(store, loaded)
            existing = library._by_hash(actor.tenant_id, digest)
    if existing is not None:
        if not existing.get("object_key"):
            existing["object_key"] = store_original(
                store,
                tenant_id=actor.tenant_id,
                document_id=_as_uuid(existing.get("id")) or new_id(),
                data=data,
                media_type=str(existing.get("media_type") or media_type),
            )
        view = library._view(existing)
        view["deduped"] = True
        return view
    from ar_domain.durable.intake import client_of, reads_here  # noqa: PLC0415

    if reads_here(store):
        # The ingest worker itself, or a store with no database: the file is read here.
        return library.ingest(
            actor, data=data, filename=filename, media_type=media_type, source=source
        )
    client = client_of(store)
    held = library._held(actor.tenant_id, digest)
    if held is not None:
        # The same bytes are already here and not read yet: being read now, or a reading
        # that failed. It is the same document either way, and it is read (again).
        return await _read_again(store, client, actor, held, data=data, media_type=media_type)
    return await _accept(
        store, actor, client, data=data, filename=filename, media_type=media_type, source=source
    )


async def _accept(
    store: Any,
    actor: Actor,
    client: Any,
    *,
    data: bytes,
    filename: str,
    media_type: str,
    source: str,
) -> dict[str, object]:
    """Store the bytes and the row, and ask the ingest worker to read them.

    The answer is the row as it stands, ``parsing``. Nothing here waits for the worker: a
    long file takes minutes, and a request held that long is cut off by a proxy in front.
    When the ask does not get through, the row is still saved and the sweep asks again.
    """
    from ar_domain.durable.flush import flush_store  # noqa: PLC0415
    from ar_domain.durable.intake import start_library_read  # noqa: PLC0415

    library = DocumentLibrary(store)
    staged = library.ingest(
        actor,
        data=data,
        filename=filename,
        media_type=media_type,
        source=source,
        defer_parse=True,
    )
    try:
        await flush_store(store)
    except IntegrityError as exc:
        # Another request stored the same bytes in the same instant and was first. This
        # one stored nothing. Sent again, it gets the document the first one made.
        raise ConflictError(
            "The same file is being stored by another request. Send it again in a moment."
        ) from exc
    await start_library_read(
        client, tenant_id=actor.tenant_id, document_id=staged.get("id"), filename=filename
    )
    return staged


async def _read_again(
    store: Any,
    client: Any,
    actor: Actor,
    row: dict[str, object],
    *,
    data: bytes,
    media_type: str,
) -> dict[str, object]:
    """Answer a re-send with the document that already holds these bytes."""
    from ar_domain.durable.flush import flush_store  # noqa: PLC0415
    from ar_domain.durable.intake import start_library_read  # noqa: PLC0415

    changed = False
    if not row.get("object_key"):
        row["object_key"] = store_original(
            store,
            tenant_id=actor.tenant_id,
            document_id=_as_uuid(row.get("id")) or new_id(),
            data=data,
            media_type=str(row.get("media_type") or media_type),
        )
        changed = True
    if row.get("status") != "parsing":
        row["status"] = "parsing"
        row["error_code"] = None
        row["error_message"] = None
        row["updated_at"] = utcnow()
        changed = True
    if changed:
        store.library_documents[row["id"]] = row
        await flush_store(store)
    await start_library_read(
        client,
        tenant_id=actor.tenant_id,
        document_id=row.get("id"),
        filename=str(row.get("filename") or ""),
    )
    view = DocumentLibrary(store)._view(row)
    view["deduped"] = True
    return view


async def _load_library_id(
    store: Any, tenant_id: uuid.UUID, document_id: str
) -> dict[str, object] | None:
    from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession  # noqa: PLC0415

    engine = getattr(store, "durable_engine", None)
    if not isinstance(engine, AsyncEngine):
        row = store.library_documents.get(_as_uuid(document_id))
        return row if isinstance(row, dict) else None
    from sqlalchemy import text  # noqa: PLC0415

    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        found = await session.execute(
            text("SELECT * FROM documents WHERE tenant_id = :tenant_id AND id = :id"),
            {"tenant_id": tenant_id, "id": document_id},
        )
        row = found.mappings().first()
    if row is None:
        return None
    from ar_domain.durable.m24 import library_view  # noqa: PLC0415

    return library_view({str(key): row[key] for key in row})


async def _load_library_hash(
    store: Any, tenant_id: uuid.UUID, digest: str
) -> dict[str, object] | None:
    """The durable row for this hash, when this process has a database and no copy yet."""
    from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession  # noqa: PLC0415

    engine = getattr(store, "durable_engine", None)
    if not isinstance(engine, AsyncEngine) or not digest:
        return None
    from sqlalchemy import text  # noqa: PLC0415

    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        found = await session.execute(
            text(
                "SELECT * FROM documents "
                "WHERE tenant_id = :tenant_id AND content_hash = :content_hash "
                "AND content_hash <> ''"
            ),
            {"tenant_id": tenant_id, "content_hash": digest},
        )
        row = found.mappings().first()
    if row is None:
        return None
    from ar_domain.durable.m24 import library_view  # noqa: PLC0415

    return library_view({str(key): row[key] for key in row})


def _install_library_row(store: Any, row: dict[str, object]) -> None:
    documents = getattr(store, "library_documents", None)
    if not isinstance(documents, dict):
        return
    was = getattr(store, "reloading", False)
    store.reloading = True
    try:
        documents[row["id"]] = row
    finally:
        store.reloading = was
    dirty = getattr(documents, "dirty", None)
    if isinstance(dirty, set):
        dirty.discard(row["id"])


class DocumentLibrary:
    """Ingest and read documents for one process. Postgres is updated on flush."""

    def __init__(self, store: Any, *, within: set[str] | None = None) -> None:
        self.store = store
        # The library documents a turn is limited to, by id. None means no limit.
        self._within = within
        self._ensure()

    @classmethod
    def for_run(cls, store: Any, run: dict[str, object] | None) -> DocumentLibrary:
        """The library as one run may read it: held to the documents its turn names."""
        return cls(store, within=turn_library_scope(store, run))

    def ingest(
        self,
        actor: Actor,
        *,
        data: bytes,
        filename: str,
        media_type: str = "",
        source: str = "upload",
        source_ref: str = "",
        ocr: Any = None,
        extracted: Extracted | None = None,
        defer_parse: bool = False,
        fetched: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Store ``data`` as a new library document, or return the one that already holds it.

        ``fetched`` is what was measured when the bytes came from an address (``source_ref``):
        it is kept on the document, and the document is linked to the copy of that address
        taken before it, so the versions of one address can be listed and read.
        """
        if source not in {"upload", "workspace", "connection"}:
            raise ValidationFailedError("source must be upload, workspace or connection")
        cap = max_document_bytes()
        if len(data) > cap:
            raise PayloadTooLargeError(f"The file is over the {cap // (1024 * 1024)} MB limit.")
        scanned = scan_bytes(
            data,
            scanner=str(getattr(self.store, "scanner", "none")),
            address=getattr(self.store, "clamav_address", None),
        )
        if scanned == "infected":
            self._audit(actor, "library_document.rejected", None, {"reason": "infected"}, "failure")
            raise ValidationFailedError("The file was rejected by the upload scanner.")
        if scanned == "error":
            self._audit(
                actor, "library_document.rejected", None, {"reason": "scan_error"}, "failure"
            )
            raise ArError(
                ErrorCode.UNAVAILABLE,
                "The malware scanner did not answer. The upload was rejected.",
            )
        digest = hashlib.sha256(data).hexdigest()
        existing = self._by_hash(actor.tenant_id, digest)
        if existing is not None:
            if not existing.get("object_key"):
                existing["object_key"] = store_original(
                    self.store,
                    tenant_id=actor.tenant_id,
                    document_id=_as_uuid(existing.get("id")) or new_id(),
                    data=data,
                    media_type=str(existing.get("media_type") or media_type),
                )
            if existing.get("source_ref") == source_ref:
                # The address was read again and holds the same bytes: note when, and the
                # validators it sent this time.
                _note_origin(existing, fetched, None)
            view = self._view(existing)
            view["deduped"] = True
            return view
        previous = self._latest_from(actor, source_ref) if fetched else None
        if defer_parse:
            extracted = Extracted(
                title=(filename or "upload")[: int(get_settings().document_create_max_title)],
                media_type=media_type or "application/octet-stream",
                page_count=0,
            )
        elif extracted is None:
            try:
                extracted = parse_layout(
                    data,
                    filename=filename or "upload",
                    media_type=media_type,
                    ocr=ocr,
                )
            except ExtractError as exc:
                self._audit(
                    actor,
                    "library_document.rejected",
                    None,
                    {"reason": exc.code, "filename": filename},
                    "failure",
                )
                raise _extract_error(exc) from exc
        elif not isinstance(extracted, Extracted):
            raise ValidationFailedError("The extraction could not be stored.")
        now = utcnow()
        document_id = new_id()
        title_cap = int(get_settings().document_create_max_title)
        ref_cap = int(get_settings().document_source_ref_chars)
        object_key = store_original(
            self.store,
            tenant_id=actor.tenant_id,
            document_id=document_id,
            data=data,
            media_type=extracted.media_type or media_type,
        )
        row = {
            "id": document_id,
            "tenant_id": actor.tenant_id,
            "owner_user_id": actor.user_id,
            "title": extracted.title[:title_cap],
            "filename": (filename or "upload")[:title_cap],
            "media_type": extracted.media_type,
            "source": source,
            "source_ref": source_ref[:ref_cap],
            "content_hash": digest,
            "object_key": object_key,
            "size_bytes": len(data),
            "status": "parsing" if defer_parse else "ready",
            "error_code": None,
            "error_message": None,
            "page_count": extracted.page_count,
            "metadata": _quality(extracted),
            "passages": passage_dicts(extracted.passages),
            "tables": [
                {
                    "anchor": table.anchor,
                    "page": table.page,
                    "caption": table.caption,
                    "csv": table.csv_text,
                }
                for table in extracted.tables
            ],
            "created_at": now,
            "updated_at": now,
        }
        _note_origin(row, fetched, previous)
        self.store.library_documents[document_id] = row
        self._audit(actor, "library_document.ingested", document_id, {"filename": row["filename"]})
        view = self._view(row)
        if previous is not None:
            view["previous"] = self._view(previous)
        return view

    def _latest_from(self, actor: Actor, source_ref: str) -> dict[str, object] | None:
        """The newest document this person can see that was read from ``source_ref``."""
        found = self.versions(actor, source_ref)
        return found[0] if found else None

    def versions(self, actor: Actor, source_ref: str) -> list[dict[str, object]]:
        """Every copy of one address this person can see, newest first."""
        if not source_ref:
            return []
        rows = [
            row
            for row in self._scoped(actor, "library", None)
            if row.get("source") == "connection"
            and row.get("source_ref") == source_ref
            and self._visible(actor, row)
        ]
        rows.sort(key=lambda item: _iso(item.get("created_at")), reverse=True)
        return rows

    def staged_bytes(self, actor: Actor, document_id: uuid.UUID) -> tuple[bytes, str, str]:
        """The stored bytes of a staged row, with the name and type to read them by."""
        row = self._own(actor, document_id)
        data = read_original(self.store, str(row.get("object_key") or ""))
        if data is None:
            raise NotFoundError()
        return data, str(row.get("filename") or "upload"), str(row.get("media_type") or "")

    def finish_parse(
        self,
        actor: Actor,
        document_id: uuid.UUID,
        *,
        reading: Extracted | ExtractError | None = None,
    ) -> dict[str, object]:
        """Fill a staged row from the layout parser. The original bytes are already stored.

        ``reading`` is the parser's answer when the file was read somewhere else (the
        ingest worker reads in a child process): the reading, or why there is none.
        """
        row = self._own(actor, document_id)
        try:
            if isinstance(reading, ExtractError):
                raise reading
            if reading is not None:
                extracted = reading
            else:
                data, filename, media_type = self.staged_bytes(actor, document_id)
                extracted = parse_layout(data, filename=filename, media_type=media_type)
        except ExtractError as exc:
            row["status"] = "failed"
            row["error_code"] = exc.code
            row["error_message"] = exc.message
            raise _extract_error(exc) from exc
        cap = int(get_settings().document_create_max_title)
        row["title"] = extracted.title[:cap]
        row["media_type"] = extracted.media_type or row.get("media_type")
        row["page_count"] = extracted.page_count
        row["metadata"] = _quality(extracted)
        row["passages"] = passage_dicts(extracted.passages)
        row["tables"] = [
            {
                "anchor": table.anchor,
                "page": table.page,
                "caption": table.caption,
                "csv": table.csv_text,
            }
            for table in extracted.tables
        ]
        row["status"] = "ready"
        row["error_code"] = None
        row["error_message"] = None
        row["updated_at"] = utcnow()
        from ar_domain.webhooks.delivery import dispatch_public_event  # noqa: PLC0415

        dispatch_public_event(
            self.store,
            row.get("tenant_id"),
            "document.ingested",
            {
                "document_id": str(document_id),
                "content_hash": str(row.get("content_hash") or ""),
                "status": "ready",
            },
        )
        return self._view(row)

    def list_items(
        self,
        actor: Actor,
        *,
        scope: str = "library",
        run: dict[str, object] | None = None,
        cursor: str = "",
        source_ref: str = "",
    ) -> dict[str, object]:
        """Documents in one scope. A later page is ``nextCursor``, never a silent cut.

        With ``source_ref`` the list is the copies of that one address, newest first.
        """
        if source_ref:
            rows = self.versions(actor, source_ref)
        else:
            rows = [row for row in self._scoped(actor, scope, run) if self._visible(actor, row)]
            rows.sort(key=lambda item: str(item.get("title") or ""))
        start = _cursor_index(cursor)
        cap = int(get_settings().document_search_hits)
        page = rows[start : start + cap]
        nxt = f"o:{start + cap}" if start + cap < len(rows) else ""
        return {
            "documents": [self._view(row) for row in page],
            "nextCursor": nxt,
            "total": len(rows),
        }

    def get(self, actor: Actor, document_id: uuid.UUID) -> dict[str, object]:
        return self._view(self._own(actor, document_id), detail=True)

    def passages(
        self, actor: Actor, document_id: uuid.UUID, *, page_from: int = 1, page_to: int = 0
    ) -> dict[str, object]:
        row = self._own(actor, document_id)
        pages = _rows(row.get("passages"))
        if page_to <= 0:
            page_count = row.get("page_count")
            count = (
                int(page_count)
                if isinstance(page_count, int) and not isinstance(page_count, bool)
                else 1
            )
            span = int(get_settings().document_heading_cap)
            page_to = page_from + span - 1 if count > span else count
        chosen = [item for item in pages if page_from <= int(str(item.get("page") or 1)) <= page_to]
        nxt = page_to + 1 if page_to < int(str(row.get("page_count") or page_to)) else 0
        return {
            "document_id": str(document_id),
            "passages": chosen,
            "nextPage": nxt or None,
        }

    def outline(
        self, actor: Actor, document_id: uuid.UUID, *, cursor: str = ""
    ) -> dict[str, object]:
        row = self._own(actor, document_id)
        items = _outline(row)
        start = _cursor_index(cursor)
        cap = int(get_settings().document_heading_cap)
        page = items[start : start + cap]
        nxt = f"o:{start + cap}" if start + cap < len(items) else ""
        return {
            "document_id": str(document_id),
            "outline": page,
            "nextCursor": nxt,
            "total": len(items),
        }

    def tables(
        self,
        actor: Actor,
        document_id: uuid.UUID,
        *,
        table: str = "",
        offset: int = 0,
        limit: int = 0,
    ) -> dict[str, object]:
        row = self._own(actor, document_id)
        tables = _rows(row.get("tables"))
        if table:
            tables = [
                item
                for item in tables
                if str(item.get("anchor") or "") == table or str(item.get("caption") or "") == table
            ]
        cap = limit if limit > 0 else int(get_settings().document_table_preview_rows)
        paged = [_page_table(item, offset, cap) for item in tables]
        return {"document_id": str(document_id), "tables": paged}

    def search(
        self,
        actor: Actor,
        query: str,
        *,
        document_ids: list[str] | None = None,
        file_ids: list[str] | None = None,
        collection_ids: list[str] | None = None,
        top_k: int = 0,
        run: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """One retrieval path: stored passages, scored by ``retrieve``, scoped by the caller."""
        settings = get_settings()
        limit = top_k if top_k > 0 else int(settings.document_search_top_k)
        snippet = int(settings.document_search_snippet_chars)
        wanted_docs = set(document_ids or [])
        wanted_files = set(file_ids or [])
        wanted_collections = list(collection_ids or [])
        if run is not None and not wanted_collections:
            from ar_domain.runs.request import asked  # noqa: PLC0415

            stored = asked(run, "collection_ids")
            if isinstance(stored, list):
                wanted_collections = [str(item) for item in stored]
        hits: list[dict[str, object]] = []
        indexed = self._indexed_hits(
            actor,
            query,
            document_ids=list(wanted_docs),
            collection_ids=wanted_collections,
            top_k=limit,
        )
        if indexed is not None:
            hits = indexed
        else:
            for row in self.store.library_documents.values():
                if not self._visible(actor, row) or not self._in_scope(
                    row, wanted_docs, wanted_files
                ):
                    continue
                passages = _rows(row.get("passages"))
                for passage in retrieve(passages, query):
                    text = str(passage.get("text") or "")
                    weight = score(query, text)
                    if weight <= 0 and query.lower() not in text.lower():
                        continue
                    if weight <= 0:
                        weight = 0.1
                    anchor = str(passage.get("anchor") or "")
                    hits.append(
                        {
                            "document_id": str(row.get("id")),
                            "title": row.get("title"),
                            "passage_id": anchor,
                            "anchor": anchor,
                            "page": passage.get("page"),
                            "heading": passage.get("heading"),
                            "snippet": text[:snippet],
                            "content_hash": row.get("content_hash"),
                            "score": round(weight, 2),
                        }
                    )
        hits.sort(key=lambda item: float(str(item.get("score") or 0)), reverse=True)
        page = hits[:limit]
        nxt = f"o:{limit}" if len(hits) > limit else ""
        return {"hits": page, "nextCursor": nxt, "total": len(hits)}

    def read(
        self,
        actor: Actor,
        document_id: uuid.UUID,
        *,
        page_from: int = 1,
        page_to: int = 0,
        anchor: str = "",
        heading: str = "",
        anchor_from: str = "",
        anchor_to: str = "",
        cursor: str = "",
        limit: int = 0,
    ) -> dict[str, object]:
        row = self._own(actor, document_id)
        pages = _rows(row.get("passages"))
        if anchor:
            known = [str(item.get("anchor") or "") for item in pages]
            pages = [item for item in pages if str(item.get("anchor") or "") == anchor]
            if not pages:
                raise ValidationFailedError(
                    f"This document has no anchor {anchor!r}. Its anchors run from "
                    f"{known[0]} to {known[-1]}. Read it without an anchor to see the whole text."
                    if known
                    else "This document has no stored text to read."
                )
        else:
            if heading:
                pages = [item for item in pages if str(item.get("heading") or "") == heading]
            if anchor_from:
                pages = [item for item in pages if str(item.get("anchor") or "") >= anchor_from]
            if anchor_to:
                pages = [item for item in pages if str(item.get("anchor") or "") <= anchor_to]
            if page_to > 0:
                pages = [
                    item
                    for item in pages
                    if page_from <= int(str(item.get("page") or 1)) <= page_to
                ]
        start = _cursor_index(cursor)
        pages = pages[start:]
        cap = limit if limit > 0 else int(get_settings().document_read_chars)
        body: list[str] = []
        used = 0
        shown: list[dict[str, object]] = []
        for item in pages:
            text = str(item.get("text") or "")
            if used and used + len(text) > cap:
                break
            shown.append(item)
            body.append(
                f"[{item.get('anchor')} p.{item.get('page')} {item.get('heading')}]\n{text}"
            )
            used += len(text)
            if used >= cap:
                break
        nxt = ""
        if shown and len(shown) < len(pages):
            nxt = f"o:{start + len(shown)}"
        return {
            "document_id": str(document_id),
            "title": row.get("title"),
            "passages": shown,
            "text": "\n\n".join(body),
            "nextCursor": nxt,
        }

    def finish_from_text(
        self,
        actor: Actor,
        document_id: uuid.UUID,
        text: str,
        metadata: dict[str, object],
    ) -> dict[str, object]:
        """Fill a staged row from text the ingest worker already read."""
        row = self._own(actor, document_id)
        row["title"] = (text.strip().splitlines() or ["Message"])[0][:200]
        row["page_count"] = 1
        current = row.get("metadata")
        body = dict(current) if isinstance(current, dict) else {}
        body.update(metadata)
        row["metadata"] = body
        row["passages"] = [{"anchor": "p1", "page": 1, "heading": "", "text": text}]
        row["tables"] = []
        row["status"] = "ready"
        row["error_code"] = None
        row["error_message"] = None
        row["updated_at"] = utcnow()
        from ar_domain.webhooks.delivery import dispatch_public_event  # noqa: PLC0415

        dispatch_public_event(
            self.store,
            row.get("tenant_id"),
            "document.ingested",
            {
                "document_id": str(document_id),
                "content_hash": str(row.get("content_hash") or ""),
                "status": "ready",
            },
        )
        return self._view(row)

    def extractions(self, actor: Actor, document_id: uuid.UUID) -> list[dict[str, object]]:
        """Every stored extraction of this document, oldest first."""
        self._own(actor, document_id)
        book = getattr(self.store, "document_extractions", {})
        if not isinstance(book, dict):
            return []
        rows = [
            item
            for item in book.values()
            if isinstance(item, dict) and item.get("document_id") == document_id
        ]
        rows.sort(key=lambda item: str(item.get("created_at") or ""))
        return [
            {
                "id": str(item.get("id")),
                "content_hash": item.get("content_hash"),
                "schema_hash": item.get("schema_hash"),
                "model_alias": item.get("model_alias"),
                "strategy": item.get("strategy"),
                "fields": item.get("fields"),
                "result": item.get("result"),
                "approval_id": None
                if item.get("approval_id") is None
                else str(item.get("approval_id")),
                "created_at": item.get("created_at"),
            }
            for item in rows
        ]

    def original(self, actor: Actor, document_id: uuid.UUID) -> bytes:
        """The stored original. A hash mismatch is a failure, not the derived text."""
        row = self._own(actor, document_id)
        data = read_original(self.store, str(row.get("object_key") or ""))
        if data is None:
            raise NotFoundError()
        if hashlib.sha256(data).hexdigest() != row.get("content_hash"):
            raise ValidationFailedError("The stored file does not match its content hash.")
        return data

    def extract(
        self,
        actor: Actor,
        document_id: uuid.UUID,
        schema: dict[str, object],
        *,
        alias: str = "",
        review: bool = False,
        run_id: uuid.UUID | None = None,
        agent_id: uuid.UUID | None = None,
    ) -> dict[str, object]:
        """Fill ``schema`` from the document. A missing model is an error."""
        if not schema:
            raise ValidationFailedError("extract needs a JSON Schema.")
        from ar_common.wrapping import wrap_untrusted  # noqa: PLC0415

        row = self._own(actor, document_id)
        passages = _rows(row.get("passages"))
        from ar_domain.documents.binding import context_window_for  # noqa: PLC0415
        from ar_domain.documents.evidence import (  # noqa: PLC0415
            choose_strategy,
            chunks_for,
            merge_interpretations,
            prompt_for,
            response_schema,
            schema_hash,
        )

        window = context_window_for(
            self.store, actor.tenant_id, {"model_alias": alias or "reasoning"}
        )
        text = "\n\n".join(str(item.get("text") or "") for item in passages)
        strategy = choose_strategy(text, window)
        ask = self._ask(actor, alias)
        shaped = response_schema(schema)
        groups = chunks_for(passages, window) or [passages]
        parts: list[dict[str, object]] = []
        for group in groups:
            evidence = "\n\n".join(
                f"[{item.get('anchor')} p.{item.get('page')}] {item.get('text')}" for item in group
            )
            raw = ask(
                prompt_for(schema),
                wrap_untrusted(source="document", content=evidence),
                shaped,
            )
            if not isinstance(raw, str) or not raw.strip():
                raise ArError(
                    ErrorCode.INVALID_STATE, "No model is configured, so nothing was extracted."
                )
            parts.append(_interpreted(ask, schema, group, evidence, raw, shaped))
        body = parts[0] if len(parts) == 1 else merge_interpretations(parts, schema, passages)
        body["document_id"] = str(document_id)
        body["strategy"] = strategy
        body["kind"] = "extract"
        body["schema_hash"] = schema_hash(schema)
        body["content_hash"] = str(row.get("content_hash") or "")
        self._store_extraction(actor, row, body, alias, run_id=run_id)
        if review or _extraction_review_enabled(self.store, actor.tenant_id):
            self._review_extraction(actor, row, schema, body, run_id=run_id, agent_id=agent_id)
        if not body.get("exceptions"):
            routed = route_target(self.store, actor, agent_id, body, run_id=run_id)
            if routed is not None:
                body["targetTool"] = routed.get("qualified_name")
                body["targetStatus"] = routed.get("status")
        return body

    def _store_extraction(
        self,
        actor: Actor,
        row: dict[str, object],
        body: dict[str, object],
        alias: str,
        *,
        run_id: uuid.UUID | None = None,
    ) -> None:
        from ar_common.ids import new_id  # noqa: PLC0415

        extraction_id = new_id()
        record = {
            "id": extraction_id,
            "tenant_id": actor.tenant_id,
            "document_id": row.get("id"),
            "content_hash": str(row.get("content_hash") or ""),
            "schema_hash": str(body.get("schema_hash") or ""),
            "model_alias": alias or "reasoning",
            "strategy": str(body.get("strategy") or ""),
            "fields": body.get("fields") or [],
            "result": body.get("result") or {},
            "corrections": [],
            "approval_id": None,
            "run_id": run_id,
            "status": "done",
            "created_at": utcnow(),
        }
        book = getattr(self.store, "document_extractions", None)
        if not isinstance(book, dict):
            self.store.document_extractions = {}
            book = self.store.document_extractions
        book[extraction_id] = record
        body["extraction_id"] = str(extraction_id)
        document_id = row.get("id")
        self._audit(
            actor,
            "extraction.recorded",
            document_id if isinstance(document_id, uuid.UUID) else None,
            {"extraction_id": str(extraction_id)},
        )
        from ar_domain.webhooks.delivery import dispatch_public_event  # noqa: PLC0415

        dispatch_public_event(
            self.store,
            actor.tenant_id,
            "extraction.completed",
            {
                "document_id": str(row.get("id") or ""),
                "extraction_id": str(extraction_id),
                "content_hash": record["content_hash"],
                "schema_hash": record["schema_hash"],
            },
        )

    def _review_extraction(
        self,
        actor: Actor,
        row: dict[str, object],
        schema: dict[str, object],
        body: dict[str, object],
        *,
        run_id: uuid.UUID | None = None,
        agent_id: uuid.UUID | None = None,
    ) -> None:
        exceptions = body.get("exceptions")
        meta = row.get("metadata")
        fallback = isinstance(meta, dict) and meta.get("parser") == "fallback"
        if not exceptions and not fallback:
            return
        if not isinstance(getattr(self.store, "approvals", None), dict):
            return
        from ar_domain.approvals.service import ApprovalBook  # noqa: PLC0415
        from ar_domain.tools.logic import call_args_hash  # noqa: PLC0415

        raw_arguments = body.get("result")
        arguments = raw_arguments if isinstance(raw_arguments, dict) else {}
        preview = {
            "title": "Review extracted fields",
            "summary": "Some fields need a person.",
            "schema": schema,
            "fields": body.get("fields") or [],
            "parser": meta.get("parser") if isinstance(meta, dict) else "",
            "parser_note": meta.get("parserNote") if isinstance(meta, dict) else "",
        }
        digest = call_args_hash("documents.review_extraction", arguments)
        call_id = _review_call(self.store, actor.tenant_id, run_id, digest)
        created = ApprovalBook(self.store).create_pending(
            tenant_id=actor.tenant_id,
            user_id=actor.user_id,
            run_id=run_id,
            agent_id=agent_id,
            tool_call_id=call_id,
            qualified_name="documents.review_extraction",
            risk_class="W2",
            args_hash=digest,
            arguments=arguments,
            requirement={
                "approvers": {
                    "mode": "group",
                    "groups": [_extraction_review_group(self.store, actor.tenant_id)],
                },
                "ttl_s": 86400,
            },
            reasons=["extraction_exception"],
            preview=preview,
        )
        body["approval_id"] = str(created.get("id") or "")
        book = getattr(self.store, "document_extractions", {})
        extraction_id = body.get("extraction_id")
        if isinstance(book, dict) and extraction_id:
            for item in book.values():
                if str(item.get("id")) == str(extraction_id):
                    item["approval_id"] = created.get("id")
                    item["run_id"] = run_id
                    item["status"] = "awaiting_approval"

    def edit(
        self,
        actor: Actor,
        document_id: uuid.UUID,
        changes: list[dict[str, object]],
        *,
        redline: bool = False,
    ) -> dict[str, object]:
        """Write a new file version. The stored passages of the original are not changed."""
        return self.edit_file(actor, document_id, changes, redline=redline)[0]

    def edit_file(
        self,
        actor: Actor,
        document_id: uuid.UUID,
        changes: list[dict[str, object]],
        *,
        redline: bool = False,
    ) -> tuple[dict[str, object], bytes]:
        """The new version as a library document, and the bytes of its file."""
        row = self._own(actor, document_id)
        if not changes:
            raise ValidationFailedError("edit needs at least one change.")
        from ar_domain.documents.create.redline import render_version  # noqa: PLC0415
        from ar_domain.documents.create.spec import MEDIA  # noqa: PLC0415

        data = render_version(_rows(row.get("passages")), changes, redline=redline)
        stem = str(row.get("filename") or "document")
        name = f"{stem.rsplit('.', 1)[0]}-v{stem.count('-v') + 2}.docx"
        created = self.ingest(actor, data=data, filename=name, media_type=MEDIA["docx"])
        stored = self.store.library_documents.get(_as_uuid(created.get("id")))
        if isinstance(stored, dict):
            meta = stored.get("metadata")
            body = dict(meta) if isinstance(meta, dict) else {}
            body["versionOf"] = str(document_id)
            stored["metadata"] = body
            created = self._view(stored, detail=True)
        self._audit(actor, "library_document.versioned", document_id, {"redline": redline})
        return created, data

    def diff(
        self,
        actor: Actor,
        left_id: uuid.UUID,
        right_id: uuid.UUID,
        *,
        limit: int = 0,
    ) -> dict[str, object]:
        """The sections that differ between two stored documents. No model is asked.

        Sections are paired by heading, then by the words they share. A pair whose text
        is the same is counted and not listed. Every quote is a stored passage.
        """
        from ar_domain.documents.align import align  # noqa: PLC0415

        left = self._own(actor, left_id)
        right = self._own(actor, right_id)
        counts = {"changed": 0, "added": 0, "removed": 0, "unchanged": 0}
        differing: list[dict[str, object]] = []
        for section in align(_rows(left.get("passages")), _rows(right.get("passages"))):
            status = str(section["status"])
            if status == "paired":
                same = _squeezed(section["leftQuote"]) == _squeezed(section["rightQuote"])
                status = "unchanged" if same else "changed"
            counts[status] += 1
            if status != "unchanged":
                differing.append({**section, "status": status})
        cap = limit if limit > 0 else int(get_settings().document_search_hits)
        quote = int(get_settings().document_diff_quote_chars)
        shown = [
            {
                **section,
                "leftQuote": str(section["leftQuote"])[:quote],
                "rightQuote": str(section["rightQuote"])[:quote],
            }
            for section in differing[:cap]
        ]
        return {
            "left": self._view(left),
            "right": self._view(right),
            "counts": counts,
            "sections": shown,
            "total": len(differing),
        }

    def rows_for_map(
        self,
        actor: Actor,
        run: dict[str, object],
        *,
        document_ids: list[str],
        file_ids: list[str],
        collection_ids: list[str],
    ) -> list[dict[str, object]]:
        """The documents a map reads: the call, else the turn, else the agent's files."""
        if document_ids or file_ids:
            return self._scoped_ids(actor, document_ids, file_ids)
        if collection_ids:
            return [
                row
                for row in self.store.library_documents.values()
                if self._visible(actor, row) and self._in_collections(row, collection_ids)
            ]
        turn = self._scoped(actor, "turn", run)
        return turn or self._scoped(actor, "conversation", run)

    def _scoped(
        self, actor: Actor, scope: str, run: dict[str, object] | None
    ) -> list[dict[str, object]]:
        rows = [
            row
            for row in self.store.library_documents.values()
            if isinstance(row, dict)
            and row.get("tenant_id") == actor.tenant_id
            and (self._within is None or str(row.get("id")) in self._within)
        ]
        if scope == "library":
            return rows
        file_ids = (
            _turn_file_ids(self.store, run)
            if scope == "turn"
            else _conversation_file_ids(self.store, run)
        )
        if scope == "turn":
            file_ids = file_ids | _agent_file_ids(self.store, run)
        return [row for row in rows if self._file_id_for(row) in {str(item) for item in file_ids}]

    def _scoped_ids(
        self, actor: Actor, document_ids: list[str], file_ids: list[str]
    ) -> list[dict[str, object]]:
        found: list[dict[str, object]] = []
        for row in self.store.library_documents.values():
            if not self._visible(actor, row):
                continue
            if str(row.get("id")) in document_ids or self._file_id_for(row) in file_ids:
                found.append(row)
        return found

    def _in_scope(self, row: dict[str, object], document_ids: set[str], file_ids: set[str]) -> bool:
        if not document_ids and not file_ids:
            return True
        return str(row.get("id")) in document_ids or self._file_id_for(row) in file_ids

    def _in_collections(self, row: dict[str, object], collection_ids: list[str]) -> bool:
        documents = getattr(self.store, "knowledge_documents", {})
        if not isinstance(documents, dict):
            return False
        digest = str(row.get("content_hash") or "")
        files = getattr(self.store, "files", {})
        for document in documents.values():
            if not isinstance(document, dict):
                continue
            if str(document.get("collection_id") or "") not in collection_ids:
                continue
            if _holds_hash(files, document, digest):
                return True
        return False

    def _ask(self, actor: Actor, alias: str) -> ModelAsk:
        return ModelAsk(self.store, actor.tenant_id, alias or "reasoning")

    def _own(self, actor: Actor, document_id: uuid.UUID) -> dict[str, object]:
        row = self.store.library_documents.get(document_id)
        if isinstance(row, dict) and self._visible(actor, row):
            return row
        # A chat attachment's id is a file id. The library row is the same bytes.
        matched = self._by_attached_file(actor, document_id)
        if matched is not None and self._visible(actor, matched):
            return matched
        raise NotFoundError()

    def _visible(self, actor: Actor, row: object) -> bool:
        """The owner, or a user of a published agent whose default files name this file."""
        if not isinstance(row, dict) or row.get("tenant_id") != actor.tenant_id:
            return False
        if self._within is not None and str(row.get("id")) not in self._within:
            return False
        if row.get("owner_user_id") == actor.user_id:
            return True
        return self._agent_granted(actor, row)

    def _agent_granted(self, actor: Actor, row: dict[str, object]) -> bool:
        """A file named on an agent in this tenant is readable by that agent's users.

        A row with no owner is not granted. The binding is the grant, not a missing owner.
        """
        if row.get("owner_user_id") is None:
            return False
        file_id = self._file_id_for(row)
        if not file_id:
            return False
        versions = getattr(self.store, "versions", {})
        if not isinstance(versions, dict):
            return False
        for version in versions.values():
            if not isinstance(version, dict) or version.get("tenant_id") != actor.tenant_id:
                continue
            definition = version.get("definition")
            if not isinstance(definition, dict):
                continue
            knowledge = definition.get("knowledge")
            if not isinstance(knowledge, dict):
                continue
            raw = knowledge.get("file_ids", knowledge.get("fileIds"))
            if isinstance(raw, list) and file_id in {str(item) for item in raw}:
                return True
        return False

    def _indexed_hits(
        self,
        actor: Actor,
        query: str,
        *,
        document_ids: list[str] | None = None,
        collection_ids: list[str] | None = None,
        top_k: int = 8,
    ) -> list[dict[str, object]] | None:
        """Index hits for the caller's documents, or None when nothing is indexed."""
        documents = getattr(self.store, "knowledge_documents", {})
        chunks = getattr(self.store, "document_chunks", {})
        if not isinstance(documents, dict) or not isinstance(chunks, dict) or not query.strip():
            return None
        visible = [
            row for row in self.store.library_documents.values() if self._visible(actor, row)
        ]
        hashes = {str(row.get("content_hash") or "") for row in visible if row.get("content_hash")}
        files = getattr(self.store, "files", {})
        file_ids = {
            document.get("raw_file_id")
            for document in documents.values()
            if isinstance(document, dict) and _holds_hash(files, document, hashes)
        }
        linked = [
            document
            for document in documents.values()
            if isinstance(document, dict)
            and document.get("tenant_id") == actor.tenant_id
            and document.get("status") != "deleted"
            and document.get("raw_file_id") in file_ids
        ]
        named_collections = {str(item) for item in collection_ids or []}
        named_documents = {str(item) for item in document_ids or []}
        if named_collections:
            linked = [
                document
                for document in linked
                if str(document.get("collection_id") or "") in named_collections
            ]
        if named_documents:
            linked = [
                document
                for document in linked
                if str(document.get("id") or "") in named_documents
                or str(document.get("library_document_id") or "") in named_documents
            ]
        named = [document.get("id") for document in linked]
        if not linked or not any(chunk.get("document_id") in named for chunk in chunks.values()):
            return None
        from ar_domain.knowledge.searching import search as search_index  # noqa: PLC0415
        from ar_domain.knowledge.threshold import retrieval_bar  # noqa: PLC0415

        collection_ids_found = list({document.get("collection_id") for document in linked})
        try:
            found = search_index(
                self.store,
                actor,
                query=query,
                collection_ids=[
                    item for item in collection_ids_found if isinstance(item, uuid.UUID)
                ],
                top_k=top_k,
                debug=False,
                min_score=retrieval_bar(self.store, actor.tenant_id, {}),
                document_ids=[item for item in named if isinstance(item, uuid.UUID)],
            )
        except ArError, ValueError, TypeError:
            return None
        hits = found.get("hits") if isinstance(found, dict) else None
        if not isinstance(hits, list):
            return []
        placed: list[dict[str, object]] = []
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            document_id, anchor = self._place(visible, hit)
            placed.append(
                {
                    "document_id": document_id,
                    "title": hit.get("title"),
                    "passage_id": anchor,
                    "anchor": anchor,
                    "page": hit.get("page"),
                    "heading": hit.get("heading"),
                    "snippet": str(hit.get("snippet") or "")[
                        : int(get_settings().document_search_snippet_chars)
                    ],
                    "score": hit.get("score"),
                }
            )
        return placed

    def _place(self, visible: list[dict[str, object]], hit: dict[str, object]) -> tuple[str, str]:
        """The library document and the passage an index hit belongs to.

        A document indexed as a member of a collection names both on its chunks. The same
        bytes ingested into a collection another way name neither: the hit carries the
        knowledge document's id and no anchor. A caller that follows the address, as
        research does, could then not open it. Such a hit is placed on the library document
        with the same bytes and on its passage closest to the hit's text.
        """
        named = str(hit.get("library_document_id") or "")
        anchor = str(hit.get("anchor") or "")
        row = next((item for item in visible if str(item.get("id")) == named), None)
        if row is None:
            row = self._same_bytes(visible, hit.get("document_id"))
        if row is None:
            return named or str(hit.get("document_id") or ""), anchor
        passages = _rows(row.get("passages"))
        if not anchor or all(str(item.get("anchor") or "") != anchor for item in passages):
            anchor = _closest_anchor(passages, str(hit.get("text") or hit.get("snippet") or ""))
        return str(row.get("id")), anchor

    def _same_bytes(
        self, visible: list[dict[str, object]], knowledge_document_id: object
    ) -> dict[str, object] | None:
        """The visible library document whose bytes this knowledge document holds."""
        documents = getattr(self.store, "knowledge_documents", {})
        document = documents.get(knowledge_document_id) if isinstance(documents, dict) else None
        if not isinstance(document, dict):
            return None
        files = getattr(self.store, "files", {})
        for row in visible:
            digest = str(row.get("content_hash") or "")
            if digest and _holds_hash(files, document, digest):
                return row
        return None

    def _by_attached_file(self, actor: Actor, file_id: uuid.UUID) -> dict[str, object] | None:
        files = getattr(self.store, "files", None)
        meta = files.get(file_id) if isinstance(files, dict) else None
        if not isinstance(meta, dict) or meta.get("tenant_id") != actor.tenant_id:
            return None
        digest = str(meta.get("sha256") or "")
        if not digest:
            return None
        return self._by_hash(actor.tenant_id, digest)

    def _by_hash(self, tenant_id: uuid.UUID, digest: str) -> dict[str, object] | None:
        for row in self.store.library_documents.values():
            if (
                isinstance(row, dict)
                and row.get("tenant_id") == tenant_id
                and row.get("content_hash") == digest
                and row.get("status") == "ready"
            ):
                return row
        return None

    def _held(self, tenant_id: uuid.UUID, digest: str) -> dict[str, object] | None:
        """The document with these bytes, whatever its state. ``_by_hash`` is the read one."""
        for row in self.store.library_documents.values():
            if (
                isinstance(row, dict)
                and row.get("tenant_id") == tenant_id
                and row.get("content_hash") == digest
            ):
                return row
        return None

    def _ensure(self) -> None:
        for name in (
            "library_documents",
            "document_checks",
            "document_comparisons",
            "document_rewrites",
            "rule_sets",
            "judgements",
        ):
            if not isinstance(getattr(self.store, name, None), dict):
                setattr(self.store, name, {})

    def _file_id_for(self, row: dict[str, object]) -> str:
        digest = str(row.get("content_hash") or "")
        files = getattr(self.store, "files", {})
        if not digest or not isinstance(files, dict):
            return ""
        for file_id, meta in files.items():
            if (
                isinstance(meta, dict)
                and meta.get("tenant_id") == row.get("tenant_id")
                and meta.get("sha256") == digest
                and not meta.get("deleted_at")
            ):
                return str(file_id)
        return ""

    def _view(self, row: dict[str, object], *, detail: bool = False) -> dict[str, object]:
        passages = _rows(row.get("passages"))
        preview = "\n".join(str(item.get("text") or "") for item in passages[:2])[:800]
        body = {
            "id": str(row.get("id")),
            "title": row.get("title"),
            "filename": row.get("filename"),
            "media_type": row.get("media_type"),
            "source": row.get("source"),
            "source_ref": row.get("source_ref"),
            "content_hash": row.get("content_hash"),
            "object_key": row.get("object_key") or "",
            "size_bytes": row.get("size_bytes"),
            "status": row.get("status"),
            # Why a document is ``failed``, for whoever sent it. Empty otherwise.
            "error_code": row.get("error_code") or "",
            "error_message": row.get("error_message") or "",
            "page_count": row.get("page_count"),
            "created_at": _iso(row.get("created_at")),
            "deduped": False,
            "file_id": self._file_id_for(row),
            "metadata": row.get("metadata") if isinstance(row.get("metadata"), dict) else {},
        }
        if detail:
            body["outline"] = _outline(row)
            body["preview"] = preview
            body["table_count"] = len(_rows(row.get("tables")))
        return body

    def _audit(
        self,
        actor: Actor,
        action: str,
        target_id: uuid.UUID | None,
        detail: dict[str, object],
        outcome: str = "success",
    ) -> None:
        log = getattr(self.store, "audit_log", None)
        if not isinstance(log, list):
            return
        log.append(
            {
                "tenant_id": str(actor.tenant_id),
                "actor_id": str(actor.user_id),
                "action": action,
                "target_type": "library_document",
                "target_id": "" if target_id is None else str(target_id),
                "detail": detail,
                "outcome": outcome,
                "at": utcnow().isoformat(),
            }
        )


def _extract_error(exc: ExtractError) -> ArError:
    if exc.code == "unsupported":
        return ArError(ErrorCode.UNSUPPORTED_MEDIA_TYPE, exc.message)
    if exc.code == "too_many_pages":
        return PayloadTooLargeError(exc.message)
    return ValidationFailedError(exc.message)


def _note_origin(
    row: dict[str, object],
    fetched: dict[str, object] | None,
    previous: dict[str, object] | None,
) -> None:
    """Keep what was measured when the bytes were fetched, and which copy came before."""
    noted = _mapping(row.get("metadata"))
    if fetched:
        noted["fetched"] = fetched
    if previous is not None:
        noted["versionOf"] = str(previous["id"])
    if fetched or previous is not None:
        row["metadata"] = noted


def _squeezed(value: object) -> str:
    """Text with its runs of white space made one space, so a reflow is not a change."""
    return " ".join(str(value or "").split())


def _mapping(value: object) -> dict[str, object]:
    return dict(value) if isinstance(value, dict) else {}


def _as_uuid(value: object) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    if not isinstance(value, str) or not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _closest_anchor(passages: list[dict[str, object]], text: str) -> str:
    """The anchor of the passage that shares the most words with ``text``."""
    wanted = set(text.lower().split())
    best, best_shared = "", 0
    for passage in passages:
        shared = len(wanted & set(str(passage.get("text") or "").lower().split()))
        if shared > best_shared:
            best, best_shared = str(passage.get("anchor") or ""), shared
    return best


def _rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [dict(item) for item in value if isinstance(item, dict)]


def _outline(row: dict[str, object]) -> list[dict[str, object]]:
    """Headings with their level, page span and tokens. One entry per heading."""
    from ar_domain.documents.strategy import estimate_tokens  # noqa: PLC0415

    grouped: dict[str, dict[str, object]] = {}
    order: list[str] = []
    for passage in _rows(row.get("passages")):
        heading = str(passage.get("heading") or "")
        if heading not in grouped:
            order.append(heading)
            grouped[heading] = {
                "anchor": str(passage.get("anchor") or ""),
                "heading": heading,
                "level": passage.get("level") or 1,
                "pageFrom": passage.get("page"),
                "pageTo": passage.get("page"),
                "tokens": 0,
            }
        item = grouped[heading]
        page = passage.get("page")
        if isinstance(page, int) and not isinstance(page, bool):
            start = item.get("pageFrom")
            end = item.get("pageTo")
            if not isinstance(start, int) or page < start:
                item["pageFrom"] = page
            if not isinstance(end, int) or page > end:
                item["pageTo"] = page
        current = item.get("tokens")
        counted = current if isinstance(current, int) and not isinstance(current, bool) else 0
        item["tokens"] = counted + estimate_tokens(str(passage.get("text") or ""))
    return [grouped[name] for name in order]


def _page_table(table: dict[str, object], offset: int, limit: int) -> dict[str, object]:
    text = str(table.get("csv") or table.get("csv_text") or "")
    rows = [line for line in text.splitlines() if line.strip()]
    start = max(0, offset)
    window = rows[start : start + limit]
    nxt = start + limit if start + limit < len(rows) else None
    body = dict(table)
    body["rows"] = window
    body["rowCount"] = len(rows)
    body["nextOffset"] = nxt
    return body


def _cursor_index(cursor: str) -> int:
    if cursor.startswith("o:"):
        try:
            return max(0, int(cursor[2:]))
        except ValueError:
            return 0
    return 0


def turn_library_scope(store: Any, run: dict[str, object] | None) -> set[str] | None:
    """The library documents a run may read when its turn names ``documentIds``.

    A turn limited to some knowledge documents reads those and no others, whichever tool
    the agent reaches for: the same bytes are also a library document, and the document
    tools would otherwise read every one the caller owns. The limit covers the library
    documents holding those bytes, and the files the turn itself attached. None when the
    turn names no documents.
    """
    from ar_domain.documents.binding import scoped_documents  # noqa: PLC0415

    scope = scoped_documents(store, run)
    if not scope:
        return None
    knowledge = getattr(store, "knowledge_documents", {})
    files = getattr(store, "files", {})
    named = [knowledge.get(item) for item in scope] if isinstance(knowledge, dict) else []
    turn_files = _turn_file_ids(store, run)
    allowed: set[str] = set()
    library = getattr(store, "library_documents", {})
    for row in library.values() if isinstance(library, dict) else []:
        if not isinstance(row, dict):
            continue
        digest = str(row.get("content_hash") or "")
        if digest and any(
            isinstance(doc, dict) and _holds_hash(files, doc, digest) for doc in named
        ):
            allowed.add(str(row.get("id")))
            continue
        meta_ids = {
            str(key)
            for key, meta in (files.items() if isinstance(files, dict) else [])
            if isinstance(meta, dict) and digest and str(meta.get("sha256") or "") == digest
        }
        if meta_ids & turn_files:
            allowed.add(str(row.get("id")))
    return allowed


def _turn_file_ids(store: Any, run: dict[str, object] | None) -> set[str]:
    if not isinstance(run, dict):
        return set()
    from ar_domain.runs.request import asked  # noqa: PLC0415

    found: set[str] = set()
    stored = asked(run, "file_ids")
    if isinstance(stored, list):
        found.update(str(item) for item in stored)
    messages = getattr(store, "messages", {})
    message = messages.get(run.get("input_message_id")) if isinstance(messages, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "file" and part.get("file_id"):
                found.add(str(part.get("file_id")))
    return found


def _conversation_file_ids(store: Any, run: dict[str, object] | None) -> set[str]:
    if not isinstance(run, dict):
        return set()
    from ar_domain.files.attachments import conversation_attachments  # noqa: PLC0415

    return {
        str(item.file_id) for item in conversation_attachments(store, run.get("conversation_id"))
    }


def _agent_file_ids(store: Any, run: dict[str, object] | None) -> set[str]:
    if not isinstance(run, dict):
        return set()
    versions = getattr(store, "versions", {})
    version = versions.get(run.get("agent_version_id")) if isinstance(versions, dict) else None
    definition = version.get("definition") if isinstance(version, dict) else None
    knowledge = definition.get("knowledge") if isinstance(definition, dict) else None
    raw = (
        knowledge.get("file_ids", knowledge.get("fileIds")) if isinstance(knowledge, dict) else None
    )
    if not isinstance(raw, list):
        return set()
    return {str(item) for item in raw}


def _rewrite_view(row: dict[str, object]) -> dict[str, object]:
    return {
        "kind": "rewrite",
        "id": str(row.get("id")),
        "document_id": str(row.get("document_id")),
        "anchor": row.get("anchor"),
        "instruction": row.get("instruction"),
        "status": row.get("status"),
        "hunks": _rows(row.get("hunks")),
        "original": row.get("original"),
        "proposed": row.get("proposed"),
    }


def _iso(value: object) -> str:
    if value is None:
        return ""
    return str(value)


def _document_settings(store: Any, tenant_id: object) -> dict[str, object]:
    settings = getattr(store, "tenant_settings", {})
    row = settings.get(tenant_id) if isinstance(settings, dict) else None
    documents = row.get("documents") if isinstance(row, dict) else None
    return documents if isinstance(documents, dict) else {}


def _review_call(
    store: Any, tenant_id: uuid.UUID, run_id: uuid.UUID | None, digest: str
) -> uuid.UUID | None:
    """A tool call the approval can point at. Without a run the approval is still stored."""
    if not isinstance(run_id, uuid.UUID):
        return None
    from ar_common.ids import new_id  # noqa: PLC0415
    from ar_common.time import utcnow  # noqa: PLC0415

    call_id = new_id()
    calls = getattr(store, "tool_calls", None)
    if not isinstance(calls, dict):
        calls = {}
        store.tool_calls = calls
    calls[call_id] = {
        "id": call_id,
        "tenant_id": tenant_id,
        "run_id": run_id,
        "qualified_name": "documents.review_extraction",
        "args_hash": digest,
        "status": "awaiting_approval",
        "idempotency_key": f"{run_id}:{call_id}",
        "created_at": utcnow(),
    }
    return call_id


def _extraction_review_enabled(store: Any, tenant_id: object) -> bool:
    return _document_settings(store, tenant_id).get("extractionReview") is True


def _extraction_review_group(store: Any, tenant_id: object) -> str:
    group = _document_settings(store, tenant_id).get("extractionReviewGroup")
    if isinstance(group, str) and group.strip():
        return group.strip()
    return "approvers"


def retarget_extraction(store: Any, old_id: object, new_id: object) -> None:
    """An edited review replaces the approval the extraction points at."""
    book = getattr(store, "document_extractions", {})
    if not isinstance(book, dict):
        return
    for item in book.values():
        if isinstance(item, dict) and item.get("approval_id") == old_id:
            item["approval_id"] = new_id


def route_target(
    store: Any,
    actor: Any,
    agent_id: uuid.UUID | None,
    body: dict[str, object],
    *,
    run_id: uuid.UUID | None = None,
) -> dict[str, object] | None:
    """Send a finished extraction to the tool named in the agent's settings."""
    if agent_id is None:
        return None
    document = _agent_settings(store, actor.tenant_id, agent_id)
    named = document.get("targetTool") if isinstance(document, dict) else None
    if not isinstance(named, str) or not named.strip():
        return None
    from ar_domain.config_docs.book import registered_tool  # noqa: PLC0415
    from ar_domain.tools.pipeline import ToolPipeline  # noqa: PLC0415

    version = registered_tool(store, named.strip())
    if version is None:
        raise ValidationFailedError(f"{named} is not a registered tool")
    result = body.get("result")
    arguments = result if isinstance(result, dict) else {}
    outcome = ToolPipeline(store).execute(
        {
            "tenant_id": actor.tenant_id,
            "user_id": actor.user_id,
            "run_id": run_id,
            "agent_id": agent_id,
            "tool_version_id": version.get("id"),
            "arguments": arguments,
            "model_call_id": "extract-target",
        }
    )
    outcome["qualified_name"] = named.strip()
    return outcome


def _agent_settings(store: Any, tenant_id: uuid.UUID, agent_id: uuid.UUID) -> dict[str, object]:
    from ar_common.errors import NotFoundError  # noqa: PLC0415
    from ar_domain.config_docs.book import SettingsBook  # noqa: PLC0415

    agents = getattr(store, "agents", {})
    agent = agents.get(agent_id) if isinstance(agents, dict) else None
    slug = str(agent.get("slug") or "") if isinstance(agent, dict) else ""
    book = SettingsBook(store)
    for resource_id in (slug, str(agent_id)):
        if not resource_id:
            continue
        try:
            found = book.latest(tenant_id, "agent", resource_id)
        except NotFoundError:
            continue
        document = found.get("document")
        if isinstance(document, dict):
            return document
    return {}


def _interpreted(  # noqa: PLR0917
    ask: Any,
    schema: dict[str, object],
    group: list[dict[str, object]],
    evidence: str,
    raw: str,
    response: dict[str, object] | None = None,
) -> dict[str, object]:
    """Parse one answer. A bad answer is sent back once, then the error is the result."""
    from ar_common.wrapping import wrap_untrusted  # noqa: PLC0415
    from ar_domain.documents.evidence import interpret, prompt_for  # noqa: PLC0415

    try:
        return interpret(raw, schema, group)
    except ArError as first:
        repair = (
            prompt_for(schema)
            + "\nThe previous answer could not be read ("
            + str(first.detail or first)
            + "). Return only the JSON object."
        )
        again = ask(repair, wrap_untrusted(source="document", content=evidence), response)
        if not isinstance(again, str) or not again.strip():
            raise ArError(ErrorCode.INVALID_STATE, "The extraction was not JSON.") from first
        try:
            return interpret(again, schema, group)
        except ArError as second:
            raise ArError(
                ErrorCode.INVALID_STATE,
                "The extraction was not JSON.",
            ) from second


def note_extraction_decision(store: Any, approval: dict[str, object]) -> None:
    """Write the approved values and their diff onto the extraction, then audit it."""
    if str(approval.get("qualified_name") or "") != "documents.review_extraction":
        return
    _settle_extraction(store, approval)
    if approval.get("status") != "approved":
        return
    book = getattr(store, "document_extractions", {})
    if not isinstance(book, dict):
        return
    record = next(
        (
            item
            for item in book.values()
            if isinstance(item, dict) and item.get("approval_id") == approval.get("id")
        ),
        None,
    )
    if not isinstance(record, dict):
        return
    raw_values = approval.get("arguments")
    values = raw_values if isinstance(raw_values, dict) else {}
    raw_before = record.get("result")
    before = raw_before if isinstance(raw_before, dict) else {}
    diff = [
        {"path": key, "before": before.get(key), "after": values.get(key)}
        for key in sorted(set(before) | set(values))
        if before.get(key) != values.get(key)
    ]
    record["result"] = values
    corrections = record.get("corrections")
    if not isinstance(corrections, list):
        corrections = []
        record["corrections"] = corrections
    corrections.append({"diff": diff, "values": values})
    from ar_domain.audit.memory import remember  # noqa: PLC0415

    remember(
        store,
        tenant_id=approval.get("tenant_id"),
        actor_id=approval.get("decided_by") or "system",
        action="extraction.corrected",
        target_type="document_extraction",
        target_id=record.get("id"),
        detail={"diff": diff},
    )


def _settle_extraction(store: Any, approval: dict[str, object]) -> None:
    """Move the extraction and its review call off awaiting_approval."""
    decision = str(approval.get("status") or "")
    done = decision == "approved"
    book = getattr(store, "document_extractions", {})
    if isinstance(book, dict):
        for item in book.values():
            if isinstance(item, dict) and item.get("approval_id") == approval.get("id"):
                item["status"] = "done" if done else decision or "failed"
    calls = getattr(store, "tool_calls", {})
    call_id = approval.get("tool_call_id")
    call = calls.get(call_id) if isinstance(calls, dict) else None
    if isinstance(call, dict) and call.get("status") == "awaiting_approval":
        call["status"] = "succeeded" if done else "failed"
