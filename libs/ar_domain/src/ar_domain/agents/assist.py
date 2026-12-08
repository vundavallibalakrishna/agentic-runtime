"""Draft an agent definition from a sentence. Spec: docs/03-specs/05-agent-registry.md §3."""

import re
from typing import TYPE_CHECKING, Any

import orjson
from pydantic import ValidationError

from ar_common.errors import ArError, ErrorCode, FieldError
from ar_contracts.definitions import AgentDefinition
from ar_domain.agents.service import AgentLifecycle
from ar_domain.agents.validation import reference_issues, schema_errors, split_issues

if TYPE_CHECKING:
    from ar_domain.agents.access import Actor

_SLUG = re.compile(r"[^a-z0-9]+")


def slug_from(text: str) -> str:
    """A stable slug derived from the instruction."""
    lowered = _SLUG.sub("-", text.lower()).strip("-")
    lowered = re.sub(r"-{2,}", "-", lowered)
    if len(lowered) < 2:
        return "draft-agent"
    return lowered[:63]


def title_from(text: str) -> str:
    words = [word for word in re.split(r"\s+", text.strip()) if word][:8]
    title = " ".join(words).strip(" .")
    return (title[:80] or "New agent").capitalize() if title else "New agent"


def proposal_bundle(description: str, definition: dict[str, object]) -> dict[str, object]:
    """CamelCase bundle fragment. It is not published."""
    slug = slug_from(description)
    return {
        "apiVersion": "agentic-runtime.dev/v1",
        "kind": "Bundle",
        "metadata": {"name": slug},
        "resources": [
            {
                "kind": "Agent",
                "metadata": {"slug": slug, "name": title_from(description)},
                "spec": definition,
            }
        ],
    }


def _loads(text: str) -> dict[str, object] | None:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = orjson.loads(text[start : end + 1])
    except orjson.JSONDecodeError:
        return None
    if isinstance(parsed, dict) and isinstance(parsed.get("resources"), list):
        resources = parsed["resources"]
        first = resources[0] if resources else None
        spec = first.get("spec") if isinstance(first, dict) else None
        if isinstance(spec, dict):
            return {str(key): value for key, value in spec.items()}
    return parsed if isinstance(parsed, dict) else None


def _validate(
    actor: Actor, store: Any, raw: dict[str, object]
) -> tuple[dict[str, object] | None, list[dict[str, object]], list[dict[str, object]]]:
    normalised, schema = schema_errors(raw)
    if normalised is None:
        return (
            None,
            [{"loc": list(item.loc), "msg": item.msg, "type": item.type} for item in schema],
            [],
        )
    issues, _resolved = reference_issues(
        normalised, AgentLifecycle(store).context(actor, warnings=True)
    )
    errors, warnings = split_issues(issues)
    dumped = AgentDefinition.model_validate(normalised).model_dump(by_alias=True, mode="json")
    return (
        dumped,
        [{"loc": list(item.loc), "msg": item.msg, "type": item.type} for item in errors],
        [{"loc": list(item.loc), "msg": item.msg, "type": item.type} for item in warnings],
    )


_BUILDER_SYSTEM = (
    "You turn a plain-language request into an agent definition for Cura Works.\n"
    "Return one JSON object and nothing else, with these keys:\n"
    '- "persona": {"display_name": string of at most 80 characters, "greeting": one sentence}\n'
    '- "instructions": what the agent does, how it answers, and what it must not do\n'
    '- "starter_prompts": two to four short strings a person could click\n'
    '- "model": {"alias": "reasoning"}\n'
    '- "tools": the names of the tools the agent needs, as a list of strings, chosen only '
    "from the TOOLS below and only for what the request asks for\n"
    '- "skills": slugs from the SKILLS below that match the work, or []\n'
    '- "knowledge": {"collections": slugs from the KNOWLEDGE BASES below that match, or []}\n'
    "The parts this workspace has:\n{servers}\n"
    "No markdown fences and no commentary."
)


async def draft_from_description(store: Any, actor: Actor, description: str) -> dict[str, object]:
    """Return a definition the reasoning model wrote.

    The model drafts, and repairs once from the validation errors. There is no scripted
    fallback: if the model is not connected, or nothing it returns validates, this raises
    with the errors (502), because the product never fabricates an agent (M38a-T02d).
    """
    if len(description) > 4000:
        raise ArError(ErrorCode.VALIDATION_FAILED, "description is too long")
    text = await _complete(store, actor, description)
    last_errors: list[dict[str, object]] = []
    for attempt in range(2):
        parsed = _loads(text)
        if parsed is not None:
            parsed = _named_tools(store, actor, parsed)
        if parsed is None:
            last_errors = [{"msg": "model output was not JSON", "type": "validation_failed"}]
        else:
            try:
                definition, errors, warnings = _validate(actor, store, parsed)
            except ValidationError:
                definition, errors, warnings = None, [{"msg": "definition is invalid"}], []
            if definition is not None and not errors:
                return {
                    "definition": definition,
                    "rationale": "Drafted with the reasoning model from your description.",
                    "warnings": warnings,
                }
            last_errors = errors or last_errors
        if attempt == 0:
            text = await _complete(store, actor, description, errors=last_errors, previous=text)
    raise ArError(
        ErrorCode.UPSTREAM_ERROR,
        "the model did not return a valid agent",
        errors=[_field_error(item) for item in last_errors],
    )


