"""A question asked before its attached file is read waits for the reading.

An upload answers before the ingest worker has read a long file (the request is not held
open for minutes), so the question can arrive first. The turn waits on the worker; when
the reading does not end in time, the prompt says the file is not read yet.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import TYPE_CHECKING

import pytest

from ar_common.settings import get_settings, set_settings
from ar_domain.demo_ids import demo_id
from ar_domain.durable.waiting import request_wait_seconds
from ar_domain.files import attachments
from ar_domain.files.attachments import (
    NOT_READ_YET,
    attachment_lines,
    await_attached_reading,
    conversation_attachments,
)
from ar_testing.demo import demo_store

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from ar_domain.chat.service import ChatService

TENANT = demo_id("tenant")
USER = demo_id("admin")
PASSAGE = {"anchor": "p1", "page": 1, "text": "Leave is 24 days a year."}


def _asked(store: ChatService) -> tuple[uuid.UUID, uuid.UUID]:
    """A run whose message attaches one file the worker is still reading."""
    conversation_id = uuid.UUID(str(store.create_conversation(TENANT, USER, None)["id"]))
    saved = store.upload(TENANT, USER, "policy.pdf", "application/pdf", b"%PDF-1.4 policy")
    file_id = uuid.UUID(str(saved["id"]))
    document_id = uuid.uuid4()
    store.library_documents[document_id] = {
        "id": document_id,
        "tenant_id": TENANT,
        "owner_user_id": USER,
        "content_hash": store.files[file_id]["sha256"],
        "status": "parsing",
        "passages": [],
    }
    posted = store.post_message(
        TENANT, USER, conversation_id, "How much leave?", attachment_ids=[file_id], schedule=False
    )
    return uuid.UUID(str(posted["run"]["id"])), document_id


def _lines(store: ChatService, run_id: uuid.UUID) -> str:
    return attachment_lines(conversation_attachments(store, store.runs[run_id]["conversation_id"]))


@pytest.fixture
def setting() -> Iterator[Callable[..., None]]:
    """Change settings for one test and put them back."""
    before = get_settings()

    def change(**values: object) -> None:
        set_settings(before.model_copy(update=values))

    yield change
    set_settings(before)


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(attachments, "_POLL_S", 0.001)


def test_a_request_waits_for_the_worker_as_long_as_the_setting_says(
    setting: Callable[..., None],
) -> None:
    assert request_wait_seconds() == 10
    setting(ingest_request_wait_s=45)
    assert request_wait_seconds() == 45


@pytest.mark.usefixtures("quick")
def test_the_turn_waits_until_the_file_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    store = demo_store()
    run_id, document_id = _asked(store)
    asked = 0

    async def _read_on_the_third_look(
        _store: object, _tenant: object, _id: str
    ) -> dict[str, object]:
        nonlocal asked
        asked += 1
        row = dict(store.library_documents[document_id])
        if asked >= 3:
            row.update(status="ready", passages=[PASSAGE])
        return row

    monkeypatch.setattr("ar_domain.documents.library._load_library_id", _read_on_the_third_look)

    assert asyncio.run(await_attached_reading(store, run_id)) == []

    assert asked == 3
    assert "Leave is 24 days a year." in _lines(store, run_id)
    assert NOT_READ_YET not in _lines(store, run_id)


@pytest.mark.usefixtures("quick")
def test_a_reading_that_outlasts_the_wait_is_named_in_the_prompt(
    setting: Callable[..., None],
) -> None:
    store = demo_store()
    run_id, document_id = _asked(store)
    setting(attachment_read_wait_s=0.01)

    assert asyncio.run(await_attached_reading(store, run_id)) == [document_id]

    assert f"documentId={document_id}" in _lines(store, run_id)
    assert NOT_READ_YET in _lines(store, run_id)


def test_a_turn_with_nothing_left_to_read_does_not_wait() -> None:
    store = demo_store()
    run_id, document_id = _asked(store)
    store.library_documents[document_id].update(status="ready", passages=[PASSAGE])

    assert asyncio.run(await_attached_reading(store, run_id)) == []
