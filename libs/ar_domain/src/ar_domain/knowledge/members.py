"""Add library documents, uploads, URLs and connections to a knowledge base.

Chunks keep the page and the section anchor. A document whose text has not
changed is left in place. Re-index replaces only that document's chunks.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from typing import TYPE_CHECKING

from ar_common.errors import NotFoundError, ValidationFailedError
from ar_common.ids import new_id
from ar_common.time import utcnow
from ar_domain.audit.memory import remember
from ar_domain.documents.chunk import retrieval_budget
from ar_domain.durable.tracking import keep
from ar_domain.knowledge.acl import collection_acl
from ar_domain.knowledge.boilerplate import block_settings, repeated_in_collection, without_repeated
from ar_domain.knowledge.book import KnowledgeBook
from ar_domain.knowledge.chunker import ChunkDraft, chunk_markdown, token_count
from ar_domain.knowledge.embedding import embed_for_collection
from ar_domain.knowledge.index_text import indexed_text
from ar_domain.knowledge.pipeline import _stats, stored_bytes
from ar_domain.knowledge.raw import keep_raw
from ar_domain.knowledge.store import active_index
from ar_domain.knowledge.store_types import DeleteFilter, IndexedChunk
from ar_domain.models.embedding import refresh_registry

if TYPE_CHECKING:
    from typing import Any

    from ar_domain.agents.access import Actor

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def _max_fetch() -> int:
    from ar_common.settings import get_settings  # noqa: PLC0415

    return int(get_settings().knowledge_fetch_max_bytes)


async def add_member(
    store: Any, actor: Actor, collection_id: uuid.UUID, body: dict[str, object]
) -> dict[str, object]:
    """Index one document into the collection. Unchanged text is not re-embedded."""
    await refresh_registry(store)
    book = KnowledgeBook(store)
    collection = book._managed(actor, collection_id)
    kind = str(body.get("kind") or "").strip().lower()
    force = bool(body.get("force"))
    if kind == "library":
        title, external_id, uri, passages = _from_library(store, actor, body)
    elif kind == "url":
        title, external_id, uri, passages = _from_url(store, body)
    elif kind == "connection":
        title, external_id, uri, passages = _from_connection(store, actor, body)
    elif kind in {"upload", "text"}:
        title, external_id, uri, passages = _from_text(body)
    else:
        raise ValidationFailedError("kind must be library, upload, url or connection")
    if not passages:
        raise ValidationFailedError("the document has no text to index")
    digest = hashlib.sha256("\n".join(item["text"] for item in passages).encode()).hexdigest()
    source = book._uploads(collection_id)
    existing = _find(store, collection_id, external_id)
    if (
        existing is not None
        and not force
        and existing.get("version_hash") == digest
        and existing.get("status") == "indexed"
    ):
        return {"document": book._document_view(existing), "result": "unchanged"}
    document = existing or _create_document(
        store, actor, collection, source, title=title, external_id=external_id, uri=uri
    )
    document["title"] = title
    document["uri"] = uri
    document["version_hash"] = digest
    document["status"] = "indexed"
    document["indexed_at"] = utcnow()
    document["error"] = None
    document["size_bytes"] = sum(len(item["text"]) for item in passages)
    document["summary"] = passages[0]["text"][:400]
    if kind in {"upload", "text"}:
        # Text that was typed or pasted has no other home: keep it, so it can be re-indexed.
        keep_raw(store, document, str(body.get("text") or "").encode(), mime_type="text/plain")
    _share, min_chars = block_settings(collection)
    repeated = repeated_in_collection(store, collection)
    cleaned: list[dict[str, str]] = []
    dropped = 0
    for item in passages:
        text, gone = without_repeated(str(item.get("text") or ""), repeated, min_chars=min_chars)
        dropped += gone
        if text.strip():
            cleaned.append({**item, "text": text})
    passages = cleaned
    document["repeated_blocks_dropped"] = dropped
    drafts = _drafts(passages)
    title = str(document.get("title") or "")
    vectors = embed_for_collection(
        store,
        collection,
        [indexed_text(title, list(item.heading_path), item.text) for item in drafts],
    )
    await _write_chunks(store, collection, document, drafts, vectors, passages=passages)
    _stats(store, collection)
    remember(
        store,
        tenant_id=actor.tenant_id,
        actor_id=actor.user_id,
        action="document.added",
        target_type="knowledge_document",
        target_id=document["id"],
        detail={"collection_id": str(collection_id), "kind": kind, "chunks": len(drafts)},
    )
    return {"document": book._document_view(document), "result": "indexed", "chunks": len(drafts)}


async def refresh_document(store: Any, actor: Actor, document_id: uuid.UUID) -> dict[str, object]:
    """Re-index one document from its library row, URL or connection."""
    book = KnowledgeBook(store)
    document, collection = book._document(actor, document_id, manage=True)
    external = str(document.get("external_id") or "")
    uri = str(document.get("uri") or "")
    if external.startswith("library:"):
        body: dict[str, object] = {
            "kind": "library",
            "library_document_id": external.split(":", 1)[1],
            "force": True,
        }
    elif external.startswith("connection:"):
        body = {
            "kind": "connection",
            "connection_id": external.split(":", 1)[1],
            "url": uri,
            "title": document.get("title"),
            "force": True,
        }
    elif uri.startswith("http://") or uri.startswith("https://"):
        body = {"kind": "url", "url": uri, "title": document.get("title"), "force": True}
    else:
        raw = stored_bytes(store, uuid.UUID(str(document["id"])))
        if not raw:
            raise ValidationFailedError("this document has no stored text to re-index")
        body = {
            "kind": "text",
            "text": raw.decode("utf-8", errors="replace"),
            "title": document.get("title"),
            "external_id": external or str(document["id"]),
            "force": True,
        }
    return await add_member(store, actor, uuid.UUID(str(collection["id"])), body)


def _max_hits() -> int:
    from ar_common.settings import get_settings  # noqa: PLC0415

    return int(get_settings().knowledge_search_max_hits)


# The most separate questions one message is searched as. Each is a search of its own.
_MAX_QUERIES = 20
_ITEM = re.compile(r"^\s*(?:[-*\u2022]|\(?\w{1,6}[.):])\s+\S")


def message_queries(text: str) -> list[str]:
    """The separate things a message asks, each of which is searched on its own.

    One search over a message of many questions returns the passages closest to the
    message as a whole, and a question on another subject gets none. A message whose
    lines are list items or questions is searched line by line; any other message is
    one query. Current practice is the same idea with a model writing the queries
    (multi-query retrieval with rank fusion); here the message's own lines are used.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    items = [line for line in lines if _ITEM.match(line) or line.endswith("?")]
    if len(items) < 2:
        return [text]
    return items[:_MAX_QUERIES]


