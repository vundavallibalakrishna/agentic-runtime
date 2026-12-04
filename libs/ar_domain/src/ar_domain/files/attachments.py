"""The files a person attached to a conversation. Spec: docs/03-specs/13-files-artifacts.md §4.

One place decides which files a turn has and where each sits in the working folder, so
the prompt, the run's folder and the sandbox all name a file the same way. A file stays
with its conversation: a later turn still has what an earlier message attached.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from ar_common.sandboxkit import sanitise_name

if TYPE_CHECKING:
    from typing import Any

INPUTS = "inputs"
_KIB = 1024
# The library status of a document the ingest worker has not finished reading.
_BEING_READ = "parsing"
_POLL_S = 1.0
# What a prompt shows in place of the text of a file that is not read yet.
NOT_READ_YET = "This file is still being read. Its text is not available in this turn yet."


# How much of an attached document a prompt shows before the model reads the rest with a tool.
def _excerpt_chars() -> int:
    from ar_common.settings import get_settings  # noqa: PLC0415

    return int(get_settings().document_excerpt_chars)


@dataclass(frozen=True, slots=True)
class Attachment:
    """One attached file and its place in the working folder."""

    file_id: uuid.UUID
    message_id: uuid.UUID | None
    name: str
    mime_type: str
    size_bytes: int
    path: str
    document_id: uuid.UUID | None = None
    excerpt: str = ""

    def line(self) -> str:
        """How the prompt names the file: what it is, its id and its path."""
        document = f" documentId={self.document_id}" if self.document_id else ""
        text = (
            f"[file: {self.name} ({self.mime_type}, {_size(self.size_bytes)}) "
            f"id={self.file_id}{document} path={self.path}]"
        )
        if self.excerpt:
            return f"{text}\n{self.excerpt}"
        return text


def conversation_attachments(
    store: Any, conversation_id: object, *, context_window: int | None = None
) -> list[Attachment]:
    """Every file attached in the conversation, oldest first, each with its own path.

    Two files with the same name get different paths: the later one carries the start
    of its id. A file attached twice is listed once, where it was first attached.
    """
    if not isinstance(conversation_id, uuid.UUID):
        return []
    messages = [
        row
        for row in list(getattr(store, "messages", {}).values())
        if isinstance(row, dict)
        and row.get("conversation_id") == conversation_id
        and row.get("role") == "user"
        and row.get("is_active_branch") is not False
    ]
    messages.sort(key=lambda row: (str(row.get("created_at") or ""), str(row.get("id") or "")))
    found: list[Attachment] = []
    taken: set[str] = set()
    seen: set[uuid.UUID] = set()
    files = getattr(store, "files", {})
    for message in messages:
        for file_id in _file_ids(message):
            meta = files.get(file_id)
            if file_id in seen or not isinstance(meta, dict) or meta.get("deleted_at"):
                continue
            if meta.get("tenant_id") != message.get("tenant_id"):
                continue
            seen.add(file_id)
            path = _path(str(meta.get("name") or "upload"), file_id, taken)
            taken.add(path)
            message_id = message.get("id")
            document_id, excerpt = _library_excerpt(store, meta, context_window=context_window)
            found.append(
                Attachment(
                    file_id=file_id,
                    message_id=message_id if isinstance(message_id, uuid.UUID) else None,
                    name=str(meta.get("name") or "upload"),
                    mime_type=str(meta.get("mime_type") or "application/octet-stream"),
                    size_bytes=int(meta.get("size_bytes") or 0),
                    path=path,
                    document_id=document_id,
                    excerpt=excerpt,
                )
            )
    return found


def attachment_lines(attachments: list[Attachment]) -> str:
    """The lines a prompt shows for these files. Empty when there are none."""
    return "\n".join(item.line() for item in attachments)


def _file_ids(message: dict[str, object]) -> list[uuid.UUID]:
    """The ids in the message's file parts, in the order they were attached."""
    content = message.get("content")
    ids: list[uuid.UUID] = []
    for part in content if isinstance(content, list) else []:
        if not isinstance(part, dict) or part.get("type") != "file":
            continue
        try:
            ids.append(uuid.UUID(str(part.get("file_id"))))
        except ValueError:
            continue
    return ids


def _path(name: str, file_id: uuid.UUID, taken: set[str]) -> str:
    clean = sanitise_name(name)
    path = f"{INPUTS}/{clean}"
    if path not in taken:
        return path
    pure = PurePosixPath(clean)
    return f"{INPUTS}/{pure.stem}-{file_id.hex[:8]}{pure.suffix}"


