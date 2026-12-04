"""Document intake: a file is taken once, every ending is final, and stale work is found.

Held here, from the review of 4 December 2026: a re-send of a file that was already in
a collection answered ``500``; a document whose work ended without a result stayed
``pending`` for ever; a job was recorded as succeeded while its document was pending.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from temporalio.exceptions import ActivityError, ApplicationError, TimeoutType
from temporalio.exceptions import TimeoutError as ActivityTimeout

from ar_common.settings import get_settings, set_settings
from ar_domain.agents.access import Actor
from ar_domain.durable.intake import (
    client_of,
    ingest_workflow_id,
    library_workflow_id,
    reads_here,
)
from ar_domain.identity.permissions import PERMISSION_KEYS
from ar_domain.knowledge import sweep
from ar_domain.knowledge.book import KnowledgeBook
from ar_domain.knowledge.syncing import close_jobs
from ar_ingest.activities import (
    bind_store,
    mark_ingest_failed_activity,
    mark_library_failed_activity,
)
from ar_ingest.worker import read_concurrency
from ar_ingest.workflows.common import read_timeout, why
from ar_testing.demo import demo_store

if TYPE_CHECKING:
    from collections.abc import Iterator


def _admin() -> Actor:
    return Actor(uuid.uuid4(), uuid.uuid4(), PERMISSION_KEYS, roles=frozenset({"tenant_admin"}))


def _file(store: object, actor: Actor, text: bytes = b"The visitor desk opens at 08:30.") -> str:
    file_id = uuid.uuid4()
    store.files[file_id] = {  # type: ignore[attr-defined]
        "id": file_id,
        "tenant_id": actor.tenant_id,
        "owner_user_id": actor.user_id,
        "status": "ready",
        "name": "desk.md",
        "mime_type": "text/markdown",
        "size_bytes": len(text),
    }
    store.blobs[file_id] = text  # type: ignore[attr-defined]
    return str(file_id)


def _box(store: object, actor: Actor) -> tuple[KnowledgeBook, uuid.UUID]:
    book = KnowledgeBook(store)
    created = book.create_collection(actor, {"slug": "box", "name": "Box"})
    return book, uuid.UUID(str(created["id"]))


def _jobs(store: object) -> list[dict[str, object]]:
    return [job for job in store.ingestion_jobs.values() if job["kind"] == "single_document"]  # type: ignore[attr-defined]


# A file is one document in a collection, however often it is sent.


def test_a_file_sent_again_gets_the_document_it_already_made() -> None:
    store = demo_store()
    admin = _admin()
    book, box = _box(store, admin)
    file_id = _file(store, admin)

    first = asyncio.run(book.add_documents(admin, box, {"file_ids": [file_id]}))
    again = asyncio.run(book.add_documents(admin, box, {"file_ids": [file_id]}))

    assert again["documents"][0]["id"] == first["documents"][0]["id"]
    assert again["documents"][0]["status"] == "indexed"
    assert len(book.list_documents(admin, box)) == 1
    # The second send made no second job and indexed nothing again.
    assert len(_jobs(store)) == 1


def test_a_file_named_twice_in_one_request_is_one_document() -> None:
    store = demo_store()
    admin = _admin()
    book, box = _box(store, admin)
    file_id = _file(store, admin)

    added = asyncio.run(book.add_documents(admin, box, {"file_ids": [file_id, file_id]}))

    assert len(added["documents"]) == 1
    assert len(book.list_documents(admin, box)) == 1


def test_a_removed_file_sent_again_comes_back_as_the_same_document() -> None:
    store = demo_store()
    admin = _admin()
    book, box = _box(store, admin)
    file_id = _file(store, admin)
    first = asyncio.run(book.add_documents(admin, box, {"file_ids": [file_id]}))
    document_id = uuid.UUID(str(first["documents"][0]["id"]))
    book.remove_document(admin, document_id)
    assert book.list_documents(admin, box) == []

    again = asyncio.run(book.add_documents(admin, box, {"file_ids": [file_id]}))

    # The removed row still holds the file's place in the collection: it is the row
    # that comes back, read and indexed again.
    assert again["documents"][0]["id"] == str(document_id)
    assert again["documents"][0]["status"] == "indexed"
    assert book.chunks(admin, document_id)


def test_the_job_of_an_added_document_closes_with_the_document() -> None:
    store = demo_store()
    admin = _admin()
    book, box = _box(store, admin)

    added = asyncio.run(book.add_documents(admin, box, {"file_ids": [_file(store, admin)]}))

    (job,) = _jobs(store)
    assert job["temporal_workflow_id"] == ingest_workflow_id(added["documents"][0]["id"])
    assert job["status"] == "succeeded"


def test_a_job_stays_open_while_its_document_is_on_its_way() -> None:
    store = demo_store()
    admin = _admin()
    book, box = _box(store, admin)
    added = asyncio.run(book.add_documents(admin, box, {"file_ids": [_file(store, admin)]}))
    document = store.knowledge_documents[uuid.UUID(str(added["documents"][0]["id"]))]
    (job,) = _jobs(store)
    job.update(status="running", finished_at=None)

    for status in ("pending", "parsing", "embedding"):
        close_jobs(store, document, status)
        assert job["status"] == "running"
    document["error"] = "timed_out"
    close_jobs(store, document, "failed")
    assert (job["status"], job["error"]) == ("failed", "timed_out")


# Whoever reads: only the worker, and a process with no database.


def test_only_the_worker_and_a_store_with_no_database_read_here() -> None:
    store = demo_store()
    assert reads_here(store)
    store.durable_engine = object()
    assert not reads_here(store)
    store._ingest_worker = True
    assert reads_here(store)
    store.temporal_client = None
    assert client_of(store) is None


# Every ending is final.


def _pending(store: object) -> tuple[Actor, uuid.UUID, dict[str, object]]:
    admin = _admin()
    book, box = _box(store, admin)
    added = asyncio.run(book.add_documents(admin, box, {"file_ids": [_file(store, admin)]}))
    document_id = uuid.UUID(str(added["documents"][0]["id"]))
    document = store.knowledge_documents[document_id]  # type: ignore[attr-defined]
    (job,) = _jobs(store)
    job.update(status="running", finished_at=None)
    return admin, document_id, document


@pytest.mark.parametrize("stuck", ["pending", "parsing", "embedding"])
def test_work_that_ended_without_a_result_fails_the_document_and_its_job(stuck: str) -> None:
    store = demo_store()
    _, document_id, document = _pending(store)
    document["status"] = stuck
    bind_store(store)

    done = asyncio.run(
        mark_ingest_failed_activity({"document_id": str(document_id), "reason": "timed_out"})
    )

    assert done["status"] == "failed"
    assert (document["status"], document["error"]) == ("failed", "timed_out")
    assert _jobs(store)[0]["status"] == "failed"


def test_a_document_that_already_has_its_ending_keeps_it() -> None:
    store = demo_store()
    _, document_id, document = _pending(store)
    bind_store(store)

    done = asyncio.run(
        mark_ingest_failed_activity({"document_id": str(document_id), "reason": "timed_out"})
    )

    # It was indexed by the attempt whose answer was lost: that is its ending.
    assert done["status"] == "indexed"
    assert document["error"] is None
    assert _jobs(store)[0]["status"] == "succeeded"


def test_a_library_reading_that_ended_without_a_result_fails_with_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = demo_store()
    tenant_id, document_id = uuid.uuid4(), uuid.uuid4()
    row = {"id": document_id, "tenant_id": tenant_id, "status": "parsing"}
    store.library_documents[document_id] = row

    async def _nothing(*_args: object) -> None:
        return None

    monkeypatch.setattr("ar_domain.durable.m24.load_library_row", _nothing)
    monkeypatch.setattr("ar_domain.durable.flush.flush_store", _nothing)
    bind_store(store)
    payload = {"document_id": str(document_id), "tenant_id": str(tenant_id), "reason": "timed_out"}

    assert asyncio.run(mark_library_failed_activity(payload))["status"] == "failed"
    assert row["error_code"] == "timed_out"
    assert "longer than the time allowed" in str(row["error_message"])
    # Read meanwhile by a later attempt: it stays read.
    row.update(status="ready", error_code=None, error_message=None)
    assert asyncio.run(mark_library_failed_activity(payload))["status"] == "ready"


def _activity_error(cause: BaseException) -> ActivityError:
    error = ActivityError(
        "activity failed",
        scheduled_event_id=1,
        started_event_id=2,
        identity="worker",
        activity_type="ingest_document",
        activity_id="1",
        retry_state=None,
    )
    error.__cause__ = cause
    return error


def test_the_reason_a_workflow_writes_is_the_one_the_last_attempt_gave() -> None:
    timed_out = ActivityTimeout(
        "timeout", type=TimeoutType.START_TO_CLOSE, last_heartbeat_details=[]
    )
    assert why(_activity_error(timed_out)) == "timed_out"
    refused = ApplicationError("embedding_failed", type="embedding_failed")
    assert why(_activity_error(refused)) == "embedding_failed"
    assert why(_activity_error(RuntimeError("boom"))) == "worker_error"


def test_one_attempt_may_take_as_long_as_its_starter_says() -> None:
    assert read_timeout({"timeout_s": 900}) == timedelta(seconds=900)
    # A payload from before the setting existed, or a nonsense value: the default.
    assert read_timeout({}) == timedelta(seconds=1800)
    assert read_timeout({"timeout_s": 5}) == timedelta(seconds=1800)
    assert read_timeout({"timeout_s": True}) == timedelta(seconds=1800)


@pytest.fixture
def setting() -> Iterator[object]:
    before = get_settings()

    def change(**values: object) -> None:
        set_settings(before.model_copy(update=values))

    yield change
    set_settings(before)


def test_the_worker_reads_as_many_at_once_as_the_setting_says(
    setting: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Half the cores: the rest is for the API, the database and the other workers.
    monkeypatch.setattr("os.cpu_count", lambda: 8)
    assert read_concurrency() == 4
    monkeypatch.setattr("os.cpu_count", lambda: 2)
    assert read_concurrency() == 1
    monkeypatch.setattr("os.cpu_count", lambda: 1)
    assert read_concurrency() == 1
    setting(ingest_activity_concurrency=12)  # type: ignore[operator]
    assert read_concurrency() == 12


# The sweep: stale work is handed over again, hopeless work is closed.


class _Rows:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.rows = rows

    def all(self) -> list[tuple[object, ...]]:
        return self.rows


class _Connection:
    def __init__(self, engine: _Engine) -> None:
        self.engine = engine

    async def __aenter__(self) -> _Connection:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def execute(self, statement: object, params: dict[str, object]) -> _Rows:
        self.engine.asked.append(params)
        return _Rows(self.engine.due)


class _Engine:
    """Stands where the database is: it answers the sweep's one query."""

    def __init__(self, due: list[tuple[object, ...]]) -> None:
        self.due = due
        self.asked: list[dict[str, object]] = []

    def connect(self) -> _Connection:
        return _Connection(self)


