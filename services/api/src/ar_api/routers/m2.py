"""Chat, models, agents, files and runs. Specs 04, 05, 06, 13."""

import uuid
from typing import TYPE_CHECKING, Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import Field
from temporalio.service import RPCError

from ar_api.actors import actor_from
from ar_api.deps import ConversationPagesDep, IdentityDep, expose, require_permission
from ar_common.errors import ArError, ConflictError, ErrorCode, NotFoundError, UnavailableError
from ar_common.sandboxkit import download_headers
from ar_common.settings import cursor_secret_text
from ar_contracts.api_model import ApiModel
from ar_contracts.json_api import ListQuery, public_dump
from ar_domain.agents.access import can_edit
from ar_domain.agents.service import AgentLifecycle
from ar_domain.db.context import Principal
from ar_domain.documents.library import ingest_bytes
from ar_domain.events.sign import public_json_bytes

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from ar_domain.chat.service import ChatBehaviour

router = APIRouter()


class ProviderBody(ApiModel):
    name: str
    kind: str = "openai_compatible"
    base_url: str
    api_key: str | None = None


class ProviderPatch(ApiModel):
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = None


class ModelPatch(ApiModel):
    name: str | None = None
    upstream_model: str | None = None
    price_input_micros_per_mtok: int | None = Field(default=None, ge=0)
    price_output_micros_per_mtok: int | None = Field(default=None, ge=0)
    request_options: dict[str, object] | None = None
    # The vector length an embedding model is asked for. Null puts it back to the
    # model's own length.
    embedding_dimensions: int | None = Field(default=None, gt=0)
    # What the model can do, for example ``vision`` for a model that reads images.
    capabilities: list[str] | None = None
    context_window: int | None = Field(default=None, ge=1)
    max_output_tokens: int | None = Field(default=None, ge=1)


class ModelBody(ApiModel):
    provider_id: uuid.UUID
    name: str
    upstream_model: str
    kind: str = "chat"
    price_input_micros_per_mtok: int = Field(default=0, ge=0)
    price_output_micros_per_mtok: int = Field(default=0, ge=0)
    request_options: dict[str, object] | None = None
    embedding_dimensions: int | None = Field(default=None, gt=0)
    capabilities: list[str] | None = None
    context_window: int | None = Field(default=None, ge=1)
    max_output_tokens: int | None = Field(default=None, ge=1)


class AliasBody(ApiModel):
    alias: str
    kind: str = "chat"
    primary_model_id: uuid.UUID
    fallback_model_ids: list[uuid.UUID] = Field(default_factory=list)
    default_params: dict[str, object] | None = None


class AliasPatch(ApiModel):
    primary_model_id: uuid.UUID
    fallback_model_ids: list[uuid.UUID] | None = None
    # What the alias sends when the caller gives no value, for example a temperature.
    default_params: dict[str, object] | None = None


class AliasTestBody(ApiModel):
    messages: list[dict[str, str]] = Field(default_factory=list)


class ConversationBody(ApiModel):
    agent_id: uuid.UUID | None = None
    agent_version_id: uuid.UUID | None = None
    model_alias: str | None = None


class ConversationPatch(ApiModel):
    title: str | None = None
    pinned: bool | None = None
    model_alias: str | None = None


class UploadLimits(ApiModel):
    mime_types: list[str]
    max_bytes: int


class MessageItem(ApiModel):
    id: str = ""
    text: str = ""


class MessageBody(ApiModel):
    text: str
    attachment_ids: list[uuid.UUID] = Field(default_factory=list)
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    collection_ids: list[uuid.UUID] = Field(default_factory=list)
    # Knowledge documents the turn may draw on, and no others. Empty means no limit.
    document_ids: list[uuid.UUID] = Field(default_factory=list)
    task_template: str | None = None
    items: list[MessageItem | str] = Field(default_factory=list)
    research_mode: bool = False
    suggest_followups: bool = False
    response_format: dict[str, object] | None = None


class EditBody(ApiModel):
    text: str


class FeedbackBody(ApiModel):
    rating: str
    comment: str = ""


class ShareBody(ApiModel):
    principal_type: str
    principal_id: uuid.UUID


class RunBody(ApiModel):
    agent_id: uuid.UUID
    text: str
    callback_url: str | None = None
    on_behalf_of_user_id: uuid.UUID | None = None
    allow_on_behalf_of: bool = False
    wait: bool = False
    attachment_ids: list[uuid.UUID] = Field(default_factory=list)
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    collection_ids: list[uuid.UUID] = Field(default_factory=list)
    # Knowledge documents the turn may draw on, and no others. Empty means no limit.
    document_ids: list[uuid.UUID] = Field(default_factory=list)
    task_template: str | None = None
    items: list[MessageItem | str] = Field(default_factory=list)
    response_format: dict[str, object] | None = None


