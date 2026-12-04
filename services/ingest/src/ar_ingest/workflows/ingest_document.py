"""IngestDocumentWorkflow. Spec: docs/03-specs/10-knowledge.md §4.2.

However the indexing ends, the document row ends ``indexed`` or ``failed`` with a reason,
and its job is closed: when every attempt is used up, timed out or cancelled, the
workflow writes the failure itself.
"""

from typing import Any  # noqa: TC003

from temporalio import workflow
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from ar_ingest.activities import ingest_document_activity, mark_ingest_failed_activity
from ar_ingest.workflows.common import (
    MARK_RETRY,
    MARK_TIMEOUT,
    RETRY,
    heartbeat,
    read_timeout,
    why,
)


@workflow.defn(name="IngestDocumentWorkflow")
class IngestDocumentWorkflow:
    @workflow.run
    async def run(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            done: dict[str, Any] = await workflow.execute_activity(
                ingest_document_activity,
                payload,
                start_to_close_timeout=read_timeout(payload),
                heartbeat_timeout=heartbeat(payload),
                retry_policy=RETRY,
            )
        except ActivityError as exc:
            reason = why(exc)
            await workflow.execute_activity(
                mark_ingest_failed_activity,
                {**payload, "reason": reason},
                start_to_close_timeout=MARK_TIMEOUT,
                retry_policy=MARK_RETRY,
            )
            return {"status": "failed", "code": reason, "document_id": payload.get("document_id")}
        return done