class _Workflows:
    """Stands where the workflow engine is: what runs, and what it was asked to start."""

    def __init__(self, running: set[str]) -> None:
        self.running = running
        self.started: list[tuple[str, str]] = []

    async def start_workflow(self, name: str, _payload: object, **options: object) -> None:
        self.started.append((name, str(options["id"])))

    def get_workflow_handle(self, workflow_id: str) -> _Described:
        return _Described(workflow_id in self.running)


class _Described:
    def __init__(self, running: bool) -> None:
        self.running = running

    async def describe(self) -> object:
        from temporalio.client import WorkflowExecutionStatus
        from temporalio.service import RPCError, RPCStatusCode

        if not self.running:
            raise RPCError("not found", RPCStatusCode.NOT_FOUND, b"")

        class _Info:
            status = WorkflowExecutionStatus.RUNNING

        return _Info()


def _sweep(
    due: list[tuple[object, ...]], running: set[str], monkeypatch: pytest.MonkeyPatch
) -> tuple[dict[str, int], _Workflows, list[tuple[uuid.UUID, bool]], _Engine]:
    failed: list[tuple[uuid.UUID, bool]] = []

    async def _fail(
        _engine: object, _tenant: uuid.UUID, document_id: uuid.UUID, _wf: str, *, in_library: bool
    ) -> None:
        failed.append((document_id, in_library))

    monkeypatch.setattr(sweep, "_fail", _fail)
    engine, client = _Engine(due), _Workflows(running)
    counts = asyncio.run(sweep.sweep_intake(engine, client))  # type: ignore[arg-type]
    return counts, client, failed, engine


