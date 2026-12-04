"""Shared activity options."""

from datetime import timedelta
from typing import Any  # noqa: TC003

from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError, CancelledError
from temporalio.exceptions import TimeoutError as ActivityTimeout

RETRY = RetryPolicy(
    maximum_attempts=5,
    initial_interval=timedelta(seconds=2),
    maximum_interval=timedelta(minutes=2),
    non_retryable_error_types=["unsupported_format", "too_large", "access_denied"],
)
TIMEOUT = timedelta(minutes=5)
# A worker that stops reporting for this long has died: the attempt is given to another.
HEARTBEAT = timedelta(seconds=30)
# Writing "failed" on a row is small and must get through: it is what keeps a document
# from staying half-done for ever.
MARK_TIMEOUT = timedelta(seconds=60)
MARK_RETRY = RetryPolicy(
    maximum_attempts=20,
    initial_interval=timedelta(seconds=2),
    maximum_interval=timedelta(minutes=1),
)
_DEFAULT_READ_S = 1800


def heartbeat(payload: dict[str, Any]) -> timedelta | None:
    """How long the worker may go without reporting, for work that reports (``beats``).

    A read in a child process leaves the worker free to report, so a worker that died is
    noticed in seconds. Work that still holds the worker while it runs (a re-read with a
    chosen engine, a mail file with attachments) does not report, and is bounded by its
    whole time only.
    """
    return HEARTBEAT if payload.get("beats") is True else None


def read_timeout(payload: dict[str, Any]) -> timedelta:
    """How long one read-and-index attempt may take: the starter's ``timeout_s``."""
    asked = payload.get("timeout_s")
    seconds = asked if isinstance(asked, int) and not isinstance(asked, bool) else 0
    return timedelta(seconds=seconds if seconds >= 60 else _DEFAULT_READ_S)


def why(exc: BaseException) -> str:
    """A plain reason for a document that could not be finished, for the person who sent it."""
    cause = exc.__cause__ if isinstance(exc, ActivityError) and exc.__cause__ else exc
    if isinstance(cause, ActivityTimeout):
        return "timed_out"
    if isinstance(cause, CancelledError):
        return "cancelled"
    if isinstance(cause, ApplicationError) and cause.type:
        return str(cause.type)
    return "worker_error"