def _chat(request: Request) -> ChatBehaviour:
    from ar_api.actors import chat_of  # noqa: PLC0415

    return chat_of(request)


def _principal(request: Request) -> Principal:
    principal = getattr(request.state, "principal", None)
    if not isinstance(principal, Principal) or principal.tenant_id is None:
        raise NotFoundError()
    return principal


def _tenant(principal: Principal) -> uuid.UUID:
    tenant_id = principal.tenant_id
    if tenant_id is None:
        raise NotFoundError()
    return tenant_id


async def _library_document(
    store: object, who: object, data: bytes, filename: str, media_type: str
) -> dict[str, object]:
    """The library document for these bytes: its id and how far its reading is.

    A file the library cannot take (its type, its size) stays a file, with no document.
    """
    from ar_domain.agents.access import Actor  # noqa: PLC0415

    if not isinstance(who, Actor):
        return {}
    try:
        view = await ingest_bytes(
            store, who, data=data, filename=filename, media_type=media_type, source="upload"
        )
    except ConflictError:
        # The same bytes arrived twice in the same instant: nothing of this request was
        # stored. The caller is told, and sends it again.
        raise
    except ArError:
        return {}
    if not view.get("id"):
        return {}
    return {"document_id": str(view["id"]), "document_status": str(view.get("status") or "")}


def _page(items: list[dict[str, object]]) -> dict[str, object]:
    return {"data": items}


def sse_frame(event: dict[str, object]) -> bytes:
    """One SSE record. A heartbeat is a comment so a long tool turn stays open.

    Clients ignore the comment, and it does not advance ``Last-Event-ID``.
    The id is ``{runId}:{seq}`` when the event carries one, so a reconnect
    resumes from that sequence on any replica.
    """
    if event.get("type") == "heartbeat":
        return b": ping\n\n"
    event_id = event.get("id") or event.get("seq")
    payload = public_json_bytes(event)
    return f"id: {event_id}\nevent: {event['type']}\ndata: ".encode() + payload + b"\n\n"


def _platform(principal: Principal) -> None:
    if principal.kind != "platform_admin":
        raise ArError(ErrorCode.FORBIDDEN, "platform admin is required")


async def _finish(
    request: Request, service: ChatBehaviour, run_id: str, text: str, names: list[str]
) -> None:
    if getattr(request.app.state, "await_runs", False):
        await service._start_turn(uuid.UUID(run_id), text, names)


async def _persist_provider(
    service: ChatBehaviour,
    created: dict[str, object],
    api_key: str | None,
    principal: Principal,
) -> None:
    """Write a provider row. The store keeps the row this request built or changed."""
    from ar_domain.models.registry import save_provider  # noqa: PLC0415

    provider_id = uuid.UUID(str(created["id"]))
    row = service.providers[provider_id]
    await save_provider(
        service.durable_engine,
        row,
        api_key=api_key,
        actor_id=principal.id,
        actor_type=principal.kind,
    )
    service.providers[provider_id] = row


async def _persist_model(
    service: ChatBehaviour, created: dict[str, object], principal: Principal
) -> None:
    from ar_domain.models.registry import save_model  # noqa: PLC0415

    model_id = uuid.UUID(str(created["id"]))
    row = service.models[model_id]
    await save_model(
        service.durable_engine,
        row,
        actor_id=principal.id,
        actor_type=principal.kind,
    )
    service.models[model_id] = row


async def _persist_alias(
    service: ChatBehaviour, created: dict[str, object], principal: Principal
) -> None:
    from ar_domain.models.registry import save_alias  # noqa: PLC0415

    alias_id = uuid.UUID(str(created["id"]))
    row = service.aliases[alias_id]
    await save_alias(
        service.durable_engine,
        row,
        actor_id=principal.id,
        actor_type=principal.kind,
    )
    service.aliases[alias_id] = row


def _actor_user(principal: Principal) -> uuid.UUID | None:
    """The person behind a request, when it is a person."""
    if principal.kind != "user":
        return None
    try:
        return uuid.UUID(str(principal.id))
    except ValueError:
        return None


@router.get("/api/v1/model-providers", dependencies=[Depends(require_permission("models:read"))])
@expose(public=False, permission="models:read")
async def list_providers(request: Request) -> dict[str, object]:
    principal = _principal(request)
    return _page(_chat(request).list_providers(_tenant(principal)))


@router.post("/api/v1/model-providers", dependencies=[Depends(require_permission("models:manage"))])
@expose(public=False, permission="models:manage")
async def create_provider(body: ProviderBody, request: Request) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    created = service.create_provider(
        _tenant(principal),
        body.name,
        body.kind,
        body.base_url,
        platform=False,
        api_key=body.api_key,
    )
    await _persist_provider(service, created, body.api_key, principal)
    return service._public(service.providers[uuid.UUID(str(created["id"]))])


