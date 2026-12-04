"""Find documents nobody is working on, and get them worked on or closed.

A request saves a document and asks the ingest worker to start. That ask can be lost: the
API stops between the save and the ask, the workflow engine is down, the machine is
switched off. A document is then left ``pending``, ``parsing`` or ``embedding`` with no
work behind it. This sweep is the guarantee that no document stays that way:

- a document that is not final and has not changed for ``AR_INGEST_STALE_S`` is given to
  the worker again. Its workflow id is fixed, so when the work is in fact running or
  queued the ask joins it and changes nothing;
- a document that has not changed for ``AR_INGEST_MAX_AGE_S`` and has no workflow running
  is marked ``failed`` with the reason, and its job is closed.

It reads and writes with plain statements, one tenant's rows under that tenant's
context, so it costs the same whatever the size of a workspace.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import text

from ar_common.logging import get_logger
from ar_domain.durable.intake import (
    ingest_workflow_id,
    library_workflow_id,
    start_ingest,
    start_library_read,
)

if TYPE_CHECKING:
    from typing import Any

    from sqlalchemy.ext.asyncio import AsyncEngine

NOT_FINISHED = "not_finished"
NOT_FINISHED_WORDS = "This file was not read in the time allowed. Try sending it again."
_BATCH = 500
_log = get_logger(__name__)

_DUE = text(
    "SELECT id, tenant_id, collection_id, "
    "updated_at < now() - make_interval(secs => :max_age) AS given_up, filename "
    "FROM documents "
    "WHERE status IN ('pending', 'parsing', 'embedding') "
    "AND updated_at < now() - make_interval(secs => :stale) "
    "ORDER BY updated_at LIMIT :batch"
)
_FAIL = text(
    "UPDATE documents SET status = 'failed', error = :error, error_code = :code, "
    "updated_at = now() "
    "WHERE id = :id AND tenant_id = :tenant_id "
    "AND status IN ('pending', 'parsing', 'embedding')"
)
_CLOSE_JOB = text(
    "UPDATE ingestion_jobs SET status = 'failed', error = :error, finished_at = now() "
    "WHERE tenant_id = :tenant_id AND temporal_workflow_id = :workflow_id "
    "AND status = 'running'"
)


async def sweep_intake(engine: AsyncEngine, client: Any) -> dict[str, int]:
    """One pass. Returns how many documents were handed over again and how many closed."""
    from ar_common.settings import get_settings  # noqa: PLC0415

    settings = get_settings()
    async with engine.connect() as connection:
        due = (
            await connection.execute(
                _DUE,
                {
                    "stale": int(settings.ingest_stale_s),
                    "max_age": int(settings.ingest_max_age_s),
                    "batch": _BATCH,
                },
            )
        ).all()
    counts = {"restarted": 0, "failed": 0, "unreachable": 0}
    for row in due:
        document_id, tenant_id = _uuid(row[0]), _uuid(row[1])
        if document_id is None or tenant_id is None:
            continue
        in_library = row[2] is None
        workflow_id = (
            library_workflow_id(document_id) if in_library else ingest_workflow_id(document_id)
        )
        if row[3] and not await _running(client, workflow_id):
            await _fail(engine, tenant_id, document_id, workflow_id, in_library=in_library)
            counts["failed"] += 1
            continue
        if in_library:
            started = await start_library_read(
                client, tenant_id=tenant_id, document_id=document_id, filename=str(row[4] or "")
            )
        else:
            started = await start_ingest(client, document_id=document_id)
        counts["restarted" if started else "unreachable"] += 1
    if any(counts.values()):
        _log.info("intake_sweep", **counts)
    return counts


async def _running(client: Any, workflow_id: str) -> bool:
    """Whether the document's workflow is running or queued. Unknown counts as running:
    a document is only closed when the engine says nothing is working on it."""
    from temporalio.client import WorkflowExecutionStatus  # noqa: PLC0415
    from temporalio.service import RPCError, RPCStatusCode  # noqa: PLC0415

    try:
        described = await client.get_workflow_handle(workflow_id).describe()
    except RPCError as exc:
        return exc.status != RPCStatusCode.NOT_FOUND
    except Exception:  # noqa: BLE001 - the engine did not answer: leave the document
        return True
    return bool(described.status == WorkflowExecutionStatus.RUNNING)


async def _fail(
    engine: AsyncEngine,
    tenant_id: uuid.UUID,
    document_id: uuid.UUID,
    workflow_id: str,
    *,
    in_library: bool,
) -> None:
    from sqlalchemy.ext.asyncio import AsyncSession  # noqa: PLC0415

    error = NOT_FINISHED_WORDS if in_library else NOT_FINISHED
    async with AsyncSession(engine, expire_on_commit=False) as session, session.begin():
        await session.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        await session.execute(
            _FAIL,
            {"id": document_id, "tenant_id": tenant_id, "error": error, "code": NOT_FINISHED},
        )
        await session.execute(
            _CLOSE_JOB,
            {"tenant_id": tenant_id, "workflow_id": workflow_id, "error": NOT_FINISHED},
        )


def _uuid(value: object) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None