def _fused(ranked: list[list[dict[str, object]]]) -> list[dict[str, object]]:
    """Take each query's best hit, then each query's second, and so on, without repeats."""
    merged: list[dict[str, object]] = []
    seen: set[str] = set()
    for rank in range(max((len(hits) for hits in ranked), default=0)):
        for hits in ranked:
            if rank >= len(hits):
                continue
            hit = hits[rank]
            key = str(hit.get("chunk_id") or id(hit))
            if key not in seen:
                seen.add(key)
                merged.append(hit)
    return merged


def _only_documents(
    hits: list[dict[str, object]], document_ids: list[uuid.UUID] | None
) -> list[dict[str, object]]:
    """Drop passages of any document the turn is not limited to. No limit keeps them all."""
    if not document_ids:
        return hits
    allowed = {str(item) for item in document_ids}
    return [hit for hit in hits if str(hit.get("document_id")) in allowed]


async def retrieve(
    store: Any,
    actor: Actor,
    collection_ids: list[uuid.UUID],
    query: str,
    *,
    top_k: int = 8,
    min_score: float | None = None,
    earlier: list[str] | None = None,
    candidate_k: int | None = None,
    max_passages_per_document: int | None = None,
    context_chars: int | None = None,
    plan: bool = False,
    planner_alias: str | None = None,
    whole_page_passages: int = 0,
    front_passages: int = 0,
    pinned_documents: list[str] | None = None,
    document_ids: list[uuid.UUID] | None = None,
) -> dict[str, object]:
    """Hybrid search trimmed to the prompt budget. The trace lists every chunk used.

    ``min_score`` drops chunks that do not clear it. Citations are only those chunks.
    When none do, ``answer`` says the library does not contain the answer.
    ``earlier`` is what the person said before in this conversation, each searched
    as well, so a follow-up finds what it refers to. A chosen passage from a document of
    at most ``whole_page_passages`` passages brings the rest of that document, and one from a
    longer document brings its first ``front_passages`` passages.
    ``pinned_documents`` are read whole with every question, after the search's passages.
    ``document_ids`` limits the search to those documents; a pinned document outside them
    is then left out, so a turn limited to some documents reads no other.
    """
    from ar_domain.knowledge.retrieval import diversify, max_per_document  # noqa: PLC0415
    from ar_domain.knowledge.searching import (  # noqa: PLC0415
        pinned_pages,
        search_async,
        whole_pages,
    )
    from ar_domain.knowledge.threshold import LIBRARY_MISS, clears  # noqa: PLC0415

    queries = message_queries(query)
    # A follow-up ("what got better for them?") names nothing to search for. What the
    # person said before does, so each earlier turn, newest first, is one more query;
    # fusion keeps the new message's own best passage first.
    prior = [item.strip() for item in earlier or [] if item.strip()]
    planned: list[str] | None = None
    if plan and planner_alias:
        from ar_domain.knowledge.planning import plan_search_queries  # noqa: PLC0415

        planned = await plan_search_queries(store, actor.tenant_id, planner_alias, query, prior)
    if planned:
        queries = planned
    else:
        for text in reversed(prior):
            if text not in queries:
                queries.append(text)
    ranked: list[list[dict[str, object]]] = []
    found: dict[str, object] = {}

    async def _one(item: str) -> dict[str, object]:
        return await search_async(
            store,
            actor,
            query=item,
            collection_ids=collection_ids,
            top_k=min(max(top_k, 1), _max_hits()),
            debug=True,
            min_score=min_score,
            candidate_k=candidate_k,
            max_passages_per_document=max_passages_per_document,
            document_ids=list(document_ids) if document_ids else None,
        )

    import asyncio  # noqa: PLC0415

    found_rows = await asyncio.gather(*(_one(item) for item in queries))
    for found in found_rows:
        raw_hits = found.get("hits")
        ranked.append(
            [hit for hit in raw_hits if isinstance(hit, dict)] if isinstance(raw_hits, list) else []
        )
    # Several queries may each bring a passage, so the count is bounded by the same
    # ceiling a single query has; the character budget below still applies.
    ceiling = _max_hits() if len(queries) > 1 else top_k
    fused = diversify(
        _fused(ranked),
        top_k=min(max(ceiling, 1), _max_hits()),
        per_document=max_per_document(max_passages_per_document),
    )
    hits = whole_pages(
        store,
        [hit for hit in fused if clears(hit, min_score)],
        most_passages=whole_page_passages,
        room=len(fused),
        front=front_passages,
    )
    hits = pinned_pages(store, actor, list(collection_ids), pinned_documents or [], hits)
    hits = _only_documents(hits, document_ids)
    budget = _context_budget(context_chars)
    kept: list[dict[str, object]] = []
    used = 0
    for hit in hits:
        text = str(hit.get("text") or hit.get("snippet") or "")
        if used and used + len(text) > budget:
            break
        used += len(text)
        kept.append(hit)
        if used >= budget:
            break
    model = ""
    if collection_ids:
        row = store.knowledge_collections.get(collection_ids[0])
        if isinstance(row, dict):
            model = str(row.get("embedding_model") or "")
    trace = {
        "query": query[:500],
        "queries": [item[:200] for item in queries] if len(queries) > 1 else [],
        "planned": bool(planned),
        "collection_ids": [str(item) for item in collection_ids],
        "embedding_model": model,
        "rerank_model": str(found.get("rerank_model") or ""),
        "budget_chars": budget,
        "used_chars": used,
        "min_score": min_score,
        "below_threshold": min_score is not None and not kept,
        "hits": [trace_hit(hit) for hit in kept],
    }
    body: dict[str, object] = {"hits": kept, "answerable": bool(kept), "trace": trace}
    if not kept:
        body["answer"] = LIBRARY_MISS
    return body


