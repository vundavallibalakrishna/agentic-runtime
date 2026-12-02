"""Playground and tool search. Spec: docs/03-specs/10-knowledge.md §6.4."""

import asyncio
import time
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any

from ar_domain.knowledge.access import (
    can_read_document,
    can_see,
    clearance,
    principals,
    readable_classes,
)
from ar_domain.knowledge.dates import hit_dates
from ar_domain.knowledge.embedding import (
    collection_dims,
    embedder_for_collection,
    refuse_embedding_mismatch,
)
from ar_domain.knowledge.fetchers import current_acl, map_item_acl
from ar_domain.knowledge.metrics import SEARCH_HITS, SEARCH_SECONDS, UNANSWERABLE
from ar_domain.knowledge.retrieval import (
    answerable,
    apply_rerank,
    diversify,
    max_per_document,
)
from ar_domain.knowledge.retrieval import (
    candidate_k as candidate_pool,
)
from ar_domain.knowledge.store import StoreUnavailable, active_index
from ar_domain.knowledge.store_types import HybridQuery, SearchTarget
from ar_domain.knowledge.syncutil import run_sync
from ar_domain.knowledge.threshold import clears, retrieval_bar
from ar_domain.models.embedding import refresh_registry, rerank_model

if TYPE_CHECKING:
    import uuid


def search(
    store: Any,
    actor: Any,
    *,
    query: str,
    collection_ids: list[uuid.UUID],
    top_k: int,
    debug: bool,
    min_score: float | None = None,
    document_ids: list[uuid.UUID] | None = None,
    candidate_k: int | None = None,
    max_passages_per_document: int | None = None,
) -> dict[str, object]:
    """Sync wrapper for callers that are not already on the request loop."""
    return run_sync(
        search_async(
            store,
            actor,
            query=query,
            collection_ids=collection_ids,
            top_k=top_k,
            debug=debug,
            min_score=min_score,
            document_ids=document_ids,
            candidate_k=candidate_k,
            max_passages_per_document=max_passages_per_document,
        )
    )


async def search_async(
    store: Any,
    actor: Any,
    *,
    query: str,
    collection_ids: list[uuid.UUID],
    top_k: int,
    debug: bool,
    min_score: float | None = None,
    document_ids: list[uuid.UUID] | None = None,
    candidate_k: int | None = None,
    max_passages_per_document: int | None = None,
) -> dict[str, object]:
    """Hybrid search filtered by the caller's principals. Managers are not exempt."""
    clock = _Stages()
    await refresh_registry(store)
    from ar_domain.durable.hydrate import refresh_knowledge  # noqa: PLC0415

    # What another process indexed since this one last looked is found by this search.
    await refresh_knowledge(store, actor.tenant_id)
    clock.lap("refresh")
    started = time.perf_counter()
    targets, collections = _targets(store, actor, collection_ids)
    if not targets:
        return {"hits": [], "answerable": False}
    from ar_domain.knowledge.index_text import queue_stale_reindex  # noqa: PLC0415

    await queue_stale_reindex(store, collections)
    refuse_embedding_mismatch(store, collections)
    index = active_index(store)
    fused: list[Any] = []
    named = tuple(document_ids or ())
    bar = min_score if min_score is not None else retrieval_bar(store, actor.tenant_id, {})
    pool = max(top_k, candidate_pool(candidate_k))
    share = max_per_document(max_passages_per_document)
    # A question is embedded once for each model that indexed a searched collection.
    for group in _by_model(targets, collections):
        clock.lap("prepare")
        # The provider call waits on a worker thread, so the loop serves other turns.
        dense = (await asyncio.to_thread(embedder_for_collection(store, group[0][1]), [query]))[0]
        clock.lap("embed")
        hybrid = HybridQuery(
            tenant_id=actor.tenant_id,
            text=query,
            dense=dense,
            targets=[target for target, _row in group],
            principals=principals(store, actor),
            allowed_classifications=readable_classes(store, actor),
            dense_k=pool,
            lexical_k=pool,
            fused_k=pool,
            document_ids=named,
        )
        try:
            fused.extend(await index.search(hybrid))
        except StoreUnavailable as exc:
            raise StoreUnavailable("retrieval_unavailable") from exc
        clock.lap("store")
    hits = [_hit(store, row) for row in fused]
    reranker = rerank_model(store, actor.tenant_id)
    reranked, rerank_ms, warning, scored = await asyncio.to_thread(
        partial(apply_rerank, query, hits, top_k=pool, min_score=bar, target=reranker, window=pool)
    )
    clock.lap("rerank")
    if bar is not None and not scored:
        reranked = [hit for hit in reranked if clears(hit, bar)]
    verified = diversify(
        _late(store, actor, reranked, collections), top_k=top_k, per_document=share
    )
    clock.lap("verify")
    timings = clock.done()
    # Scored passages answer the question when one clears the bar. Unscored ones are the
    # closest the search found, and whoever reads them decides.
    ok = answerable(verified) if scored else bool(verified)
    if not ok:
        UNANSWERABLE.inc()
    SEARCH_HITS.observe(len(verified))
    body: dict[str, object] = {
        "hits": verified,
        "answerable": ok,
        "embedding_model": str(collections[0].get("embedding_model") or ""),
        "rerank_model": reranker.name if reranker is not None else "",
        "scored": scored,
        # How long each stage took, so a slow search says which stage was slow.
        "timings_ms": timings,
    }
    if warning:
        body["warning"] = warning
    if debug:
        body["debug"] = {
            "backend": "memory",
            "dense": [str(row.chunk_id) for row in fused if row.dense_rank],
            "lexical": [str(row.chunk_id) for row in fused if row.lexical_rank],
            "fused": [str(row.chunk_id) for row in fused],
            "store_ms": 0,
            "rerank_ms": rerank_ms,
            "total_ms": (time.perf_counter() - started) * 1000,
            "clearance": clearance(store, actor),
        }
    return body