def _field_error(item: dict[str, object]) -> FieldError:
    raw_loc = item.get("loc")
    loc = [str(part) for part in raw_loc] if isinstance(raw_loc, list) else []
    return FieldError(
        loc=loc,
        msg=str(item.get("msg") or ""),
        type=str(item.get("type") or "validation_failed"),
    )


async def _complete(
    store: Any,
    actor: Actor,
    description: str,
    *,
    errors: list[dict[str, object]] | None = None,
    previous: str = "",
) -> str:
    """One reasoning-model draft. Raises when no model is connected to write it."""
    completion = getattr(store, "_completion_call", None)
    model_unavailable = ArError(
        ErrorCode.UPSTREAM_ERROR,
        "Connect a model to the reasoning alias in Models to draft an agent from a description.",
    )
    if completion is None:
        raise model_unavailable
    ensure_key = getattr(store, "_ensure_provider_key", None)
    if ensure_key is not None:
        await ensure_key(actor.tenant_id, "reasoning")
    call = completion(actor.tenant_id, "reasoning")
    if call is None:
        raise model_unavailable
    model, headers, timeout_s = call
    return await _ask_model(
        store,
        actor,
        description,
        model=model,
        headers=headers,
        timeout_s=timeout_s,
        errors=errors,
        previous=previous,
    )


def _named_tools(store: Any, actor: Actor, parsed: dict[str, object]) -> dict[str, object]:
    """The model's tool names as definition bindings, keeping only tools that exist here.

    The model names individual tools; a definition groups them by server. A name the
    workspace does not have is dropped, so a draft never grants a tool it cannot use.
    """
    from ar_domain.agents.suggest import bindings, catalogue  # noqa: PLC0415

    raw = parsed.get("tools")
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        return parsed
    found = catalogue(store, actor)
    named = [str(item) for item in raw if str(item) in found.tools]
    knowledge = parsed.get("knowledge")
    collections = knowledge.get("collections") if isinstance(knowledge, dict) else None
    if isinstance(knowledge, dict) and isinstance(collections, list):
        knowledge["collections"] = [slug for slug in collections if str(slug) in found.collections]
    skills = parsed.get("skills")
    if isinstance(skills, list):
        parsed["skills"] = [slug for slug in skills if str(slug) in found.skills]
    return {**parsed, "tools": bindings(named, found)}


async def _ask_model(
    store: Any,
    actor: Actor,
    description: str,
    *,
    model: str,
    headers: dict[str, str],
    timeout_s: float,
    errors: list[dict[str, object]] | None,
    previous: str,
) -> str:
    """One chat completion against the tenant's reasoning model. Errors become text."""
    import httpx  # noqa: PLC0415

    from ar_domain.agents.suggest import catalogue, catalogue_text, shortlist  # noqa: PLC0415

    found = catalogue(store, actor)
    parts = catalogue_text(found, shortlist(store, actor, found, description))
    system = _BUILDER_SYSTEM.replace("{servers}", parts)
    user = f"Create an agent that does this:\n{description.strip()}"
    if errors:
        user = (
            f"{user}\n\nYour previous answer failed validation:\n"
            f"{orjson.dumps(errors).decode()}\n\nPrevious answer:\n{previous[:4000]}\n\n"
            "Return the corrected JSON object only."
        )
    body: dict[str, object] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": 2000,
    }
    from ar_domain.models.options import apply_request_options  # noqa: PLC0415

    options_for = getattr(store, "request_options", None)
    options = options_for(actor.tenant_id, "reasoning") if callable(options_for) else {}
    apply_request_options(body, options)
    url = store._completion_url_for(actor.tenant_id, "reasoning", headers)
    from ar_common.internal_http import async_post  # noqa: PLC0415

    try:
        response = await async_post(
            url,
            json=body,
            headers=headers,
            timeout_s=max(timeout_s, 30.0),
            supplied=callable(getattr(store, "_alias_target", None))
            and store._alias_target(actor.tenant_id, "reasoning") is not None,
        )
    except httpx.HTTPError:
        return "The model provider did not answer."
    if response.status_code >= 300:
        return "The model provider returned an error."
    from ar_domain.models.logic import completion_text  # noqa: PLC0415

    return completion_text(response.json()) or ""