def _context_budget(context_chars: int | None) -> int:
    """Characters of passage text the model is given. The agent may set its own."""
    if isinstance(context_chars, int) and not isinstance(context_chars, bool) and context_chars > 0:
        return context_chars
    return retrieval_budget()


def trace_hit(hit: dict[str, object]) -> dict[str, object]:
    """One passage as a run records it: what a citation to it shows and links to."""
    return {
        "chunk_id": str(hit.get("chunk_id") or ""),
        "document_id": str(hit.get("document_id") or ""),
        "title": hit.get("title") or "",
        "anchor": hit.get("anchor") or "",
        "page": hit.get("page"),
        "heading": hit.get("heading") or "",
        "score": hit.get("rerank_score", hit.get("score")),
        "chars": len(str(hit.get("text") or hit.get("snippet") or "")),
        "snippet": str(hit.get("snippet") or "")[:500],
        "text": str(hit.get("text") or hit.get("snippet") or ""),
        "library_document_id": str(hit.get("library_document_id") or ""),
        # Where the passage was read from. A citation links there.
        "uri": str(hit.get("uri") or ""),
    }


def number_found(run: dict[str, object], hits: list[object]) -> list[int]:
    """The citation number of each passage a search found during the run.

    Knowledge passages are numbered once per run (spec 07 §Citations). A passage the run
    already holds keeps its number; a new one is added to the run's record and numbered
    after the last. The answer's citation cards are built from that record.
    """
    trace = run.get("retrieval")
    if not isinstance(trace, dict):
        trace = {"query": "", "hits": []}
        run["retrieval"] = trace
    held = trace.get("hits")
    if not isinstance(held, list):
        held = []
        trace["hits"] = held

    def key(row: dict[str, object]) -> tuple[str, str, str]:
        return (
            str(row.get("chunk_id") or ""),
            str(row.get("document_id") or ""),
            str(row.get("anchor") or ""),
        )

    known = {key(row): index for index, row in enumerate(held, start=1) if isinstance(row, dict)}
    numbers: list[int] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        row = trace_hit(hit)
        number = known.get(key(row))
        if number is None:
            held.append(row)
            number = len(held)
            known[key(row)] = number
        numbers.append(number)
    return numbers