class _Stages:
    """Times the stages of one search. Each stage is also a ``ar_knowledge_search_seconds``
    sample, and the whole set is logged once, with no query or passage text."""

    def __init__(self) -> None:
        self._began = self._last = time.perf_counter()
        self._ms: dict[str, float] = {}

    def lap(self, stage: str) -> None:
        now = time.perf_counter()
        spent = now - self._last
        self._last = now
        self._ms[stage] = round(self._ms.get(stage, 0.0) + spent * 1000, 1)
        SEARCH_SECONDS.labels(stage=stage).observe(spent)

    def done(self) -> dict[str, float]:
        timings = {**self._ms, "total": round((time.perf_counter() - self._began) * 1000, 1)}
        from ar_common.logging import get_logger  # noqa: PLC0415

        get_logger(__name__).info("knowledge_search_timed", **timings)
        return timings


def _targets(
    store: Any, actor: Any, collection_ids: list[uuid.UUID]
) -> tuple[list[SearchTarget], list[dict[str, object]]]:
    targets: list[SearchTarget] = []
    collections: list[dict[str, object]] = []
    for collection_id in collection_ids:
        row = store.knowledge_collections.get(collection_id)
        if not isinstance(row, dict) or not can_see(actor, row):
            continue
        collections.append(row)
        targets.append(
            SearchTarget(
                collection_id=row["id"],
                index_version=int(row.get("index_version") or 1),
                store_collection=str(row.get("store_collection") or "pg:1024"),
                text_search_config=str(row.get("text_search_config") or "simple"),
            )
        )
    return targets, collections


def _by_model(
    targets: list[SearchTarget], collections: list[dict[str, object]]
) -> list[list[tuple[SearchTarget, dict[str, object]]]]:
    """Searched collections grouped by the model and vector length that indexed them."""
    groups: dict[tuple[str, str, int | None], list[tuple[SearchTarget, dict[str, object]]]] = {}
    for target, row in zip(targets, collections, strict=True):
        key = (
            str(row.get("embedding_model_id") or ""),
            str(row.get("embedding_model") or ""),
            collection_dims(row),
        )
        groups.setdefault(key, []).append((target, row))
    return list(groups.values())


@dataclass(frozen=True)
class _Passage:
    """A stored passage addressed the way a fused search row is."""

    chunk_id: object
    document_id: object
    collection_id: object
    score: object
    similarity: object = None


def whole_pages(
    store: Any,
    hits: list[dict[str, object]],
    *,
    most_passages: int,
    room: int,
    front: int = 0,
) -> list[dict[str, object]]:
    """``hits`` with the rest of each short document, or the start of each long one, added.

    A passage cut from a short page often leaves out the line that answers: the price
    under the heading, the second half of a list. When a chosen passage comes from a
    document of at most ``most_passages`` passages, the document's other passages follow
    it, in the document's order, where its best passage ranked. A longer document says
    what it is, who wrote it and what it does not claim on its first pages: its first
    ``front`` passages come in order just before its best passage. At most ``room``
    passages are added, to the documents ranked first. Only documents the search already
    returned are read, so the access checks the search made still hold. ``most_passages``
    and ``front`` of 0 add nothing.
    """
    if (most_passages < 1 and front < 1) or room < 1 or not hits:
        return hits
    whole, lead = _additions(store, hits, most_passages=most_passages, room=room, front=front)
    if not whole and not lead:
        return hits
    # A short page's passages go, in its order, where its best passage was ranked; a long
    # document's first passages go just before its best passage. Chosen passages keep
    # their own scores.
    own = {hit.get("chunk_id"): hit for hit in hits}
    read_whole = set(whole)
    result: list[dict[str, object]] = []
    for hit in hits:
        document_id = hit.get("document_id")
        if document_id in lead:
            result.extend(lead.pop(document_id))
        if document_id not in read_whole:
            result.append(hit)
        elif document_id in whole:
            result.extend(own.get(row["chunk_id"], row) for row in whole.pop(document_id))
    return result