@router.patch(
    "/api/v1/model-providers/{provider_id}",
    dependencies=[Depends(require_permission("models:manage"))],
)
@expose(public=False, permission="models:manage")
async def patch_provider(
    provider_id: uuid.UUID, body: ProviderPatch, request: Request
) -> dict[str, object]:
    """Rename a provider, change its address, or replace its key. The change is saved."""
    principal = _principal(request)
    service = _chat(request)
    updated = service.update_provider(
        _tenant(principal),
        provider_id,
        platform=False,
        name=body.name,
        base_url=body.base_url,
        api_key=body.api_key,
    )
    await _persist_provider(service, updated, body.api_key, principal)
    return service._public(service.providers[provider_id])


@router.delete(
    "/api/v1/model-providers/{provider_id}",
    dependencies=[Depends(require_permission("models:manage"))],
)
@expose(public=False, permission="models:manage")
async def delete_provider(provider_id: uuid.UUID, request: Request) -> dict[str, bool]:
    """Remove a provider that has no models left, and its stored key."""
    from ar_domain.models.registry import delete_provider as delete_saved  # noqa: PLC0415

    principal = _principal(request)
    service = _chat(request)
    service.delete_provider(_tenant(principal), provider_id, platform=False)
    await delete_saved(
        service.durable_engine, provider_id, actor_id=principal.id, actor_type=principal.kind
    )
    return {"deleted": True}


@router.post(
    "/api/v1/model-providers/{provider_id}:test",
    dependencies=[Depends(require_permission("models:manage"))],
)
@expose(public=False, permission="models:manage")
async def test_provider(provider_id: uuid.UUID, request: Request) -> dict[str, object]:
    principal = _principal(request)
    return await _chat(request).test_provider(_tenant(principal), provider_id)


@router.get("/api/v1/models", dependencies=[Depends(require_permission("models:read"))])
@expose(public=False, permission="models:read")
async def list_models(request: Request) -> dict[str, object]:
    principal = _principal(request)
    return _page(_chat(request).list_models(_tenant(principal)))


@router.post("/api/v1/models", dependencies=[Depends(require_permission("models:manage"))])
@expose(public=False, permission="models:manage")
async def create_model(body: ModelBody, request: Request) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    created = service.create_model(
        _tenant(principal),
        body.provider_id,
        body.name,
        body.upstream_model,
        body.kind,
        platform=False,
        price_input_micros_per_mtok=body.price_input_micros_per_mtok,
        price_output_micros_per_mtok=body.price_output_micros_per_mtok,
        request_options=body.request_options,
        embedding_dimensions=body.embedding_dimensions,
        capabilities=body.capabilities,
        context_window=body.context_window,
        max_output_tokens=body.max_output_tokens,
    )
    await _persist_model(service, created, principal)
    return created


@router.patch(
    "/api/v1/models/{model_id}", dependencies=[Depends(require_permission("models:manage"))]
)
@expose(public=False, permission="models:manage")
async def patch_model(model_id: uuid.UUID, body: ModelPatch, request: Request) -> dict[str, object]:
    """Change a model's name, its upstream model, its prices or its request options."""
    principal = _principal(request)
    service = _chat(request)
    updated = service.update_model(
        _tenant(principal),
        model_id,
        platform=False,
        name=body.name,
        upstream_model=body.upstream_model,
        price_input_micros_per_mtok=body.price_input_micros_per_mtok,
        price_output_micros_per_mtok=body.price_output_micros_per_mtok,
        request_options=body.request_options,
        embedding_dimensions=body.embedding_dimensions,
        clear_embedding_dimensions=(
            "embedding_dimensions" in body.model_fields_set and body.embedding_dimensions is None
        ),
        capabilities=body.capabilities,
        context_window=body.context_window,
        max_output_tokens=body.max_output_tokens,
        clear_context_window=(
            "context_window" in body.model_fields_set and body.context_window is None
        ),
        clear_max_output_tokens=(
            "max_output_tokens" in body.model_fields_set and body.max_output_tokens is None
        ),
    )
    await _persist_model(service, updated, principal)
    return updated


@router.delete(
    "/api/v1/models/{model_id}", dependencies=[Depends(require_permission("models:manage"))]
)
@expose(public=False, permission="models:manage")
async def delete_model(model_id: uuid.UUID, request: Request) -> dict[str, bool]:
    """Remove a model that no alias points at."""
    from ar_domain.models.registry import delete_model as delete_saved  # noqa: PLC0415

    principal = _principal(request)
    service = _chat(request)
    service.delete_model(_tenant(principal), model_id, platform=False)
    await delete_saved(
        service.durable_engine, model_id, actor_id=principal.id, actor_type=principal.kind
    )
    return {"deleted": True}


