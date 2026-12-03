"""Name stored files on a turn.

File parts are written on the user message. A later turn finds them without
the caller sending the ids again. The audit row records ids and byte sizes.
It does not record the text. The model plans the reading in the tool loop.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ar_common.errors import ArError, ErrorCode, NotFoundError
from ar_common.settings import get_settings
from ar_domain.agents.access import Actor
from ar_domain.audit.memory import remember
from ar_domain.documents.strategy import NamedText, estimate_tokens
from ar_domain.documents.templates import apply_template, resolve_template
from ar_domain.files.logic import FileView, can_read_file
from ar_domain.knowledge.access import can_see
from ar_domain.runs.request import ask, asked

if TYPE_CHECKING:
    import uuid


def bind_turn(
    store: Any,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    attachment_ids: list[uuid.UUID],
    file_ids: list[uuid.UUID],
    collection_ids: list[uuid.UUID],
    document_ids: list[uuid.UUID] | None = None,
    instruction: str,
    task_template: str,
    items: list[object],
    response_format: dict[str, object] | None,
    context_window: int | None,
    definition: dict[str, object] | None,
) -> tuple[list[uuid.UUID], list[NamedText], list[object], dict[str, object] | None, str]:
    """Resolve every id and return the files, the measured facts, the checklist and the schema."""
    files = _unique(attachment_ids + file_ids)
    for file_id in files:
        _require_file(store, tenant_id, user_id, file_id, definition)
    _collections(store, tenant_id, user_id, collection_ids)
    _documents(store, tenant_id, user_id, list(document_ids or []))
    named = _named(store, tenant_id, files, context_window)
    template = resolve_template(definition, task_template) if task_template.strip() else None
    text, chosen_items, schema = apply_template(
        template,
        instruction=instruction,
        items=items,
        response_format=response_format,
    )
    return files, named, chosen_items, schema, text


def remember_task(
    store: Any,
    run: dict[str, object],
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    file_ids: list[uuid.UUID],
    collection_ids: list[uuid.UUID],
    items: list[object],
    template_id: str = "",
    document_ids: list[uuid.UUID] | None = None,
) -> None:
    """Store the turn's files, collections, documents, checklist and template."""
    ask(run, "task_template", template_id)
    ask(run, "items", [_item(item) for item in items])
    ask(run, "collection_ids", [str(item) for item in collection_ids])
    ask(run, "file_ids", [str(item) for item in file_ids])
    if document_ids:
        ask(run, "document_ids", [str(item) for item in document_ids])
    sizes = []
    files = getattr(store, "files", {})
    for file_id in file_ids:
        row = files.get(file_id) if isinstance(files, dict) else None
        size = int(row.get("size_bytes") or 0) if isinstance(row, dict) else 0
        sizes.append({"fileId": str(file_id), "bytes": size})
    remember(
        store,
        tenant_id=tenant_id,
        actor_id=user_id,
        action="document_task.started",
        target_type="run",
        target_id=run.get("id"),
        detail={
            "fileIds": [str(item) for item in file_ids],
            "collectionIds": [str(item) for item in collection_ids],
            "documentCount": len(document_ids or []),
            "taskTemplate": template_id,
            "bytes": sizes,
        },
    )


def context_window_for(store: Any, tenant_id: object, run: dict[str, object]) -> int | None:
    """The registered window of the run's model. Missing stays missing."""
    from ar_domain.tools.agent_loop import _model_window  # noqa: PLC0415

    found = _model_window(store, run)
    if found is not None:
        return found
    del tenant_id
    return None


def _unique(ids: list[uuid.UUID]) -> list[uuid.UUID]:
    seen: set[uuid.UUID] = set()
    ordered: list[uuid.UUID] = []
    for file_id in ids:
        if file_id in seen:
            continue
        seen.add(file_id)
        ordered.append(file_id)
    return ordered