def _from_library(
    store: Any, actor: Actor, body: dict[str, object]
) -> tuple[str, str, str, list[dict[str, str]]]:
    raw_id = body.get("library_document_id")
    try:
        document_id = uuid.UUID(str(raw_id))
    except ValueError as exc:
        raise ValidationFailedError("library_document_id is required") from exc
    row = store.library_documents.get(document_id)
    if not isinstance(row, dict) or row.get("tenant_id") != actor.tenant_id:
        raise NotFoundError()
    passages = _passage_rows(row.get("passages"), title=str(row.get("title") or "Document"))
    return (
        str(row.get("title") or "Document"),
        f"library:{document_id}",
        f"library://{document_id}",
        passages,
    )


def _from_url(store: Any, body: dict[str, object]) -> tuple[str, str, str, list[dict[str, str]]]:
    url = str(body.get("url") or "").strip()
    text = _fetch(store, url, headers=None)
    title, passages = _read_fetched(text, str(body.get("title") or ""), url)
    return title, f"url:{hashlib.sha256(url.encode()).hexdigest()[:16]}", url, passages


def _from_connection(
    store: Any, actor: Actor, body: dict[str, object]
) -> tuple[str, str, str, list[dict[str, str]]]:
    from ar_domain.tools.service_connections import ConnectionBook, _headers  # noqa: PLC0415

    raw_id = body.get("connection_id")
    try:
        connection_id = uuid.UUID(str(raw_id))
    except ValueError as exc:
        raise ValidationFailedError("connection_id is required") from exc
    row = ConnectionBook(store)._own(actor, connection_id)
    url = str(body.get("url") or row.get("probe_url") or "").strip()
    headers, secret = _headers(store, row)
    text = _fetch(store, url, headers=headers)
    if secret and secret in text:
        text = text.replace(secret, "[redacted]")
    named = str(body.get("title") or row.get("name") or "Connection")
    title, passages = _read_fetched(text, named, url)
    return title, f"connection:{connection_id}", url, passages


