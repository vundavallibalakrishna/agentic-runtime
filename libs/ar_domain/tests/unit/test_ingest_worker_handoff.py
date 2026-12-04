"""Who reads an upload: the ingest worker, and the request never waits for it.

A request stores the file and its row and asks the worker to start. It does not wait and
does not read the file itself; a start that fails leaves the row for the sweep. Also held
here, from the document certification handover of 20 November 2026: a layout parser that
failed left no trace, and the task templates every install has were not in the image.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from pathlib import Path

import pytest

from ar_common.errors import ArError, ErrorCode, NotFoundError
from ar_domain.agents.access import Actor
from ar_domain.documents import layout, lifecycle
from ar_domain.documents.create.render import render
from ar_domain.documents.create.spec import parse
from ar_domain.documents.extract import ExtractError
from ar_domain.documents.library import DocumentLibrary, ingest_bytes
from ar_domain.documents.lifecycle import reprocess_document
from ar_domain.documents.templates import resolve_template
from ar_domain.knowledge import pipeline
from ar_domain.knowledge.pipeline import ingest_or_enqueue, stored_bytes
from ar_ingest.activities import (
    bind_store,
    ingest_document_activity,
    parse_library_activity,
)
from ar_testing.demo import demo_store

_ROOT = Path(__file__).resolve().parents[4]


class _Handle:
    def __init__(self, hang: bool) -> None:
        self.hang = hang

    async def result(self) -> str:
        if self.hang:
            await asyncio.sleep(600)
        return "indexed"


class _Client:
    """Stands where the workflow engine's client is and keeps what it was asked to start."""

    def __init__(self, *, hang: bool = False, down: bool = False) -> None:
        self.hang = hang
        self.down = down
        self.started: list[dict[str, object]] = []
        self.options: list[dict[str, object]] = []

    async def start_workflow(
        self, _name: str, payload: dict[str, object], **options: object
    ) -> _Handle:
        if self.down:
            raise ConnectionError("the workflow engine did not answer")
        self.started.append(payload)
        self.options.append(options)
        return _Handle(self.hang)