def _require_file(
    store: Any,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    file_id: uuid.UUID,
    definition: dict[str, object] | None = None,
) -> dict[str, object]:
    files = getattr(store, "files", {})
    row = files.get(file_id) if isinstance(files, dict) else None
    if not isinstance(row, dict) or row.get("tenant_id") != tenant_id or row.get("deleted_at"):
        raise NotFoundError("file not found")
    view = FileView(
        tenant_id=str(row["tenant_id"]),
        owner_user_id=None if row.get("owner_user_id") is None else str(row.get("owner_user_id")),
        conversation_id=None
        if row.get("conversation_id") is None
        else str(row.get("conversation_id")),
        status=str(row.get("status") or ""),
    )
    owner = view.owner_user_id == str(user_id)
    shared = _file_in_readable_collection(store, tenant_id, user_id, row)
    granted = _on_agent(definition, file_id, row)
    if (
        not owner
        and not shared
        and not granted
        and not can_read_file(
            view,
            tenant_id=str(tenant_id),
            user_id=str(user_id),
            conversation_owner=_conversation_owner(store, tenant_id, user_id, row),
            read_all=False,
        )
    ):
        raise NotFoundError("file not found")
    if str(row.get("status") or "") != "ready":
        raise ArError(ErrorCode.INVALID_STATE, "file is not ready")
    library = _library_for(store, tenant_id, str(row.get("sha256") or ""))
    if isinstance(library, dict) and library.get("status") == "failed":
        code = str(library.get("error_code") or "text_not_extracted")
        raise ArError(ErrorCode.INVALID_STATE, f"The file could not be read ({code}).")
    return row


def _conversation_owner(
    store: Any, tenant_id: uuid.UUID, user_id: uuid.UUID, file_row: dict[str, object]
) -> bool:
    conversation_id = file_row.get("conversation_id")
    conversations = getattr(store, "conversations", {})
    row = conversations.get(conversation_id) if isinstance(conversations, dict) else None
    if not isinstance(row, dict) or row.get("tenant_id") != tenant_id:
        return False
    return row.get("user_id") == user_id or row.get("created_by") == user_id


def _file_in_readable_collection(
    store: Any, tenant_id: uuid.UUID, user_id: uuid.UUID, file_row: dict[str, object]
) -> bool:
    from ar_domain.knowledge.access import can_read_document  # noqa: PLC0415

    actor = Actor(tenant_id, user_id, frozenset({"chat:use", "knowledge:read"}))
    documents = getattr(store, "knowledge_documents", {})
    collections = getattr(store, "knowledge_collections", {})
    if not isinstance(documents, dict) or not isinstance(collections, dict):
        return False
    for document in documents.values():
        if not isinstance(document, dict) or document.get("raw_file_id") != file_row.get("id"):
            continue
        if document.get("status") == "deleted" or document.get("tenant_id") != tenant_id:
            continue
        collection = collections.get(document.get("collection_id"))
        if isinstance(collection, dict) and can_read_document(store, actor, document, collection):
            return True
    return False


def _library_for(store: Any, tenant_id: uuid.UUID, digest: str) -> dict[str, object] | None:
    if not digest:
        return None
    documents = getattr(store, "library_documents", {})
    if not isinstance(documents, dict):
        return None
    for row in documents.values():
        if (
            isinstance(row, dict)
            and row.get("tenant_id") == tenant_id
            and row.get("content_hash") == digest
        ):
            return row
    return None


def _on_agent(
    definition: dict[str, object] | None, file_id: uuid.UUID, row: dict[str, object]
) -> bool:
    """True when this agent names the file and the file has an owner."""
    if row.get("owner_user_id") is None or not isinstance(definition, dict):
        return False
    knowledge = definition.get("knowledge")
    raw = (
        knowledge.get("file_ids", knowledge.get("fileIds")) if isinstance(knowledge, dict) else None
    )
    if not isinstance(raw, list):
        return False
    return str(file_id) in {str(item) for item in raw}