def _from_text(body: dict[str, object]) -> tuple[str, str, str, list[dict[str, str]]]:
    text = str(body.get("text") or "").strip()
    if not text:
        raise ValidationFailedError("text is required")
    title = str(body.get("title") or "Note")
    external = str(body.get("external_id") or "")
    if not external:
        external = f"text:{hashlib.sha256(text.encode()).hexdigest()[:16]}"
    return title, external, f"text://{external}", _plain(text, title)


def _fetch(store: Any, url: str, headers: dict[str, str] | None) -> str:
    from ar_domain.tools.http_tools import fetch_text, guard_public  # noqa: PLC0415

    problem = guard_public(url, allow=["*"], loopback=False)
    if problem:
        raise ValidationFailedError(problem)
    sender = getattr(store, "http_send", None)
    if callable(sender):
        sent = sender("GET", url, headers=headers or {}, timeout=30)
        if isinstance(sent, tuple):
            status, text = int(sent[0]), str(sent[1])
        else:
            status, text = fetch_text(store, "GET", url, headers=headers, timeout=30)
    else:
        status, text = fetch_text(store, "GET", url, headers=headers, timeout=30)
    if status >= 400:
        raise ValidationFailedError(f"the URL returned {status}")
    if len(text) > _max_fetch():
        text = text[: _max_fetch()]
    return text


def _read_fetched(text: str, title: str, url: str) -> tuple[str, list[dict[str, str]]]:
    """The title and passages of what an address returned.

    An HTML page is read by the same reader a crawled site uses, which keeps what the page
    says and leaves out its scripts, styles, menus and footer links. Stripping the tags
    kept the page's code and icons as text, and an added page was indexed as noise.
    """
    from ar_domain.knowledge.site import looks_like_html, page_title  # noqa: PLC0415

    if not looks_like_html(text):
        named = title or _title_from(text, url)
        return named, _plain(text, named)
    from ar_domain.documents.extract import ExtractError, extract_bytes  # noqa: PLC0415

    named = title or page_title(text) or url[:120]
    try:
        extracted = extract_bytes(text.encode(), filename="page.html", media_type="text/html")
    except ExtractError:
        return named, []
    rows = [
        {"text": p.text, "anchor": p.anchor, "heading": p.heading, "page": p.page}
        for p in extracted.passages
    ]
    return named, _passage_rows(rows, title=named)


def _plain(text: str, title: str) -> list[dict[str, str]]:
    # Lines are kept: a heading is a line of its own, and joining it to the text under it
    # leaves a document that is all heading and no passage.
    lines = [_SPACE.sub(" ", line).strip() for line in _TAG.sub(" ", text).splitlines()]
    cleaned = "\n".join(lines).strip()
    if not cleaned:
        return []
    markdown = cleaned if cleaned.startswith("#") else f"# {title}\n\n{cleaned}"
    drafts = chunk_markdown(markdown, target_tokens=256, overlap_pct=12)
    passages: list[dict[str, str]] = []
    for draft in drafts:
        anchor = f"p{draft.page_from or 1}-{draft.ordinal}"
        heading = " / ".join(draft.heading_path)
        passages.append(
            {
                "text": draft.text,
                "anchor": anchor,
                "heading": heading,
                "page": str(draft.page_from or 1),
            }
        )
    return passages


