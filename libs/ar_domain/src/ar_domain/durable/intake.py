"""Hand a stored document to the ingest worker.

A request stores the bytes and the row, commits, and asks here for the work to start. It
does not wait for the work and does not do it. The row is what is true: a start that
fails leaves a document that is not final, and the sweep
(``ar_domain.knowledge.sweep``) asks again. Each document has one workflow id, and a
start for an id that is already running joins it, so a request, a re-send and the sweep
may all ask for the same work.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from ar_common.logging import get_logger

if TYPE_CHECKING:
    from typing import Any

QUEUE = "ar-ingest"
LIBRARY_WORKFLOW = "LibraryParseWorkflow"
INGEST_WORKFLOW = "IngestDocumentWorkflow"

_log = get_logger(__name__)


def library_workflow_id(document_id: object) -> str:
    """The one workflow that reads a library document."""
    return f"library-parse-{document_id}"


def ingest_workflow_id(document_id: object) -> str:
    """The one workflow that indexes a knowledge document."""
    return f"ingest-{document_id}"


def reads_here(store: Any) -> bool:
    """Whether this process reads files itself.

    Only the ingest worker does, and a process with no database (a test, a script).
    Everywhere else the reading belongs to the worker, also while the workflow engine
    cannot be reached: the saved row waits for the sweep, and nothing is read in a
    process whose image has no layout parser.
    """
    return bool(getattr(store, "_ingest_worker", False)) or (
        getattr(store, "durable_engine", None) is None
    )


def client_of(store: Any) -> Any | None:
    """The workflow client of this process, when it has one."""
    client = getattr(store, "temporal_client", None)
    return client if client is not None and hasattr(client, "start_workflow") else None


def _timeout_s() -> int:
    from ar_common.settings import get_settings  # noqa: PLC0415

    return int(get_settings().ingest_activity_timeout_s)


async def start_library_read(
    client: Any,
    *,
    tenant_id: uuid.UUID,
    document_id: object,
    filename: str = "",
    reprocess: bool = False,
    engine: str = "",
) -> bool:
    """Ask the worker to read a library document. False when the ask did not get through."""
    payload: dict[str, object] = {
        "document_id": str(document_id),
        "tenant_id": str(tenant_id),
        "timeout_s": _timeout_s(),
        # The worker reports while it reads, except for the two kinds of work that hold
        # it: a mail file (its attachments are read where the mail is) and a re-read.
        "beats": not reprocess and not filename.lower().endswith(".msg"),
    }
    workflow_id = library_workflow_id(document_id)
    if reprocess:
        # A re-read is asked for by a person, each time: it is its own piece of work.
        payload.update(reprocess=True, engine=engine)
        workflow_id = f"library-reprocess-{document_id}-{uuid.uuid4()}"
    return await _start(client, LIBRARY_WORKFLOW, payload, workflow_id)


async def start_ingest(client: Any, *, document_id: object) -> bool:
    """Ask the worker to index a knowledge document. False when the ask did not get through."""
    payload: dict[str, object] = {
        "document_id": str(document_id),
        "timeout_s": _timeout_s(),
        "beats": True,
    }
    return await _start(client, INGEST_WORKFLOW, payload, ingest_workflow_id(document_id))


async def _start(client: Any, workflow: str, payload: dict[str, object], workflow_id: str) -> bool:
    from temporalio.common import WorkflowIDConflictPolicy  # noqa: PLC0415

    if client is None:
        _log.warning("intake_start_failed", workflow=workflow, error="no_workflow_client")
        return False
    try:
        await client.start_workflow(
            workflow,
            payload,
            id=workflow_id,
            task_queue=QUEUE,
            id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        )
    except Exception as exc:  # noqa: BLE001 - the sweep asks again; the request still answers
        _log.warning("intake_start_failed", workflow=workflow, error=type(exc).__name__)
        return False
    return True