def _additions(
    store: Any, hits: list[dict[str, object]], *, most_passages: int, room: int, front: int
) -> tuple[dict[object, list[dict[str, object]]], dict[object, list[dict[str, object]]]]:
    """The short documents read whole and the long documents' first passages, by document."""
    order: list[object] = []
    for hit in hits:
        if hit.get("document_id") not in order:
            order.append(hit.get("document_id"))
    passages = _passages_of(store, set(order), hits)
    chosen = {hit.get("chunk_id") for hit in hits}
    whole: dict[object, list[dict[str, object]]] = {}
    lead: dict[object, list[dict[str, object]]] = {}
    left = room
    for document_id in order:
        rows = passages.get(document_id, [])
        first = next(hit for hit in hits if hit.get("document_id") == document_id)
        if len(rows) <= most_passages:
            missing = [row for row in rows if row["id"] not in chosen]
            if not missing or len(missing) > left:
                continue
            whole[document_id] = [_added(store, first, row, "whole_page") for row in rows]
            left -= len(missing)
        elif front > 0:
            opening = [row for row in rows[:front] if row["id"] not in chosen][:left]
            if opening:
                lead[document_id] = [_added(store, first, row, "front_page") for row in opening]
                left -= len(opening)
    return whole, lead


def _added(
    store: Any, first: dict[str, object], row: dict[str, object], mark: str
) -> dict[str, object]:
    """A passage added beside ``first``, the document's best hit, marked with ``mark``."""
    passage = _Passage(
        row["id"], first.get("document_id"), first.get("collection_id"), first.get("score")
    )
    return {**_hit(store, passage), mark: True}


def pinned_pages(
    store: Any,
    actor: Any,
    collection_ids: list[object],
    names: list[str],
    hits: list[dict[str, object]],
) -> list[dict[str, object]]:
    """``hits`` followed by every passage of the documents an agent always reads.

    ``names`` are document ids or addresses (``knowledge.pinnedDocuments``). Only documents
    in ``collection_ids`` that ``actor`` may read are added, each whole and in its own
    order, in the order named; passages already in ``hits`` are not repeated.
    """
    wanted = [name.strip() for name in names if name.strip()]
    if not wanted:
        return hits
    collections = [
        row
        for row in (store.knowledge_collections.get(item) for item in collection_ids)
        if isinstance(row, dict)
    ]
    inside = {row.get("id") for row in collections}
    found: dict[str, dict[str, object]] = {}
    for document in store.knowledge_documents.values():
        if not isinstance(document, dict) or document.get("collection_id") not in inside:
            continue
        for key in (str(document.get("id") or ""), _address(str(document.get("uri") or ""))):
            if key:
                found.setdefault(key, document)
    documents: list[dict[str, object]] = []
    for name in wanted:
        document = found.get(name) or found.get(_address(name))
        if document is not None and document not in documents:
            documents.append(document)
    leads = _late(
        store,
        actor,
        [
            {"document_id": row.get("id"), "collection_id": row.get("collection_id")}
            for row in documents
        ],
        collections,
    )
    if not leads:
        return hits
    passages = _passages_of(store, {lead.get("document_id") for lead in leads}, leads)
    chosen = {hit.get("chunk_id") for hit in hits}
    added: list[dict[str, object]] = []
    for lead in leads:
        for row in passages.get(lead.get("document_id"), []):
            if row["id"] in chosen:
                continue
            passage = _Passage(row["id"], lead.get("document_id"), lead.get("collection_id"), 0.0)
            added.append({**_hit(store, passage), "pinned": True})
    return [*hits, *added]


def _address(uri: str) -> str:
    """A document address compared without its scheme, ``www.`` or a closing slash."""
    text = uri.strip().lower()
    for prefix in ("https://", "http://"):
        if text.startswith(prefix):
            text = text[len(prefix) :]
    text = text.removeprefix("www.")
    return text.rstrip("/")