def _passage_rows(value: object, *, title: str) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    rows: list[dict[str, str]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        page = item.get("page")
        page_text = str(page if isinstance(page, int) else 1)
        rows.append(
            {
                "text": text,
                "anchor": str(item.get("anchor") or f"p{page_text}"),
                "heading": str(item.get("heading") or title),
                "page": page_text,
            }
        )
    return rows


def _drafts(passages: list[dict[str, str]]) -> list[ChunkDraft]:
    drafts: list[ChunkDraft] = []
    for ordinal, item in enumerate(passages):
        try:
            page = int(item.get("page") or "1")
        except ValueError:
            page = 1
        heading = [part for part in item.get("heading", "").split(" / ") if part]
        drafts.append(
            ChunkDraft(
                ordinal=ordinal,
                text=item["text"],
                heading_path=heading,
                page_from=page,
                page_to=page,
                token_count=token_count(item["text"]),
            )
        )
    return drafts


def _find(store: Any, collection_id: uuid.UUID, external_id: str) -> dict[str, object] | None:
    for row in store.knowledge_documents.values():
        if (
            isinstance(row, dict)
            and row.get("collection_id") == collection_id
            and row.get("external_id") == external_id
            and row.get("status") != "deleted"
        ):
            return row
    return None


def _create_document(
    store: Any,
    actor: Actor,
    collection: dict[str, object],
    source: dict[str, object],
    *,
    title: str,
    external_id: str,
    uri: str,
) -> dict[str, object]:
    document_id = new_id()
    principals = collection_acl(
        visibility=str(collection.get("visibility") or "tenant"),
        owner_team_id=None
        if collection.get("owner_team_id") is None
        else str(collection.get("owner_team_id")),
        created_by=str(collection.get("created_by") or actor.user_id),
    )
    if collection.get("acl_mode") == "source":
        principals = [f"user:{actor.user_id}", "tenant:*"]
    now = utcnow()
    row = {
        "id": document_id,
        "tenant_id": actor.tenant_id,
        "collection_id": collection["id"],
        "source_id": source["id"],
        "external_id": external_id,
        "uri": uri,
        "title": title,
        "mime_type": "text/plain",
        "version_hash": "",
        "size_bytes": 0,
        "classification": str(collection.get("classification") or "internal"),
        "acl_principals": principals,
        "acl_hash": hashlib.sha256("|".join(sorted(principals)).encode()).hexdigest(),
        "summary": "",
        "status": "pending",
        "error": None,
        "indexed_at": None,
        "created_at": now,
        "updated_at": now,
    }
    return keep(store.knowledge_documents, document_id, row)


async def _write_chunks(
    store: Any,
    collection: dict[str, object],
    document: dict[str, object],
    drafts: list[ChunkDraft],
    vectors: list[list[float]],
    *,
    passages: list[dict[str, str]],
) -> None:
    document_id = document["id"]
    stale = [
        key for key, row in store.document_chunks.items() if row.get("document_id") == document_id
    ]
    for key in stale:
        store.document_chunks.pop(key, None)
    raw_version = collection.get("index_version")
    version = raw_version if isinstance(raw_version, int) else 1
    indexed: list[IndexedChunk] = []
    for draft, vector, passage in zip(drafts, vectors, passages, strict=False):
        chunk_id = new_id()
        anchor = str(passage.get("anchor") or "")
        store.document_chunks[chunk_id] = {
            "id": chunk_id,
            "tenant_id": document["tenant_id"],
            "document_id": document_id,
            "ordinal": draft.ordinal,
            "text": draft.text,
            "context_prefix": f"anchor:{anchor}",
            "heading_path": list(draft.heading_path),
            "page_from": draft.page_from,
            "page_to": draft.page_to,
            "token_count": draft.token_count,
            "index_version": version,
            "created_at": utcnow(),
        }
        indexed.append(
            IndexedChunk(
                chunk_id=chunk_id,
                tenant_id=document["tenant_id"],
                collection_id=document["collection_id"],
                document_id=document_id,
                source_id=document["source_id"],
                index_version=version,
                dense=vector,
                lexical_text=indexed_text(
                    str(document.get("title") or ""), list(draft.heading_path), draft.text
                ),
                text_search_config=str(collection.get("text_search_config") or "simple"),
                acl=_principals(document.get("acl_principals")),
                classification=str(document.get("classification") or "internal"),
                title=str(document.get("title") or ""),
                modified_at=None,
            )
        )
    if getattr(store, "durable", False):
        from ar_domain.durable.flush import flush_store  # noqa: PLC0415

        await flush_store(store)
    index = active_index(store)
    name = str(collection.get("store_collection") or "")
    await index.delete(
        name,
        DeleteFilter(
            tenant_id=document["tenant_id"],
            document_id=document_id,
            index_version_ne=version,
        ),
    )
    await index.upsert(name, indexed)


def _principals(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _title_from(text: str, url: str) -> str:
    for line in text.splitlines():
        cleaned = line.strip().lstrip("#").strip()
        if cleaned:
            return cleaned[:120]
    return url[:120]