@router.post(
    "/api/v1/models/{model_id}:test",
    dependencies=[Depends(require_permission("models:manage"))],
)
@expose(public=False, permission="models:manage")
async def test_model(model_id: uuid.UUID, request: Request) -> dict[str, object]:
    """Ask one registered model for an answer. A chat model is asked for a word, an
    embedding model for a vector and a rerank model for scores."""
    principal = _principal(request)
    return await _chat(request).test_model(_tenant(principal), model_id)


@router.get("/api/v1/model-aliases", dependencies=[Depends(require_permission("models:read"))])
@expose(public=False, permission="models:read", projection="models")
async def list_aliases(request: Request) -> dict[str, object]:
    from ar_domain.models.aliases import standard_aliases  # noqa: PLC0415

    principal = _principal(request)
    service = _chat(request)
    tenant = _tenant(principal)
    # ``standard`` lists the aliases the product itself uses and whether each is set.
    return {**_page(service.list_aliases(tenant)), "standard": standard_aliases(service, tenant)}


@router.post("/api/v1/model-aliases", dependencies=[Depends(require_permission("models:manage"))])
@expose(public=False, permission="models:manage")
async def create_alias(body: AliasBody, request: Request) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    created = service.create_alias(
        _tenant(principal),
        body.alias,
        body.kind,
        body.primary_model_id,
        platform=False,
        fallback_model_ids=body.fallback_model_ids,
        default_params=body.default_params,
    )
    try:
        await _persist_alias(service, created, principal)
    except ConflictError:
        service.aliases.pop(uuid.UUID(str(created["id"])), None)
        raise
    return created