def test_stale_documents_are_handed_to_the_worker_again(monkeypatch: pytest.MonkeyPatch) -> None:
    tenant, in_box, in_library, box = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    due = [(in_box, tenant, box, False, None), (in_library, tenant, None, False, "a.pdf")]

    counts, client, failed, engine = _sweep(due, set(), monkeypatch)

    assert counts == {"restarted": 2, "failed": 0, "unreachable": 0}
    assert client.started == [
        ("IngestDocumentWorkflow", ingest_workflow_id(in_box)),
        ("LibraryParseWorkflow", library_workflow_id(in_library)),
    ]
    assert failed == []
    # It asks for what the settings call stale and given up.
    assert engine.asked[0]["stale"] == 120
    assert engine.asked[0]["max_age"] == 3600


def test_a_document_past_its_time_with_nothing_running_is_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant, lost, busy, box = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    due = [(lost, tenant, box, True, None), (busy, tenant, None, True, "a.pdf")]

    counts, client, failed, _engine = _sweep(due, {library_workflow_id(busy)}, monkeypatch)

    # The lost one is failed. The one whose work is still running is left to it: the
    # ask joins the running workflow and changes nothing.
    assert failed == [(lost, False)]
    assert client.started == [("LibraryParseWorkflow", library_workflow_id(busy))]
    assert counts == {"restarted": 1, "failed": 1, "unreachable": 0}