def _passages_of(
    store: Any, documents: set[object], hits: list[dict[str, object]]
) -> dict[object, list[dict[str, object]]]:
    """Each document's passages in the index version its collection searches, in order."""
    versions: dict[object, int] = {}
    for hit in hits:
        collection = store.knowledge_collections.get(hit.get("collection_id"))
        if isinstance(collection, dict):
            versions[hit.get("document_id")] = int(collection.get("index_version") or 1)
    found: dict[object, list[dict[str, object]]] = {}
    for row in store.document_chunks.values():
        if not isinstance(row, dict):
            continue
        document_id = row.get("document_id")
        if document_id in documents and int(row.get("index_version") or 1) == versions.get(
            document_id
        ):
            found.setdefault(document_id, []).append(row)
    for rows in found.values():
        rows.sort(key=lambda row: int(str(row.get("ordinal") or 0)))
    return found


def _hit(store: Any, row: Any) -> dict[str, object]:
    chunk = store.document_chunks.get(row.chunk_id, {})
    document = store.knowledge_documents.get(row.document_id, {})
    heading = chunk.get("heading_path") if isinstance(chunk, dict) else []
    text = str(chunk.get("text") if isinstance(chunk, dict) else "")
    title = str(document.get("title") if isinstance(document, dict) else "")
    prefix = str(chunk.get("context_prefix") if isinstance(chunk, dict) else "")
    path = " / ".join(str(item) for item in heading) if isinstance(heading, list) else ""
    anchor = prefix[7:] if prefix.startswith("anchor:") else ""
    external = str(document.get("external_id") if isinstance(document, dict) else "")
    library_id = external.split(":", 1)[1] if external.startswith("library:") else ""
    return {
        "document_id": row.document_id,
        "chunk_id": row.chunk_id,
        "collection_id": row.collection_id,
        "title": title,
        "uri": str(document.get("uri") if isinstance(document, dict) else ""),
        "snippet": text[:500],
        "text": text[:2000],
        "anchor": anchor,
        "page": chunk.get("page_from") if isinstance(chunk, dict) else None,
        "heading": path,
        "library_document_id": library_id,
        "score": row.score,
        "similarity": getattr(row, "similarity", None),
        "page_from": chunk.get("page_from") if isinstance(chunk, dict) else None,
        "page_to": chunk.get("page_to") if isinstance(chunk, dict) else None,
        "heading_path": heading if isinstance(heading, list) else [],
        "rerank_text": "\n".join(part for part in (title, path, prefix, text) if part),
        "external_id": str(document.get("external_id") if isinstance(document, dict) else ""),
        "source_id": document.get("source_id") if isinstance(document, dict) else None,
        # When the page or file says it was written, so an old source reads as old.
        **(hit_dates(document) if isinstance(document, dict) else {}),
    }


def _late(
    store: Any,
    actor: Any,
    hits: list[dict[str, object]],
    collections: list[dict[str, object]],
) -> list[dict[str, object]]:
    by_id = {row.get("id"): row for row in collections}
    kept: list[dict[str, object]] = []
    for hit in hits:
        collection = by_id.get(hit.get("collection_id"))
        document = store.knowledge_documents.get(hit.get("document_id"))
        if not isinstance(collection, dict) or not isinstance(document, dict):
            continue
        if not can_read_document(store, actor, document, collection):
            continue
        if collection.get("sensitivity") == "high":
            source = store.knowledge_sources.get(document.get("source_id"))
            if isinstance(source, dict):
                allowed = _still_allowed(store, actor, source, document, collection)
                if not allowed:
                    from ar_domain.knowledge.metrics import LATE_DENIED  # noqa: PLC0415

                    LATE_DENIED.inc()
                    continue
        kept.append(hit)
    return kept


def _still_allowed(
    store: Any,
    actor: Any,
    source: dict[str, object],
    document: dict[str, object],
    collection: dict[str, object],
) -> bool:
    """Ask the source who may read the document now. No answer is a refusal.

    A kind whose documents take the collection's readers has nothing more to ask: the
    check made on the indexed readers stands.
    """
    import httpx  # noqa: PLC0415

    from ar_common.errors import ArError  # noqa: PLC0415

    try:
        readers = current_acl({**source, "store": store}, str(document.get("external_id") or ""))
    except OSError, TimeoutError, ValueError, httpx.HTTPError, ArError:
        return False
    if readers is None:
        return True
    principals, _unmapped = map_item_acl({"acl": readers}, store)
    return can_read_document(store, actor, {**document, "acl_principals": principals}, collection)