def turn_has_documents(
    store: Any, run: dict[str, object], definition: dict[str, object] | None
) -> bool:
    """True when this turn has files, collections, or the agent's default files."""
    if asked(run, "file_ids") or asked(run, "collection_ids"):
        return True
    if _agent_file_ids(definition):
        return True
    messages = getattr(store, "messages", {})
    message = messages.get(run.get("input_message_id")) if isinstance(messages, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    return isinstance(content, list) and any(
        isinstance(part, dict) and part.get("type") == "file" for part in content
    )


def _agent_file_ids(definition: dict[str, object] | None) -> list[object]:
    knowledge = definition.get("knowledge") if isinstance(definition, dict) else None
    raw = (
        knowledge.get("file_ids", knowledge.get("fileIds")) if isinstance(knowledge, dict) else None
    )
    return raw if isinstance(raw, list) else []


def _collections(
    store: Any,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    collection_ids: list[uuid.UUID],
) -> list[uuid.UUID]:
    rows = getattr(store, "knowledge_collections", {})
    actor = Actor(tenant_id, user_id, frozenset({"chat:use", "knowledge:read"}))
    for collection_id in collection_ids:
        row = rows.get(collection_id) if isinstance(rows, dict) else None
        if not isinstance(row, dict) or not can_see(actor, row):
            raise NotFoundError("collection not found")
    return collection_ids


def _documents(
    store: Any,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    document_ids: list[uuid.UUID],
) -> list[uuid.UUID]:
    """Check the knowledge documents a turn is limited to.

    Each must be a document of the tenant in a collection the person can see. One that is
    not is answered like one that does not exist. The list is bounded
    (``AR_TURN_DOCUMENT_LIMIT``), because it becomes a filter on every search of the turn.
    """
    if not document_ids:
        return document_ids
    limit = get_settings().turn_document_limit
    if len(document_ids) > limit:
        raise ArError(
            ErrorCode.VALIDATION_FAILED,
            f"a turn may name at most {limit} documents; {len(document_ids)} were given",
        )
    documents = getattr(store, "knowledge_documents", {})
    collections = getattr(store, "knowledge_collections", {})
    actor = Actor(tenant_id, user_id, frozenset({"chat:use", "knowledge:read"}))
    seen: dict[object, bool] = {}
    for document_id in document_ids:
        row = documents.get(document_id) if isinstance(documents, dict) else None
        if (
            not isinstance(row, dict)
            or row.get("tenant_id") != tenant_id
            or row.get("status") == "deleted"
        ):
            raise NotFoundError("document not found")
        collection_id = row.get("collection_id")
        if collection_id not in seen:
            collection = collections.get(collection_id) if isinstance(collections, dict) else None
            seen[collection_id] = isinstance(collection, dict) and can_see(actor, collection)
        if not seen[collection_id]:
            raise NotFoundError("document not found")
    return document_ids


def scoped_documents(store: Any, run: dict[str, object] | None) -> list[uuid.UUID]:
    """The knowledge documents this run's turn is limited to. Empty means no limit."""
    import uuid as ids  # noqa: PLC0415

    raw = asked(run, "document_ids") if isinstance(run, dict) else None
    if not isinstance(raw, list):
        return []
    found = []
    for item in raw:
        try:
            found.append(ids.UUID(str(item)))
        except ValueError:
            continue
    del store
    return found


def _named(
    store: Any, tenant_id: uuid.UUID, file_ids: list[uuid.UUID], context_window: int | None
) -> list[NamedText]:
    from ar_domain.documents.strategy import documents_fit  # noqa: PLC0415

    named: list[NamedText] = []
    for file_id in file_ids:
        files = getattr(store, "files", {})
        meta = files.get(file_id) if isinstance(files, dict) else None
        digest = str(meta.get("sha256") or "") if isinstance(meta, dict) else ""
        library = _library_for(store, tenant_id, digest)
        passages = library.get("passages") if isinstance(library, dict) else []
        text = (
            "\n".join(str(item.get("text") or "") for item in passages if isinstance(item, dict))
            if isinstance(passages, list)
            else ""
        )
        outline: list[str] = []
        pages = 0
        if isinstance(passages, list):
            for item in passages:
                if not isinstance(item, dict):
                    continue
                page = item.get("page")
                if isinstance(page, int):
                    pages = max(pages, page)
                heading = str(item.get("heading") or "")
                if heading and heading not in outline:
                    outline.append(heading)
        title = ""
        if isinstance(library, dict) and library.get("title"):
            title = str(library.get("title"))
        elif isinstance(meta, dict):
            title = str(meta.get("filename") or "")
        counted = library.get("page_count") if isinstance(library, dict) else None
        if isinstance(counted, int) and not isinstance(counted, bool):
            pages = counted
        tables = library.get("tables") if isinstance(library, dict) else None
        table_count = len(tables) if isinstance(tables, list) else 0
        tokens = estimate_tokens(text)
        fits, _usable = documents_fit(
            [
                NamedText(
                    file_id=str(file_id),
                    document_id="",
                    tokens=tokens,
                    characters=len(text),
                    headings=len(outline),
                )
            ],
            context_window,
        )
        named.append(
            NamedText(
                file_id=str(file_id),
                document_id=str(library.get("id")) if isinstance(library, dict) else "",
                tokens=tokens,
                characters=len(text),
                headings=len(outline),
                title=title,
                page_count=pages,
                outline=tuple(outline),
                tables=table_count,
                fits=fits,
            )
        )
    return named


def _item(value: object) -> dict[str, str]:
    if isinstance(value, dict):
        return {
            "id": str(value.get("id") or ""),
            "text": str(value.get("text") or ""),
        }
    return {"id": "", "text": str(value)}