def test_a_sweep_that_cannot_reach_the_engine_closes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Down(_Workflows):
        async def start_workflow(self, *_a: object, **_k: object) -> None:
            raise ConnectionError("down")

        def get_workflow_handle(self, _workflow_id: str) -> object:
            raise ConnectionError("down")

    failed: list[object] = []

    async def _fail(*args: object, **_k: object) -> None:
        failed.append(args)

    monkeypatch.setattr(sweep, "_fail", _fail)
    due = [
        (uuid.uuid4(), uuid.uuid4(), None, True, "a.pdf"),
        (uuid.uuid4(), uuid.uuid4(), None, False, "a.pdf"),
    ]

    counts = asyncio.run(sweep.sweep_intake(_Engine(due), _Down(set())))  # type: ignore[arg-type]

    # Unknown is not "nothing is running": a document is closed only when the engine
    # says so.
    assert failed == []
    assert counts == {"restarted": 0, "failed": 0, "unreachable": 2}


# Reading in child processes: the worker stays free, and a reader that dies ends one attempt.


def _crash(_raw: bytes, _mime: str, _name: str, _max: int) -> tuple[object, ...]:
    """In the child: die the way a parser fault does, with no chance to clean up."""
    import os

    os._exit(11)


@pytest.fixture
def children() -> Iterator[None]:
    from ar_domain.documents import reader

    reader.use_processes(1)
    yield
    pool = reader._STATE["pool"]
    reader._STATE.update(pool=None, size=0)
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)


@pytest.mark.usefixtures("children")
def test_a_file_is_read_in_a_child_and_a_refusal_comes_back_as_the_parsers_own() -> None:
    from ar_domain.documents import reader
    from ar_domain.knowledge.parse import ParseError

    read = asyncio.run(
        reader.read_markdown(
            b"# Desk\n\nOpens at 08:30.", mime_type="text/markdown", name="desk.md", max_bytes=1000
        )
    )
    assert "Opens at 08:30." in read
    with pytest.raises(ParseError) as refused:
        asyncio.run(
            reader.read_markdown(b"x" * 50, mime_type="text/markdown", name="big.md", max_bytes=10)
        )
    assert refused.value.code == "too_large"


@pytest.mark.usefixtures("children")
def test_a_reader_that_dies_ends_one_attempt_and_the_next_file_is_still_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ar_domain.documents import reader

    with pytest.raises(reader.ReaderCrashedError):
        asyncio.run(reader._in_child(_crash, b"", "", "", 0))

    # The worker is alive and has a new child for the next file.
    read = asyncio.run(
        reader.read_markdown(b"Still here.", mime_type="text/markdown", name="a.md", max_bytes=100)
    )
    assert "Still here." in read


def test_only_work_that_leaves_the_worker_free_is_held_to_reporting() -> None:
    from ar_ingest.workflows.common import HEARTBEAT, heartbeat

    assert heartbeat({"beats": True}) == HEARTBEAT
    # A re-read and a mail file hold the worker while they run; so does a payload from
    # before the worker reported at all.
    assert heartbeat({"beats": False}) is None
    assert heartbeat({}) is None
