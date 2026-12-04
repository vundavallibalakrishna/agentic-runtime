"""The scheduled sweep for documents nobody is working on.

One schedule for the whole install starts ``IntakeSweepWorkflow`` every
``AR_INGEST_SWEEP_INTERVAL_S`` seconds. Every ingest worker asks for it as it starts;
asking again changes nothing but the interval, so any number of workers may ask. The
work is one activity (``ar_domain.knowledge.sweep``), and repeating it is safe.
"""

from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleIntervalSpec,
    ScheduleOverlapPolicy,
    SchedulePolicy,
    ScheduleSpec,
    ScheduleUpdate,
)

SCHEDULE_ID = "document-intake-sweep"


@workflow.defn(name="IntakeSweepWorkflow")
class IntakeSweepWorkflow:
    @workflow.run
    async def run(self) -> dict[str, int]:
        result = await workflow.execute_activity(
            "sweep_document_intake",
            start_to_close_timeout=timedelta(seconds=300),
        )
        counts = result if isinstance(result, dict) else {}
        return {key: int(counts.get(key, 0)) for key in ("restarted", "failed", "unreachable")}


def build_sweep_schedule(every_s: int) -> Schedule:
    """The sweep, every ``every_s`` seconds. A sweep still running is not started twice."""
    return Schedule(
        action=ScheduleActionStartWorkflow(
            "IntakeSweepWorkflow",
            id=SCHEDULE_ID,
            task_queue="ar-ingest",
        ),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(every=timedelta(seconds=every_s))]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP),
    )


async def ensure_sweep_schedule(client: Client, every_s: int) -> None:
    """Create the schedule, or bring an existing one to the configured interval."""
    schedule = build_sweep_schedule(every_s)
    try:
        await client.create_schedule(SCHEDULE_ID, schedule)
    except ScheduleAlreadyRunningError:
        handle = client.get_schedule_handle(SCHEDULE_ID)
        await handle.update(lambda _: ScheduleUpdate(schedule=schedule))
