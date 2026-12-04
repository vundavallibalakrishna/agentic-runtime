"""Bind the product cache to Postgres and flush it after each request."""

import asyncio
import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ar_common.host_ports import local_endpoint
from ar_common.logging import get_logger

_log = get_logger(__name__)
_PROBE_PATHS = frozenset({"/healthz", "/readyz", "/metrics"})
_TEMPORAL_RETRY_S = 5.0
# When each store may next ask the workflow engine for a connection.
_RETRY_AT: dict[int, float] = {}


class DurableMiddleware:
    """One bind attempt, then a flush when the cache has a database."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if str(scope.get("path", "")) in _PROBE_PATHS:
            await self.app(scope, receive, send)
            return
        await _ensure(scope)
        chat = scope["app"].state.chat
        from ar_domain.durable.flush import flush_store  # noqa: PLC0415

        flushed = False

        async def committed_send(message: Message) -> None:
            nonlocal flushed
            if message["type"] == "http.response.start":
                await flush_store(chat)
                flushed = True
            await send(message)

        await self.app(scope, receive, committed_send)
        if not flushed and getattr(chat, "durable_engine", None) is not None:
            await flush_store(chat)


async def _ensure(scope: Scope) -> None:
    if str(scope.get("path", "")) in _PROBE_PATHS:
        return
    chat = scope["app"].state.chat
    from ar_domain.readmodel.model import RepositoryReadModel  # noqa: PLC0415

    if isinstance(chat, RepositoryReadModel):
        # The workflow engine may come up after the API. Ask again, a few seconds apart,
        # until it answers: an API with no client hands nothing to the workers.
        if getattr(chat, "temporal_client", None) is not None:
            return
        now = time.monotonic()
        if now < _RETRY_AT.get(id(chat), 0.0):
            return
        _RETRY_AT[id(chat)] = now + _TEMPORAL_RETRY_S
        await _attach_temporal(chat, scope["app"].state.settings)
        return
    if getattr(chat, "_bind_attempted", False):
        return
    lock = getattr(chat, "_bind_lock", None)
    if lock is None:
        lock = asyncio.Lock()
        chat._bind_lock = lock
    async with lock:
        if not getattr(chat, "_bind_attempted", False):
            finished = await _bind_once(scope)
            if finished:
                chat._bind_attempted = True


async def _bind_once(scope: Scope) -> bool:
    """Return True when this attempt is final. A database that is not ready retries later."""
    chat = scope["app"].state.chat
    settings = scope["app"].state.settings
    chat.model_gateway_url = str(getattr(settings, "model_gateway_url", "") or "")
    from ar_domain.durable.bind import (  # noqa: PLC0415
        SchemaNotReadyError,
        TenantNotReadyError,
        bind_store,
        should_bind,
    )

    if not should_bind():
        return True
    try:
        binding = await bind_store(chat, settings.database_url)
    except SchemaNotReadyError:
        # Compose starts the API before `migrate`. Health stays up; the next
        # request tries again once `tenants` exists.
        _log.info("durable_schema_not_ready")
        return False
    except TenantNotReadyError:
        # Migrated, but no tenant has been seeded. Nobody can sign in until one is.
        return False
    if binding is None:
        # An API without its database serves nobody, in any environment. It tries again
        # on the next request. It never falls back to a demo tenant.
        _log.warning("durable_database_unavailable")
        return False
    await _attach_temporal(chat, settings)
    await _end_lost_runs(chat)
    from ar_api.plugins import attach_packs  # noqa: PLC0415

    attach_packs(scope["app"])
    return True


async def _end_lost_runs(chat: object) -> None:
    """End the working runs whose workflow is gone, now that Temporal can be asked."""
    from ar_domain.durable.flush import flush_store  # noqa: PLC0415
    from ar_domain.orchestration.reconcile import reconcile_interrupted  # noqa: PLC0415

    if await reconcile_interrupted(chat):
        await flush_store(chat)


async def _attach_temporal(chat: object, settings: object) -> None:
    configured = str(getattr(settings, "temporal_address", "") or "").strip()
    address = configured or local_endpoint(
        "AR_TEMPORAL_ADDRESS", "localhost:{port}", "AR_TEMPORAL_HOST_PORT"
    )
    try:
        from temporalio.client import Client  # noqa: PLC0415

        client = await asyncio.wait_for(
            Client.connect(
                address, namespace=str(getattr(settings, "temporal_namespace", "") or "default")
            ),
            timeout=5,
        )
    except Exception as exc:  # noqa: BLE001 - turns stay in process when Temporal is down
        _log.info("temporal_unavailable", error=type(exc).__name__)
        return
    chat.temporal_client = client  # type: ignore[attr-defined]
    chat.temporal_up = True  # type: ignore[attr-defined]