def _library_excerpt(
    store: Any, meta: dict[str, object], *, context_window: int | None = None
) -> tuple[uuid.UUID | None, str]:
    """The library document for these bytes, and the passage text the turn can read.

    A document that fits the model's window is included in full, anchors and all.
    One that does not keeps the short excerpt and says so.
    """
    digest = str(meta.get("sha256") or "")
    documents = getattr(store, "library_documents", None)
    if not digest or not isinstance(documents, dict):
        return None, ""
    for row in documents.values():
        if not isinstance(row, dict):
            continue
        if row.get("tenant_id") != meta.get("tenant_id") or row.get("content_hash") != digest:
            continue
        raw = row.get("id")
        document_id = raw if isinstance(raw, uuid.UUID) else None
        if row.get("status") == _BEING_READ:
            return document_id, NOT_READ_YET
        return document_id, _reading(row.get("passages"), context_window=context_window)
    return None, ""


async def await_attached_reading(store: Any, run_id: uuid.UUID) -> list[uuid.UUID]:
    """Wait for the ingest worker to finish reading the files attached to this run's chat.

    An upload answers before a long file is read, so a question can arrive first. The turn
    waits here, on the worker, where no request is held open, for up to
    ``AR_ATTACHMENT_READ_WAIT_S``. Each finished reading replaces the row this process
    holds. Returns the documents still being read when the wait ended: the prompt then
    says so for each, in place of its text.
    """
    from ar_common.settings import get_settings  # noqa: PLC0415
    from ar_domain.documents.library import (  # noqa: PLC0415
        _install_library_row,
        _load_library_id,
    )

    waiting = _being_read(store, run_id)
    deadline = time.monotonic() + float(get_settings().attachment_read_wait_s)
    while waiting and time.monotonic() < deadline:
        await asyncio.sleep(_POLL_S)
        for document_id, tenant_id in list(waiting.items()):
            loaded = await _load_library_id(store, tenant_id, str(document_id))
            if loaded is None or loaded.get("status") == _BEING_READ:
                continue
            _install_library_row(store, loaded)
            del waiting[document_id]
    return list(waiting)


def _being_read(store: Any, run_id: uuid.UUID) -> dict[uuid.UUID, uuid.UUID]:
    """Library documents of this run's attached files that are still being read, by tenant."""
    run = getattr(store, "runs", {}).get(run_id)
    files = getattr(store, "files", {})
    documents = getattr(store, "library_documents", None)
    if not isinstance(run, dict) or not isinstance(documents, dict):
        return {}
    tenant_id = run.get("tenant_id")
    digests = {
        str(files[item.file_id].get("sha256") or "")
        for item in conversation_attachments(store, run.get("conversation_id"))
    } - {""}
    return {
        row["id"]: tenant_id
        for row in list(documents.values())
        if isinstance(row, dict)
        and isinstance(row.get("id"), uuid.UUID)
        and isinstance(tenant_id, uuid.UUID)
        and row.get("tenant_id") == tenant_id
        and row.get("status") == _BEING_READ
        and row.get("content_hash") in digests
    }


def _reading(passages: object, *, context_window: int | None) -> str:
    from ar_domain.documents.chunk import retrieval_budget  # noqa: PLC0415
    from ar_domain.documents.cited import passage_line  # noqa: PLC0415
    from ar_domain.documents.strategy import estimate_tokens, usable_tokens  # noqa: PLC0415

    lines: list[str] = []
    for item in passages if isinstance(passages, list) else []:
        if not isinstance(item, dict) or not item.get("text") or not item.get("anchor"):
            continue
        lines.append(passage_line(item))
    full = "\n".join(lines)
    usable = usable_tokens(context_window)
    fits = (usable is not None and estimate_tokens(full) <= usable) or (
        usable is None and len(full) <= retrieval_budget()
    )
    if fits:
        return full
    short = _excerpt(passages)
    note = "This file was too long for one reading."
    return f"{short}\n{note}" if short else note


def _excerpt(passages: object) -> str:
    """The first passages of a document, each after its anchor, whole passages only.

    The anchor is what the model cites, so a passage is never shown without it.
    """
    from ar_domain.documents.cited import passage_line  # noqa: PLC0415

    lines: list[str] = []
    used = 0
    for item in passages if isinstance(passages, list) else []:
        if not isinstance(item, dict) or not item.get("text") or not item.get("anchor"):
            continue
        line = passage_line(item)
        cap = _excerpt_chars()
        if lines and used + len(line) > cap:
            break
        lines.append(line[:cap])
        used += len(line) + 1
    return "\n".join(lines)


def _size(size: int) -> str:
    if size < _KIB:
        return f"{size} B"
    if size < _KIB * _KIB:
        return f"{size / _KIB:.1f} kB"
    return f"{size / (_KIB * _KIB):.1f} MB"