@router.patch(
    "/api/v1/model-aliases/{alias_id}",
    dependencies=[Depends(require_permission("models:manage"))],
)
@expose(public=False, permission="models:manage")
async def update_alias(
    alias_id: uuid.UUID, body: AliasPatch, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    updated = service.update_alias(
        _tenant(principal),
        alias_id,
        body.primary_model_id,
        platform=False,
        actor_user_id=_actor_user(principal),
        fallback_model_ids=body.fallback_model_ids,
        default_params=body.default_params,
    )
    await _persist_alias(service, updated, principal)
    return updated


@router.delete(
    "/api/v1/model-aliases/{alias_id}",
    dependencies=[Depends(require_permission("models:manage"))],
)
@expose(public=False, permission="models:manage")
async def delete_alias(alias_id: uuid.UUID, request: Request) -> dict[str, bool]:
    """Remove an alias."""
    from ar_domain.models.registry import delete_alias as delete_saved  # noqa: PLC0415

    principal = _principal(request)
    service = _chat(request)
    service.delete_alias(_tenant(principal), alias_id, platform=False)
    await delete_saved(
        service.durable_engine, alias_id, actor_id=principal.id, actor_type=principal.kind
    )
    return {"deleted": True}


@router.post(
    "/api/v1/model-aliases/{alias_id}:test",
    dependencies=[Depends(require_permission("models:manage"))],
)
@expose(public=False, permission="models:manage")
async def test_alias(
    alias_id: uuid.UUID, body: AliasTestBody, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    return await _chat(request).test_alias(_tenant(principal), alias_id, body.messages)


@router.get("/api/v1/platform/model-providers")
@expose(public=False, permission=None)
async def platform_providers(request: Request) -> dict[str, object]:
    _platform(_principal(request))
    service = _chat(request)
    return _page([service._public(row) for row in service.providers.values()])


@router.post("/api/v1/platform/model-providers")
@expose(public=False, permission=None)
async def platform_create_provider(body: ProviderBody, request: Request) -> dict[str, object]:
    principal = _principal(request)
    _platform(principal)
    service = _chat(request)
    created = service.create_provider(
        None, body.name, body.kind, body.base_url, platform=True, api_key=body.api_key
    )
    await _persist_provider(service, created, body.api_key, principal)
    return service._public(service.providers[uuid.UUID(str(created["id"]))])


@router.get("/api/v1/conversations", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use", repository_read=True)
async def list_conversations(
    pages: ConversationPagesDep, query: Annotated[ListQuery, Query()]
) -> dict[str, object]:
    return await _list_page(pages, query, "conversations")


async def _list_page(
    pages: ConversationPagesDep, query: ListQuery, collection: Literal["conversations", "runs"]
) -> dict[str, object]:
    page = await pages.page(
        collection, secret=cursor_secret_text(), **query.model_dump(by_alias=False)
    )
    return public_dump(page)


@router.post("/api/v1/conversations", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def create_conversation(body: ConversationBody, request: Request) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    if body.agent_version_id is not None:
        return AgentLifecycle(service).open_preview(actor_from(principal), body.agent_version_id)
    return service.create_conversation(
        _tenant(principal),
        uuid.UUID(principal.id),
        body.agent_id,
        model_alias=body.model_alias,
    )


@router.get(
    "/api/v1/conversations/{conversation_id}",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def get_conversation(conversation_id: uuid.UUID, request: Request) -> dict[str, object]:
    from ar_api.principal import content_hidden  # noqa: PLC0415

    content_hidden(request)
    principal = _principal(request)
    read_all = principal.allows("conversations:read_all")
    service = _chat(request)
    from ar_domain.durable.hydrate import load_jobs_for_conversation  # noqa: PLC0415

    await load_jobs_for_conversation(service, _tenant(principal), conversation_id)
    body = service.get_conversation(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
        read_all=read_all,
        reviewer=actor_from(principal),
    )
    if body.get("is_preview"):
        agent_id = body.get("agent_id")
        agent = service.agents.get(uuid.UUID(str(agent_id))) if agent_id else None
        if not isinstance(agent, dict) or not can_edit(agent, actor_from(principal)):
            raise NotFoundError()
    return body


@router.patch(
    "/api/v1/conversations/{conversation_id}",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def patch_conversation(
    conversation_id: uuid.UUID, body: ConversationPatch, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    # Field names as the service reads them: the model writes camelCase by default.
    fields = body.model_dump(exclude_unset=True, by_alias=False)
    return _chat(request).patch_conversation(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
        title=body.title,
        pinned=body.pinned,
        model_alias=body.model_alias,
        model_alias_set="model_alias" in fields,
    )


@router.delete(
    "/api/v1/conversations/{conversation_id}",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def delete_conversation(conversation_id: uuid.UUID, request: Request) -> dict[str, bool]:
    principal = _principal(request)
    _chat(request).delete_conversation(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
    )
    return {"deleted": True}


@router.post(
    "/api/v1/conversations/{conversation_id}/messages",
    status_code=202,
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def post_message(
    conversation_id: uuid.UUID, body: MessageBody, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    await_runs = bool(getattr(request.app.state, "await_runs", False))
    from ar_domain.tools.structured import check_response_format  # noqa: PLC0415

    schema = check_response_format(body.response_format)
    posted = service.post_message(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
        body.text,
        attachment_ids=body.attachment_ids,
        file_ids=body.file_ids,
        collection_ids=body.collection_ids,
        document_ids=body.document_ids,
        task_template=body.task_template or "",
        items=[item.model_dump() if isinstance(item, MessageItem) else item for item in body.items],
        schedule=not await_runs,
        research=body.research_mode,
        suggest_followups=body.suggest_followups,
        response_format=schema,
        permissions=sorted(principal.permissions),
    )
    run = posted["run"]
    message = posted["message"]
    if await_runs and isinstance(run, dict):
        raw_names = message.get("attachments") if isinstance(message, dict) else None
        names = [str(item) for item in raw_names] if isinstance(raw_names, list) else []
        await _finish(request, service, str(run["id"]), body.text, names)
    return posted


@router.post(
    "/api/v1/conversations/{conversation_id}/messages/{message_id}:regenerate",
    status_code=202,
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def regenerate(
    conversation_id: uuid.UUID, message_id: uuid.UUID, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    return _chat(request).regenerate(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
        message_id,
    )


@router.post(
    "/api/v1/conversations/{conversation_id}/messages/{message_id}:edit",
    status_code=202,
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def edit_message(
    conversation_id: uuid.UUID, message_id: uuid.UUID, body: EditBody, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    return _chat(request).edit_message(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
        message_id,
        body.text,
    )


@router.post(
    "/api/v1/conversations/{conversation_id}/messages/{message_id}:activate",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def activate_message(
    conversation_id: uuid.UUID, message_id: uuid.UUID, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    return _chat(request).activate_message(_tenant(principal), conversation_id, message_id)


@router.get(
    "/api/v1/conversations/{conversation_id}/messages/{message_id}/grounding",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def message_grounding(
    conversation_id: uuid.UUID, message_id: uuid.UUID, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    message = _chat(request).messages.get(message_id)
    if (
        not isinstance(message, dict)
        or message.get("tenant_id") != _tenant(principal)
        or message.get("conversation_id") != conversation_id
    ):
        raise NotFoundError()
    content = message.get("content")
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") == "grounding":
                report = part.get("report")
                if isinstance(report, dict):
                    return report
    raise NotFoundError()


@router.put(
    "/api/v1/messages/{message_id}/feedback",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def put_feedback(
    message_id: uuid.UUID, body: FeedbackBody, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    return _chat(request).set_feedback(
        _tenant(principal),
        uuid.UUID(principal.id),
        message_id,
        body.rating,
        body.comment,
    )


@router.delete(
    "/api/v1/messages/{message_id}/feedback",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def delete_feedback(message_id: uuid.UUID, request: Request) -> dict[str, bool]:
    principal = _principal(request)
    _chat(request).delete_feedback(_tenant(principal), uuid.UUID(principal.id), message_id)
    return {"deleted": True}


@router.get(
    "/api/v1/conversations/{conversation_id}/shares",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def list_shares(conversation_id: uuid.UUID, request: Request) -> dict[str, object]:
    principal = _principal(request)
    return _page(
        _chat(request).list_shares(_tenant(principal), uuid.UUID(principal.id), conversation_id)
    )


@router.post(
    "/api/v1/conversations/{conversation_id}/shares",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def add_share(
    conversation_id: uuid.UUID, body: ShareBody, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    return _chat(request).add_share(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
        body.principal_type,
        body.principal_id,
    )


@router.delete(
    "/api/v1/conversations/{conversation_id}/shares/{principal_type}/{principal_id}",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def delete_share(
    conversation_id: uuid.UUID, principal_type: str, principal_id: uuid.UUID, request: Request
) -> dict[str, bool]:
    principal = _principal(request)
    _chat(request).delete_share(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
        principal_type,
        principal_id,
    )
    return {"deleted": True}


@router.get(
    "/api/v1/conversations/{conversation_id}/export",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def export_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    fmt: Annotated[str, Query(alias="format")] = "markdown",
) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    from ar_domain.durable.hydrate import load_jobs_for_conversation  # noqa: PLC0415

    await load_jobs_for_conversation(service, _tenant(principal), conversation_id)
    return service.export_conversation(
        _tenant(principal),
        uuid.UUID(principal.id),
        conversation_id,
        fmt,
    )


@router.get("/api/v1/files:limits", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use", projection="settings")
async def upload_limits(request: Request) -> UploadLimits:
    """The types a person may attach and the largest file, as the organisation has them."""
    principal = _principal(request)
    return UploadLimits.model_validate(_chat(request).upload_limits(_tenant(principal)))


@router.post("/api/v1/files:upload", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def upload_file(
    request: Request,
    upload: Annotated[UploadFile, File()],
    mime_type: Annotated[str, Form()] = "",
    expires_after_seconds: Annotated[int | None, Form()] = None,
    replaces_file_id: Annotated[uuid.UUID | None, Form()] = None,
) -> dict[str, object]:
    principal = _principal(request)
    data = await upload.read()
    mime = mime_type or upload.content_type or "application/octet-stream"
    service = _chat(request)
    saved = service.upload(
        _tenant(principal),
        uuid.UUID(principal.id),
        upload.filename or "upload",
        mime,
        data,
        expires_after_seconds=expires_after_seconds,
        replaces_file_id=replaces_file_id,
    )
    # The answer does not wait for the file to be read: ``document_status`` says how far
    # the reading is, and the caller asks the document again until it is final.
    saved.update(
        await _library_document(
            service, actor_from(principal), data, upload.filename or "upload", mime
        )
    )
    return saved


@router.get("/api/v1/files/{file_id}", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def get_file(file_id: uuid.UUID, request: Request) -> dict[str, object]:
    principal = _principal(request)
    return _chat(request).get_file(_tenant(principal), uuid.UUID(principal.id), file_id)


@router.get(
    "/api/v1/files/{file_id}/content", dependencies=[Depends(require_permission("chat:use"))]
)
@expose(public=False, permission="chat:use")
async def file_content(file_id: uuid.UUID, request: Request) -> Response:
    from ar_api.principal import content_hidden  # noqa: PLC0415

    content_hidden(request)
    principal = _principal(request)
    service = _chat(request)
    tenant = _tenant(principal)
    user = uuid.UUID(principal.id)
    row = service.get_file(tenant, user, file_id)
    data, mime = service.file_bytes(tenant, user, file_id)
    headers = download_headers(str(row.get("name") or "download"), mime, inline=True)
    media = headers.get("Content-Type", mime)
    return Response(content=data, media_type=media, headers=headers)


@router.get("/api/v1/files", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def list_files(
    request: Request,
    conversation_id: Annotated[uuid.UUID | None, Query(alias="conversationId")] = None,
) -> dict[str, object]:
    principal = _principal(request)
    return {
        "data": _chat(request).list_files(
            _tenant(principal),
            uuid.UUID(principal.id),
            conversation_id=conversation_id,
        )
    }


@router.delete("/api/v1/files/{file_id}", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def delete_file(file_id: uuid.UUID, request: Request) -> dict[str, bool]:
    principal = _principal(request)
    _chat(request).delete_file(_tenant(principal), uuid.UUID(principal.id), file_id)
    return {"deleted": True}


@router.get("/api/v1/runs", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use", repository_read=True)
async def list_runs(
    pages: ConversationPagesDep, query: Annotated[ListQuery, Query()]
) -> dict[str, object]:
    return await _list_page(pages, query, "runs")


async def _may_act_for(identity: Any, principal: Principal, user_id: uuid.UUID) -> bool:
    """Whether this caller may start a run as another person.

    Only a service account whose own record allows it (set by an administrator), and only
    for an active person of the same workspace. What the request says is not enough: any
    key could say it.
    """
    if principal.kind != "service_account":
        return False
    try:
        account = await identity.store.get_service_account(uuid.UUID(principal.id))
    except ValueError:
        return False
    if account is None or account.status != "active" or not account.allow_on_behalf_of:
        return False
    person = await identity.store.get_user(user_id)
    return person is not None and person.status == "active"


@router.post(
    "/api/v1/runs", status_code=202, dependencies=[Depends(require_permission("chat:use"))]
)
@expose(public=False, permission="chat:use")
async def create_run(body: RunBody, request: Request, identity: IdentityDep) -> dict[str, object]:
    principal = _principal(request)
    allowed = body.allow_on_behalf_of
    if body.on_behalf_of_user_id is not None:
        allowed = allowed and await _may_act_for(identity, principal, body.on_behalf_of_user_id)
    return _chat(request).create_api_run(
        _tenant(principal),
        uuid.UUID(principal.id),
        body.agent_id,
        body.text,
        callback_url=body.callback_url,
        on_behalf_of=body.on_behalf_of_user_id,
        allow_on_behalf=allowed,
        permissions=sorted(principal.permissions),
        attachment_ids=body.attachment_ids,
        file_ids=body.file_ids,
        collection_ids=body.collection_ids,
        document_ids=body.document_ids,
        task_template=body.task_template or "",
        items=[item.model_dump() if isinstance(item, MessageItem) else item for item in body.items],
        response_format=body.response_format,
    )


@router.get("/api/v1/runs/{run_id}", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def get_run(run_id: uuid.UUID, request: Request) -> dict[str, object]:
    principal = _principal(request)
    from ar_domain.durable.hydrate import reload_run  # noqa: PLC0415

    await reload_run(_chat(request), run_id)
    from ar_domain.runs.service import trace_links  # noqa: PLC0415

    return trace_links(_chat(request).get_run(_tenant(principal), run_id))


@router.get("/api/v1/runs/{run_id}/steps", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def list_steps(run_id: uuid.UUID, request: Request) -> dict[str, object]:
    principal = _principal(request)
    return _page(_chat(request).list_steps(_tenant(principal), run_id))


@router.get(
    "/api/v1/runs/{run_id}/tool-calls", dependencies=[Depends(require_permission("chat:use"))]
)
@expose(public=False, permission="chat:use")
async def tool_calls(run_id: uuid.UUID, request: Request) -> dict[str, object]:
    from ar_api.principal import content_hidden  # noqa: PLC0415

    content_hidden(request)
    principal = _principal(request)
    service = _chat(request)
    service.get_run(_tenant(principal), run_id)
    from ar_domain.tools.views import list_calls  # noqa: PLC0415

    return _page(list_calls(service, _tenant(principal), run_id=run_id))


@router.get(
    "/api/v1/runs/{run_id}/children", dependencies=[Depends(require_permission("chat:use"))]
)
@expose(public=False, permission="chat:use")
async def child_runs(run_id: uuid.UUID, request: Request) -> dict[str, object]:
    principal = _principal(request)
    return _page(_chat(request).list_children(_tenant(principal), run_id))


@router.post("/api/v1/runs/{run_id}:input", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def run_input(run_id: uuid.UUID, request: Request) -> dict[str, object]:
    principal = _principal(request)
    raw = await request.body()
    text = ""
    if raw:
        import orjson  # noqa: PLC0415

        loaded = orjson.loads(raw)
        if isinstance(loaded, dict):
            text = str(loaded.get("text") or "")
    return _chat(request).submit_input(_tenant(principal), uuid.UUID(principal.id), run_id, text)


@router.get(
    "/api/v1/conversations/{conversation_id}/summary",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def conversation_summary(conversation_id: uuid.UUID, request: Request) -> dict[str, object]:
    from ar_domain.conversations.summary import read_summary  # noqa: PLC0415

    principal = _principal(request)
    return read_summary(_chat(request), _tenant(principal), conversation_id)


@router.post(
    "/api/v1/conversations/{conversation_id}/summary:refresh",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def refresh_conversation_summary(
    conversation_id: uuid.UUID, request: Request
) -> dict[str, object]:
    from ar_domain.conversations.summary import refresh_summary  # noqa: PLC0415

    principal = _principal(request)
    return refresh_summary(_chat(request), _tenant(principal), conversation_id)


@router.post("/api/v1/runs/{run_id}:resume", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def resume_run(run_id: uuid.UUID, request: Request) -> dict[str, object]:
    import asyncio  # noqa: PLC0415

    principal = _principal(request)
    service = _chat(request)
    view = service.resume_run(_tenant(principal), uuid.UUID(principal.id), run_id)
    pending = [task for task in service.tasks if not task.done()]
    if pending:
        await asyncio.gather(*pending)
    return view


@router.post("/api/v1/runs/{run_id}:cancel", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def cancel_run(run_id: uuid.UUID, request: Request) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    run = service.get_run(_tenant(principal), run_id)
    if str(run.get("user_id")) != principal.id:
        raise NotFoundError()
    if run.get("status") in {"completed", "failed", "cancelled"}:
        raise ArError(ErrorCode.INVALID_STATE, "run is not active")
    # The service records the cancel and signals the workflow. Awaiting the signal
    # here surfaces a dead frontend; the flag is what the next step reads.
    view = service.cancel_run(_tenant(principal), uuid.UUID(principal.id), run_id)
    handle_for = getattr(service.temporal_client, "get_workflow_handle", None)
    workflow_id = run.get("temporal_workflow_id") or f"run-{run_id}"
    if callable(handle_for) and service.temporal_client is not None:
        try:
            await handle_for(str(workflow_id)).signal("cancel")
        except RPCError as exc:
            from ar_domain.durable.hydrate import reload_run  # noqa: PLC0415

            await reload_run(service, run_id)
            current = service.get_run(_tenant(principal), run_id)
            if current.get("status") not in {"completed", "failed", "cancelled"}:
                raise UnavailableError("The agent could not be stopped. Please try again.") from exc
            return current
    return view


@router.get("/api/v1/runs/{run_id}/events", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def run_events(run_id: uuid.UUID, request: Request) -> StreamingResponse:
    principal = _principal(request)
    service = _chat(request)
    from ar_domain.durable.hydrate import reload_run  # noqa: PLC0415

    await reload_run(service, run_id)
    service.get_run(_tenant(principal), run_id)
    gate = getattr(request.app.state, "sse_gate", None)
    if gate is not None:
        if not await gate.acquire(principal.id, 20):
            raise ArError(ErrorCode.RATE_LIMITED, "too many streams")
    elif not service.acquire_sse(principal.id, 20):
        raise ArError(ErrorCode.RATE_LIMITED, "too many streams")
    from ar_domain.runs.event_bus import last_event_seq  # noqa: PLC0415

    after = last_event_seq(
        request.headers.get("last-event-id"), request.query_params.get("after_seq")
    )

    async def frames() -> AsyncIterator[bytes]:
        try:
            async for event in service.iter_events(_tenant(principal), run_id, after):
                yield sse_frame(event)
        finally:
            if gate is not None:
                await gate.release(principal.id)
            else:
                service.release_sse(principal.id)

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class AnswerBody(ApiModel):
    text: str = ""


@router.get("/api/v1/inbox", dependencies=[Depends(require_permission("chat:use"))])
@expose(public=False, permission="chat:use")
async def inbox(request: Request) -> dict[str, object]:
    """Questions and approvals waiting on the signed-in person."""
    principal = _principal(request)
    service = _chat(request)
    from ar_api.actors import actor_from  # noqa: PLC0415
    from ar_domain.approvals.logic import can_decide  # noqa: PLC0415
    from ar_domain.approvals.service import ApprovalBook  # noqa: PLC0415
    from ar_domain.orchestration.ask import list_questions  # noqa: PLC0415

    tenant_id = _tenant(principal)
    user_id = uuid.UUID(principal.id)
    actor = actor_from(principal)
    questions = [{"type": "question", **row} for row in list_questions(service, tenant_id, user_id)]
    approvals = []
    for row in service.approvals.values():
        if row.get("tenant_id") != tenant_id or row.get("status") != "pending":
            continue
        if str(row.get("requested_for_user_id")) == str(user_id):
            continue
        if not can_decide(service, actor, row):
            continue
        approvals.append({"type": "approval", **ApprovalBook(service).summary(row)})
    return _page([*questions, *approvals])


@router.post(
    "/api/v1/inbox/{question_id}:answer",
    dependencies=[Depends(require_permission("chat:use"))],
)
@expose(public=False, permission="chat:use")
async def answer_inbox(
    question_id: uuid.UUID, body: AnswerBody, request: Request
) -> dict[str, object]:
    principal = _principal(request)
    service = _chat(request)
    from ar_domain.orchestration.ask import question_for_actor  # noqa: PLC0415

    tenant_id = _tenant(principal)
    user_id = uuid.UUID(principal.id)
    row = question_for_actor(service, tenant_id, user_id, question_id)
    run_id = uuid.UUID(str(row["run_id"]))
    return service.submit_input(tenant_id, user_id, run_id, body.text)
