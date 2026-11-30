"""Grounded answers for agents with ``knowledge.auto_retrieve``."""

import uuid
from typing import TYPE_CHECKING

from ar_common.wrapping import wrap_untrusted
from ar_domain.agents.access import Actor
from ar_domain.identity.permissions import PERMISSION_KEYS, SYSTEM_ROLE_PERMISSIONS
from ar_domain.knowledge.book import KnowledgeBook
from ar_domain.knowledge.citations import allocate, content_parts, known_indexes
from ar_domain.knowledge.grounding import apply_grounding

if TYPE_CHECKING:
    from typing import Any

_NO_DOCUMENTS = "The library does not contain the answer to this question."
_NO_MODEL = (
    "This agent retrieves knowledge automatically but has no model connected to write the "
    "answer. Open Models and point the agent's alias at a provider."
)
_GROUNDED_INSTRUCTION = (
    "Answer the question using only the numbered sources below. Cite every claim with its "
    "source number in square brackets, like [1]. If the sources do not answer the question, "
    "say so plainly and do not invent facts or citations."
)


async def compose(store: Any, run: dict[str, object], question: str) -> dict[str, object] | None:
    """Write a grounded answer with the tenant's model when the agent auto-retrieves.

    The retrieved passages are placed in the prompt as untrusted content; the model writes
    the prose and the citations. No model-free text is ever returned as the answer (M38a-T02c).
    """
    definition = _definition(store, run)
    knowledge = definition.get("knowledge") if isinstance(definition, dict) else None
    if not isinstance(knowledge, dict) or knowledge.get("auto_retrieve") is not True:
        return None
    actor = _actor(store, run)
    slugs = {str(item) for item in knowledge.get("collections") or []}
    ids = [
        row["id"]
        for row in store.knowledge_collections.values()
        if row.get("tenant_id") == actor.tenant_id and str(row.get("slug")) in slugs
    ]
    if not ids or not _policy_allows(store, run, question, ids):
        return _pack(_NO_DOCUMENTS, [], definition, question)
    from ar_domain.knowledge.book import _whole_number  # noqa: PLC0415

    top_k = _whole_number(knowledge.get("top_k", knowledge.get("topK")), 8)
    raw_bar = knowledge.get("min_score")
    min_score = float(raw_bar) if isinstance(raw_bar, int | float) else None
    found = KnowledgeBook(store).search(
        actor,
        {
            "query": question,
            "collection_ids": ids,
            "top_k": min(top_k, 20),
            "min_score": min_score,
        },
    )
    hits = found.get("hits") if isinstance(found.get("hits"), list) else []
    if not found.get("answerable"):
        return _pack(_NO_DOCUMENTS, [], definition, question)
    found_hits = [hit for hit in hits if isinstance(hit, dict)]  # type: ignore[attr-defined]
    citations = allocate(found_hits)
    from ar_domain.knowledge.dates import date_note  # noqa: PLC0415

    passages = [
        f"[{item['index']}]{date_note(hit)} {str(item.get('snippet') or '').strip()}"
        for item, hit in zip(citations, found_hits, strict=True)
        if str(item.get("snippet") or "").strip()
    ]
    if not passages:
        return _pack(_NO_DOCUMENTS, [], definition, question)
    answer = await _model_answer(store, run, question, passages)
    if answer is None:
        return _pack(_NO_MODEL, [], definition, question)
    return _pack(answer, citations, definition, question)


async def _model_answer(
    store: Any, run: dict[str, object], question: str, passages: list[str]
) -> str | None:
    """Write the grounded answer with the alias the agent runs on, or ``None`` with no model."""
    from ar_domain.tools.agent_loop import model_alias_for  # noqa: PLC0415

    owner = uuid.UUID(str(run["tenant_id"]))
    alias = model_alias_for(store, run)
    call = store._completion_call(owner, alias)
    if call is None:
        return None
    await store._ensure_provider_key(owner, alias)
    model, headers, timeout_s = call
    url = store._completion_url_for(owner, alias, headers)
    sources = wrap_untrusted(source="knowledge", content="\n".join(passages))
    system = f"{_GROUNDED_INSTRUCTION}\n\n{sources}"
    answer: str | None = await store._remote_completion(
        question,
        system,
        model=model,
        headers=headers,
        timeout_s=timeout_s,
        options=store.request_options(owner, alias),
        url=url,
        supplied=callable(getattr(store, "_alias_target", None))
        and store._alias_target(owner, alias) is not None,
    )
    return answer


def _pack(
    text: str,
    citations: list[dict[str, object]],
    definition: dict[str, object],
    question: str,
) -> dict[str, object]:
    output = definition.get("output") if isinstance(definition.get("output"), dict) else {}
    mode = str(output.get("grounding") or "off") if isinstance(output, dict) else "off"
    visible, report = apply_grounding(text, known_indexes(citations), mode=mode)
    parts = content_parts(visible, citations)
    if report is not None:
        report["sources"] = citations
        report["question"] = question[:200]
        parts.append({"type": "grounding", "report": report})
    return {"text": visible, "citations": citations, "parts": parts, "report": report}


def _definition(store: Any, run: dict[str, object]) -> dict[str, object]:
    version_id = run.get("agent_version_id")
    version = store.versions.get(version_id) if isinstance(version_id, uuid.UUID) else None
    if not isinstance(version, dict):
        return {}
    definition = version.get("definition")
    return definition if isinstance(definition, dict) else {}


def _actor(store: Any, run: dict[str, object]) -> Actor:
    raw_user = run.get("user_id")
    raw_tenant = run.get("tenant_id")
    user_id = raw_user if isinstance(raw_user, uuid.UUID) else uuid.UUID(str(raw_user))
    tenant_id = raw_tenant if isinstance(raw_tenant, uuid.UUID) else uuid.UUID(str(raw_tenant))
    roles = set(getattr(store, "user_roles", {}).get(user_id, set()))
    if "tenant_admin" in roles:
        permissions = PERMISSION_KEYS
    else:
        permissions = set()  # type: ignore[assignment]
        for role in roles:
            permissions.update(SYSTEM_ROLE_PERMISSIONS.get(role, ()))  # type: ignore[attr-defined]
        permissions.add("knowledge:read")  # type: ignore[attr-defined]
    return Actor(tenant_id, user_id, frozenset(permissions), roles=frozenset(roles))


def _policy_allows(store: Any, run: dict[str, object], question: str, ids: list[object]) -> bool:
    version = None
    for row in getattr(store, "tool_versions", {}).values():
        if row.get("qualified_name") == "knowledge.search":
            version = row
            break
    if not isinstance(version, dict):
        return True
    from ar_domain.tools.pipeline import ToolPipeline  # noqa: PLC0415

    outcome = ToolPipeline(store).execute(
        {
            "tenant_id": run.get("tenant_id"),
            "user_id": run.get("user_id"),
            "tool_version_id": version.get("id"),
            "agent_version_id": run.get("agent_version_id"),
            "run_id": run.get("id"),
            "arguments": {"query": question, "collection_ids": [str(item) for item in ids]},
        }
    )
    return outcome.get("status") != "denied"