def _upload(store: object, *, size: int) -> tuple[uuid.UUID, uuid.UUID, bytes]:
    """A stored file and the collection document made from it."""
    file_id, document_id = uuid.uuid4(), uuid.uuid4()
    raw = (b"The visitor desk opens at 08:30. " * (size // 33 + 1))[:size]
    store.files[file_id] = {"id": file_id, "status": "ready", "name": "a.md"}  # type: ignore[attr-defined]
    store.blobs[file_id] = raw  # type: ignore[attr-defined]
    store.knowledge_documents[document_id] = {  # type: ignore[attr-defined]
        "id": document_id,
        "status": "pending",
        "raw_file_id": file_id,
    }
    return file_id, document_id, raw


@pytest.fixture
def quiet_store(monkeypatch: pytest.MonkeyPatch) -> object:
    """A store whose saves and reloads go nowhere, and whose own parse is counted."""
    store = demo_store()
    # A database behind the store is what makes the reading the worker's.
    store.durable_engine = object()

    async def _nothing(*_args: object) -> None:
        return None

    parsed: list[uuid.UUID] = []

    async def _parse_here(_store: object, document_id: uuid.UUID, _raw: bytes) -> str:
        parsed.append(document_id)
        return "indexed"

    monkeypatch.setattr("ar_domain.durable.flush.flush_store", _nothing)
    monkeypatch.setattr("ar_domain.durable.hydrate.reload_document", _nothing)
    monkeypatch.setattr(pipeline, "ingest_document_async", _parse_here)
    store.parsed_here = parsed  # type: ignore[attr-defined]
    return store


@pytest.mark.asyncio
async def test_an_added_document_is_handed_to_the_worker_and_not_read_here(
    quiet_store: object,
) -> None:
    store = quiet_store
    _file, document_id, _raw = _upload(store, size=400_000)
    client = _Client(hang=True)
    store.temporal_client = client  # type: ignore[attr-defined]

    status = await ingest_or_enqueue(store, document_id)

    # The worker was asked, the bytes did not travel with the request, the API did not
    # read the file, and the answer did not wait for the worker (which never finishes).
    assert status == "pending"
    assert client.started[0]["document_id"] == str(document_id)
    assert "raw_b64" not in client.started[0]
    assert store.parsed_here == []  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_a_document_has_one_workflow_and_a_second_ask_joins_it(quiet_store: object) -> None:
    from temporalio.common import WorkflowIDConflictPolicy

    store = quiet_store
    _file, document_id, _raw = _upload(store, size=64)
    client = _Client()
    store.temporal_client = client  # type: ignore[attr-defined]

    await ingest_or_enqueue(store, document_id)
    await ingest_or_enqueue(store, document_id)

    assert [options["id"] for options in client.options] == [f"ingest-{document_id}"] * 2
    assert client.options[0]["task_queue"] == "ar-ingest"
    assert client.options[0]["id_conflict_policy"] is WorkflowIDConflictPolicy.USE_EXISTING
    # The worker is told how long one attempt may take.
    assert client.started[0]["timeout_s"] == 1800


@pytest.mark.asyncio
async def test_a_start_that_fails_still_answers_and_leaves_the_row_for_the_sweep(
    quiet_store: object,
) -> None:
    store = quiet_store
    _file, document_id, _raw = _upload(store, size=64)
    store.temporal_client = _Client(down=True)  # type: ignore[attr-defined]

    assert await ingest_or_enqueue(store, document_id) == "pending"
    assert store.parsed_here == []  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_with_no_workflow_client_the_api_still_does_not_read_the_file(
    quiet_store: object,
) -> None:
    store = quiet_store
    _file, document_id, _raw = _upload(store, size=64)
    store.temporal_client = None  # type: ignore[attr-defined]

    # The engine has not answered yet. The row waits; nothing is read in the API.
    assert await ingest_or_enqueue(store, document_id) == "pending"
    assert store.parsed_here == []  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_a_document_made_from_no_stored_file_is_read_by_its_caller(
    quiet_store: object,
) -> None:
    store = quiet_store
    _file, document_id, raw = _upload(store, size=64)
    store.knowledge_documents[document_id]["raw_file_id"] = None  # type: ignore[attr-defined]
    client = _Client()
    store.temporal_client = client  # type: ignore[attr-defined]

    await ingest_or_enqueue(store, document_id, raw)

    # No stored file for the worker to read: the bytes exist only with the caller.
    assert client.started == []
    assert store.parsed_here == [document_id]  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_a_store_with_no_database_reads_where_it_is(quiet_store: object) -> None:
    store = quiet_store
    store.durable_engine = None  # type: ignore[attr-defined]
    _file, document_id, raw = _upload(store, size=64)

    assert await ingest_or_enqueue(store, document_id, raw) == "indexed"
    assert store.parsed_here == [document_id]  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_the_ingest_worker_reads_what_it_is_handed(quiet_store: object) -> None:
    store = quiet_store
    store._ingest_worker = True  # type: ignore[attr-defined]
    store.temporal_client = _Client()  # type: ignore[attr-defined]
    _file, document_id, raw = _upload(store, size=64)

    assert await ingest_or_enqueue(store, document_id, raw) == "indexed"
    assert store.temporal_client.started == []  # type: ignore[attr-defined]


def test_the_stored_file_is_what_the_worker_reads() -> None:
    store = demo_store()
    _file, document_id, raw = _upload(store, size=120)
    assert stored_bytes(store, document_id) == raw
    # A document made from typed text has no stored file.
    typed = uuid.uuid4()
    store.knowledge_documents[typed] = {"id": typed, "status": "pending"}
    assert stored_bytes(store, typed) == b""
    assert stored_bytes(store, uuid.uuid4()) == b""


def test_the_worker_reads_a_file_that_did_not_travel(monkeypatch: pytest.MonkeyPatch) -> None:
    store = demo_store()
    _file, document_id, raw = _upload(store, size=200)
    read: list[bytes] = []

    async def _keep(_store: object, _document_id: uuid.UUID, data: bytes) -> str:
        read.append(data)
        return "indexed"

    monkeypatch.setattr("ar_ingest.activities.ingest_document_async", _keep)
    bind_store(store)
    answer = asyncio.run(ingest_document_activity({"document_id": str(document_id)}))

    assert answer["status"] == "indexed"
    assert read == [raw]


def _docx() -> bytes:
    return render(
        parse(
            {
                "format": "docx",
                "title": "Policy",
                "sections": [
                    {"heading": "Access", "level": 1, "paragraphs": ["The door stays locked."]},
                ],
            }
        )
    )


def test_a_layout_parser_that_fails_is_named_on_the_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Broken:
        def convert(self, _path: str) -> object:
            raise RuntimeError("model files are missing")

    seen: list[tuple[str, dict[str, object]]] = []

    class _Log:
        def warning(self, event: str, **fields: object) -> None:
            seen.append((event, fields))

    monkeypatch.setattr(layout, "_converter", _Broken)
    monkeypatch.setattr(layout, "_log", _Log())
    monkeypatch.setattr(
        "importlib.util.find_spec", lambda name, *_a: object() if "docling" in name else None
    )

    extracted = layout.parse_layout(_docx(), filename="policy.docx")

    # The text is still read, and the document says who read it and why.
    assert any("door stays locked" in passage.text for passage in extracted.passages)
    assert extracted.metadata["parser"] == "fallback"
    assert extracted.metadata["parserNote"] == "layout_parser_failed:RuntimeError"
    # The log line carries the kind of error and of file. It carries no name and no text.
    assert seen == [
        (
            "layout_parser_failed",
            {"error": "RuntimeError", "kind": "docx", "bytes": len(_docx())},
        )
    ]


def test_a_process_without_the_parser_package_uses_the_fallback_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Looking for a module inside a package that is not installed raises. Certification
    run 8: ``documents.ingest`` in the tool gateway answered with an internal error."""

    def absent(name: str, *_a: object) -> None:
        raise ModuleNotFoundError(f"No module named {name.split('.', maxsplit=1)[0]!r}")

    monkeypatch.setattr("importlib.util.find_spec", absent)
    extracted = layout.parse_layout(_docx(), filename="policy.docx")
    assert extracted.metadata["parser"] == "fallback"
    assert extracted.metadata["parserNote"] == "layout_parser_not_installed"
    assert extracted.passages


def test_a_missing_layout_parser_is_named_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("importlib.util.find_spec", lambda *_a: None)
    extracted = layout.parse_layout(_docx(), filename="policy.docx")
    assert extracted.metadata["parser"] == "fallback"
    assert extracted.metadata["parserNote"] == "layout_parser_not_installed"
    # A kind the layout parser is not asked to read carries no such note.
    plain = layout.parse_layout(b"# Desk\n\nOpens at eight.\n", filename="desk.md")
    assert "parserNote" not in plain.metadata


def test_the_image_holds_every_template_the_product_ships() -> None:
    """The image is built from the repository, so what it copies is checked against it."""
    image = (_ROOT / "images" / "python-service.Dockerfile").read_text()
    folder = "packs/examples/task-templates"
    # The copy may carry flags (who owns the files); what matters is the folder it copies.
    assert re.search(rf"^COPY(?: --\S+)* {re.escape(folder)} {re.escape(folder)}$", image, re.M)
    # Read the way the product reads them, from the folder the image copies.
    shipped = sorted(path.stem for path in (_ROOT / folder).glob("*.json"))
    assert shipped
    for template_id in shipped:
        found = resolve_template(None, template_id, packs_dir=str(_ROOT / "packs"))
        assert found.id == template_id


class _Answer:
    def __init__(self, answer: dict[str, object], *, hang: bool = False) -> None:
        self.answer = answer
        self.hang = hang

    async def result(self) -> dict[str, object]:
        if self.hang:
            await asyncio.sleep(600)
        return self.answer


class _Worker:
    """Stands where the workflow client is. It reads the file again as the worker does."""

    def __init__(self, store: object, *, fail: bool = False, hang: bool = False) -> None:
        self.store = store
        self.fail = fail
        self.hang = hang
        self.started: list[tuple[str, dict[str, object], str]] = []

    async def start_workflow(
        self, name: str, payload: dict[str, object], **options: object
    ) -> _Answer:
        self.started.append((name, payload, str(options["id"])))
        if self.hang:
            return _Answer({}, hang=True)
        bind_store(self.store)
        return _Answer(await parse_library_activity(payload))


def _library_document(store: object) -> tuple[Actor, uuid.UUID]:
    actor = Actor(uuid.uuid4(), uuid.uuid4(), frozenset({"chat:use"}))
    saved = DocumentLibrary(store).ingest(actor, data=_docx(), filename="policy.docx")
    document_id = uuid.UUID(str(saved["id"]))
    row = store.library_documents[document_id]  # type: ignore[attr-defined]
    row["passages"] = []
    row["status"] = "failed"
    return actor, document_id


@pytest.fixture
def durable_store(monkeypatch: pytest.MonkeyPatch) -> object:
    """A store that looks database-backed: saves go nowhere and rows are read from it."""
    store = demo_store()
    store.durable_engine = object()

    async def _nothing(*_args: object) -> None:
        return None

    async def _held(_store: object, _tenant: uuid.UUID, document_id: str) -> object:
        return store.library_documents.get(uuid.UUID(document_id))

    monkeypatch.setattr("ar_domain.durable.flush.flush_store", _nothing)
    monkeypatch.setattr("ar_domain.durable.m24.load_library_row", _nothing)
    monkeypatch.setattr("ar_domain.documents.library._load_library_id", _held)
    return store


@pytest.mark.asyncio
async def test_a_reprocess_is_read_by_the_worker(
    durable_store: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = durable_store
    actor, document_id = _library_document(store)
    here: list[str] = []
    monkeypatch.setattr(lifecycle, "reprocess", lambda *_a, **_k: here.append("api"))
    worker = _Worker(store)
    store.temporal_client = worker  # type: ignore[attr-defined]

    again = await reprocess_document(store, actor, document_id)

    name, payload, run_id = worker.started[0]
    assert name == "LibraryParseWorkflow"
    assert payload["reprocess"] is True
    assert payload["document_id"] == str(document_id)
    # Each request is its own run: a second reprocess of the same file is not refused.
    assert run_id.startswith(f"library-reprocess-{document_id}-")
    assert here == []
    assert again["status"] == "ready"
    row = store.library_documents[document_id]  # type: ignore[attr-defined]
    assert "door stays locked" in str(row["passages"])
    # The layout parser read it, as on an upload, and the row says so.
    assert row["metadata"]["parser"] == "docling"
    assert "parserNote" not in row["metadata"]


@pytest.mark.asyncio
async def test_a_reread_the_worker_cannot_do_is_told_by_the_worker(
    durable_store: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = durable_store
    _actor, document_id = _library_document(store)
    tenant_id = store.library_documents[document_id]["tenant_id"]  # type: ignore[attr-defined]

    def _refuse(*_a: object, **_k: object) -> object:
        raise ExtractError("unsupported", "This kind of file cannot be read.")

    monkeypatch.setattr("ar_domain.documents.layout.parse_layout", _refuse)
    bind_store(store)

    answer = await parse_library_activity(
        {"document_id": str(document_id), "tenant_id": str(tenant_id), "reprocess": True}
    )

    assert answer["status"] == "failed"
    assert answer["code"] == ErrorCode.UNSUPPORTED_MEDIA_TYPE.value
    assert answer["message"] == "This kind of file cannot be read."
    # The earlier state is kept: nothing was replaced by a reading that failed.
    assert store.library_documents[document_id]["status"] == "failed"  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_a_reprocess_answers_at_once_with_the_row_as_it_is(durable_store: object) -> None:
    store = durable_store
    actor, document_id = _library_document(store)
    # A worker that never finishes: the request must not wait for it.
    store.temporal_client = _Worker(store, hang=True)  # type: ignore[attr-defined]

    waiting = await asyncio.wait_for(reprocess_document(store, actor, document_id), timeout=5)

    assert waiting["status"] == "failed"
    assert waiting["id"] == str(document_id)


@pytest.mark.asyncio
async def test_a_reprocess_the_engine_cannot_take_is_refused(durable_store: object) -> None:
    store = durable_store
    actor, document_id = _library_document(store)
    store.temporal_client = _Client(down=True)  # type: ignore[attr-defined]

    with pytest.raises(ArError) as refused:
        await reprocess_document(store, actor, document_id)

    # A person asked for this, so they are told it did not start.
    assert refused.value.code is ErrorCode.UNAVAILABLE


@pytest.mark.asyncio
async def test_without_a_worker_the_file_is_read_here_and_strangers_find_nothing() -> None:
    store = demo_store()
    actor, document_id = _library_document(store)

    again = await reprocess_document(store, actor, document_id)

    assert again["status"] == "ready"
    stranger = Actor(actor.tenant_id, uuid.uuid4(), frozenset({"chat:use"}))
    with pytest.raises(NotFoundError):
        await reprocess_document(store, stranger, document_id)
    store.library_documents[document_id]["object_key"] = ""
    with pytest.raises(NotFoundError):
        await reprocess_document(store, actor, document_id)


def _uploader() -> Actor:
    return Actor(uuid.uuid4(), uuid.uuid4(), frozenset({"chat:use"}))


@pytest.mark.asyncio
async def test_an_upload_answers_with_the_staged_row_and_does_not_wait(
    durable_store: object,
) -> None:
    store = durable_store
    worker = _Worker(store, hang=True)
    store.temporal_client = worker  # type: ignore[attr-defined]

    staged = await asyncio.wait_for(
        ingest_bytes(store, _uploader(), data=_docx(), filename="long.docx"), timeout=5
    )

    # The person gets the row at once, and the worker finishes it.
    assert staged["status"] == "parsing"
    assert worker.started[0][2] == f"library-parse-{staged['id']}"


@pytest.mark.asyncio
async def test_an_upload_is_taken_while_the_engine_is_down(durable_store: object) -> None:
    store = durable_store
    store.temporal_client = _Client(down=True)  # type: ignore[attr-defined]

    staged = await ingest_bytes(store, _uploader(), data=_docx(), filename="long.docx")

    # Stored and waiting: the sweep hands it to the worker when the engine is back.
    assert staged["status"] == "parsing"
    assert uuid.UUID(str(staged["id"])) in store.library_documents  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_the_same_bytes_sent_while_being_read_are_the_same_document(
    durable_store: object,
) -> None:
    store = durable_store
    worker = _Worker(store, hang=True)
    store.temporal_client = worker  # type: ignore[attr-defined]
    actor = _uploader()

    first = await ingest_bytes(store, actor, data=_docx(), filename="long.docx")
    again = await ingest_bytes(store, actor, data=_docx(), filename="long.docx")

    assert again["id"] == first["id"]
    assert again["deduped"] is True
    assert len(store.library_documents) == 1  # type: ignore[attr-defined]
    # Both asks name the same work, so the second joins the first.
    assert [run_id for _name, _payload, run_id in worker.started] == [
        f"library-parse-{first['id']}"
    ] * 2


@pytest.mark.asyncio
async def test_a_file_whose_reading_failed_is_read_again_when_sent_again(
    durable_store: object,
) -> None:
    store = durable_store
    worker = _Worker(store, hang=True)
    store.temporal_client = worker  # type: ignore[attr-defined]
    actor = _uploader()
    first = await ingest_bytes(store, actor, data=_docx(), filename="long.docx")
    row = store.library_documents[uuid.UUID(str(first["id"]))]  # type: ignore[attr-defined]
    row.update(status="failed", error_code="timed_out", error_message="It took too long.")

    again = await ingest_bytes(store, actor, data=_docx(), filename="long.docx")

    assert again["id"] == first["id"]
    assert again["status"] == "parsing"
    assert again["error_code"] == ""
    assert len(worker.started) == 2


@pytest.mark.asyncio
async def test_an_upload_the_worker_cannot_read_says_why_on_the_document(
    durable_store: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = durable_store

    def _refuse(*_a: object, **_k: object) -> object:
        raise ExtractError("unsupported", "This kind of file cannot be read.")

    monkeypatch.setattr("ar_domain.documents.library.parse_layout", _refuse)
    store.temporal_client = _Worker(store)  # type: ignore[attr-defined]
    actor = _uploader()

    staged = await ingest_bytes(store, actor, data=_docx(), filename="odd.docx")

    # The request was answered before the reading. The reason is on the document, for
    # whoever asks for it next, and it is not tried again.
    seen = DocumentLibrary(store).get(actor, uuid.UUID(str(staged["id"])))
    assert seen["status"] == "failed"
    assert seen["error_code"] == "unsupported"
    assert seen["error_message"] == "This kind of file cannot be read."


def test_a_container_that_is_not_an_office_file_is_known_by_its_name() -> None:
    import io
    import zipfile

    from ar_domain.documents.extract import sniff

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as book:
        book.writestr("content.xml", "<office/>")
    container = buffer.getvalue()
    assert container.startswith(b"PK")
    for name in ("notes.odt", "sheet.ods", "bundle.zip"):
        assert sniff(container, name, "") == "convert"
    # An office file is still known by what is inside, whatever it is called.
    assert sniff(_docx(), "renamed.zip", "") == "docx"
    assert sniff(container, "unknown.bin", "") == ""


@pytest.mark.asyncio
async def test_two_sends_of_one_file_in_the_same_instant_tell_the_second_to_send_again(
    durable_store: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.exc import IntegrityError

    from ar_common.errors import ConflictError

    store = durable_store
    store.temporal_client = _Worker(store, hang=True)  # type: ignore[attr-defined]

    async def _lost_the_race(_store: object) -> None:
        raise IntegrityError("insert", {}, Exception("uq_documents_content_hash"))

    monkeypatch.setattr("ar_domain.durable.flush.flush_store", _lost_the_race)

    # The other request stored the same bytes first. This one stored nothing: it says so
    # in words, and is not a server error.
    with pytest.raises(ConflictError) as told:
        await ingest_bytes(store, _uploader(), data=_docx(), filename="long.docx")

    assert "Send it again" in told.value.detail
    assert store.temporal_client.started == []  # type: ignore[attr-defined]
