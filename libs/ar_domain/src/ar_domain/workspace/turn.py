"""Build the model prompt for one live turn.

History and the rolling summary come from the conversation. Memory facts that
were recalled are already in that prompt. This module adds a matched skill and
the knowledge passages that fit the character budget, and records both on the run.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from ar_common.wrapping import wrap_untrusted
from ar_domain.agents.access import Actor
from ar_domain.identity.permissions import PERMISSION_KEYS
from ar_domain.models.embedding import EmbeddingFailedError, EmbeddingUnconfiguredError
from ar_domain.prompts.assembler import build_prompt
from ar_domain.skills.match import match_skill

if TYPE_CHECKING:
    from typing import Any

_LIBRARY_MISS = (
    "The library does not contain the answer to this question. "
    "Say that in those words. Do not invent a citation, a page number, or an answer "
    "from knowledge that was not retrieved."
)
_NO_LIBRARY = (
    "No knowledge base is attached to this turn. "
    "If the question depends on the user's documents, say you do not have them. "
    "Do not invent a citation, a page number, or a private code."
)


def has_grounding(definition: dict[str, object]) -> bool:
    """True when the agent has a knowledge base or at least one skill."""
    return bool(_collection_ids(None, definition)) or bool(_skill_names(definition))


async def ground_run(store: Any, run: dict[str, object], user_text: str) -> None:
    """Attach retrieval and a loaded skill to the run and to its system prompt."""
    definition = _definition(store, run)
    if definition is None:
        return
    skill = match_skill(store, run, definition, user_text)
    retrieval = await _retrieve(store, run, definition, user_text)
    if skill is not None:
        run["loaded_skill"] = {
            "slug": skill["slug"],
            "name": skill["name"],
            "reason": skill["reason"],
            "version": skill.get("version"),
        }
    if retrieval is not None:
        run["retrieval"] = retrieval["trace"]
    _append_system(run, definition, skill, retrieval)


def opening_messages(
    run: dict[str, object], definition: dict[str, object], user_text: str
) -> list[dict[str, object]]:
    """The messages a turn starts with.

    A chat turn has its prompt prepared, with history, memory and compaction. A run that
    starts without one, such as a child run another agent called, gets the same system
    blocks from the same builder: platform rules, tool guidance, the agent's
    instructions and its output schema.
    """
    prepared = run.get("prompt_messages")
    if isinstance(prepared, list) and prepared:
        return [dict(item) for item in prepared if isinstance(item, dict)]
    bundle = build_prompt(
        {
            "definition": definition,
            "user_text": user_text,
            "agent_settings": str(run.get("agent_settings") or ""),
        }
    )
    return [dict(item) for item in bundle.messages]


def citation_parts(retrieval: object, answer: str | None = None) -> list[dict[str, object]]:
    """Citation cards for the passages the run placed before the model.

    Passages are numbered once per run, those placed in the prompt first and those a
    search found later after them. When ``answer`` cites any of them with ``[n]``, the
    cards are the ones it cites (spec 07 §Citations); an answer that cites none gets a
    card for each passage it was given, so a reader still sees its sources.
    """
    if not isinstance(retrieval, dict):
        return []
    hits = retrieval.get("hits")
    if not isinstance(hits, list):
        return []
    from ar_domain.knowledge.grounding import cited_indexes  # noqa: PLC0415

    cited = {index for index in cited_indexes(answer or "") if 1 <= index <= len(hits)}
    parts: list[dict[str, object]] = []
    for index, hit in enumerate(hits, start=1):
        if not isinstance(hit, dict) or (cited and index not in cited):
            continue
        document_id = str(hit.get("document_id") or "")
        anchor = str(hit.get("anchor") or "")
        library_id = str(hit.get("library_document_id") or "")
        # A passage of a library document opens in the library. One read from an address,
        # such as a page of a website, opens at that address.
        uri = f"/documents/{library_id}#{anchor}" if library_id and anchor else ""
        uri = uri or str(hit.get("uri") or "")
        parts.append(
            {
                "type": "citation_ref",
                "index": index,
                "citation": {
                    "index": index,
                    "title": hit.get("title") or "Source",
                    "snippet": hit.get("snippet") or "",
                    "uri": uri or str(hit.get("anchor") or ""),
                    "document_id": library_id or document_id,
                    "anchor": anchor,
                    "page": hit.get("page"),
                },
            }
        )
    return parts


async def _retrieve(
    store: Any, run: dict[str, object], definition: dict[str, object], user_text: str
) -> dict[str, object] | None:
    from ar_domain.knowledge.members import retrieve  # noqa: PLC0415

    tenant = run.get("tenant_id")
    user = run.get("user_id")
    if not isinstance(tenant, uuid.UUID) or not isinstance(user, uuid.UUID):
        return None
    from ar_domain.runs.request import asked  # noqa: PLC0415

    named = asked(run, "collection_ids")
    slugs = _collection_slugs(definition)
    from ar_domain.documents.binding import scoped_documents  # noqa: PLC0415

    # A turn limited to some documents searches the collections they are in, when it
    # names no collection itself, and nothing outside those documents.
    scope = scoped_documents(store, run)
    if scope and not named:
        documents = getattr(store, "knowledge_documents", {})
        named = list(
            {
                str(row.get("collection_id"))
                for row in (documents.get(item) for item in scope)
                if isinstance(row, dict)
            }
        )
    ids = [
        row["id"]
        for row in getattr(store, "knowledge_collections", {}).values()
        if isinstance(row, dict)
        and row.get("tenant_id") == tenant
        and isinstance(row.get("id"), uuid.UUID)
        and (
            (isinstance(named, list) and str(row.get("id")) in {str(item) for item in named})
            or (not named and str(row.get("slug")) in slugs)
        )
    ]
    if not ids:
        if not named and not slugs:
            return None
        return {"hits": [], "trace": {"query": user_text[:500], "hits": [], "used_chars": 0}}
    from ar_domain.knowledge.threshold import retrieval_bar  # noqa: PLC0415

    actor = Actor(tenant, user, PERMISSION_KEYS)
    from ar_domain.knowledge.room import (  # noqa: PLC0415
        agent_room,
        front_passages,
        whole_page_passages,
    )

    # What the agent leaves unset follows the context window of the model it answers with.
    room = agent_room(store, tenant, definition)
    try:
        return await retrieve(
            store,
            actor,
            ids,
            user_text,
            top_k=_optional_int(definition, "top_k", "topK") or room.top_k,
            min_score=retrieval_bar(store, tenant, definition),
            earlier=earlier_user_turns(store, run, _context_turns(definition)),
            candidate_k=_optional_int(definition, "candidate_k", "candidateK"),
            max_passages_per_document=_optional_int(
                definition, "max_per_document", "maxPerDocument"
            )
            or room.per_document,
            context_chars=_optional_int(definition, "context_chars", "contextChars")
            or room.context_chars,
            plan=_wants_plan(definition),
            planner_alias=_planner_alias(store, tenant, definition),
            whole_page_passages=whole_page_passages(definition, room),
            front_passages=front_passages(definition, room),
            pinned_documents=_pinned_documents(definition),
            document_ids=scope or None,
        )
    except (EmbeddingUnconfiguredError, EmbeddingFailedError) as exc:
        detail = str(exc.detail or exc)
        emit = getattr(store, "_emit", None)
        if callable(emit):
            emit(
                run,
                "warning",
                {"code": "embedding_unconfigured", "message": detail},
            )
        return {
            "hits": [],
            "trace": {
                "query": user_text[:500],
                "hits": [],
                "used_chars": 0,
                "error": detail,
                "code": "embedding_unconfigured",
            },
        }


def earlier_user_turns(store: Any, run: dict[str, object], count: int) -> list[str]:
    """The last ``count`` things the person said in this conversation before this turn."""
    if count <= 0:
        return []
    conversation = run.get("conversation_id")
    current = run.get("input_message_id")
    messages = getattr(store, "messages", {})
    if conversation is None or not isinstance(messages, dict):
        return []
    rows = [
        message
        for message in messages.values()
        if isinstance(message, dict)
        and message.get("conversation_id") == conversation
        and message.get("id") != current
        and message.get("role") == "user"
        and message.get("status") in {None, "completed"}
        and message.get("scope") != "run"
        and str(message.get("text") or "").strip()
    ]
    rows.sort(key=lambda item: str(item.get("created_at") or ""))
    return [str(message.get("text")).strip() for message in rows[-count:]]


def _context_turns(definition: dict[str, object]) -> int:
    knowledge = definition.get("knowledge")
    if not isinstance(knowledge, dict):
        return 2
    raw = knowledge.get("context_turns", knowledge.get("contextTurns", 2))
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else 2


def _append_system(
    run: dict[str, object],
    definition: dict[str, object],
    skill: dict[str, object] | None,
    retrieval: dict[str, object] | None,
) -> None:
    messages = run.get("prompt_messages")
    if not isinstance(messages, list) or not messages:
        messages = [{"role": "system", "content": str(definition.get("instructions") or "")}]
        run["prompt_messages"] = messages
    system = messages[0] if isinstance(messages[0], dict) else {"role": "system", "content": ""}
    if system.get("role") != "system":
        system = {"role": "system", "content": ""}
        messages.insert(0, system)
    extra: list[str] = []
    if skill is not None:
        extra.append(
            f"The '{skill['name']}' skill looks relevant ({skill['reason']}). "
            "Load it with skills.load to follow its instructions."
        )
    hits = retrieval.get("hits") if isinstance(retrieval, dict) else None
    trace = retrieval.get("trace") if isinstance(retrieval, dict) else None
    retrieval_error = trace.get("error") if isinstance(trace, dict) else None
    if retrieval_error:
        extra.append(
            "Knowledge retrieval failed: "
            + str(retrieval_error)
            + " Do not invent passages, citations, or page numbers."
        )
    elif isinstance(hits, list) and hits:
        from ar_domain.knowledge.dates import date_note  # noqa: PLC0415

        blocks = []
        for index, hit in enumerate(hits, start=1):
            if not isinstance(hit, dict):
                continue
            text = str(hit.get("text") or hit.get("snippet") or "")
            anchor = hit.get("anchor") or ""
            page = hit.get("page") or ""
            dated = date_note(hit)
            blocks.append(
                f"[{index}] {hit.get('title')}{dated} anchor={anchor} page={page}\n{text}"
            )
        wrapped = wrap_untrusted(source="knowledge", content="\n\n".join(blocks))
        extra.append(
            "Answer from the knowledge passages. After each claim, cite the number of the "
            "passage it comes from in brackets, like [2]. Passages a search finds later "
            "carry their own numbers; cite those the same way. "
            "If the passages do not contain the answer, say it was not found.\n"
            f"{wrapped}"
        )
    elif isinstance(retrieval, dict) and _collection_slugs(definition):
        extra.append(_LIBRARY_MISS)
    else:
        extra.append(_NO_LIBRARY)
    rule = closing_rules(definition)
    if rule:
        # Last, after the passages and right before the question: a rule at the top of a
        # long prompt was ignored (26 of 36 answers ran past a 120-word limit).
        extra.append(rule)
    if extra:
        system["content"] = str(system.get("content") or "") + "\n\n" + "\n\n".join(extra)


def max_words(definition: dict[str, object] | None) -> int | None:
    """``output.maxWords`` when the agent sets one."""
    output = definition.get("output") if isinstance(definition, dict) else None
    raw = output.get("max_words", output.get("maxWords")) if isinstance(output, dict) else None
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else None


def answer_rules(definition: dict[str, object] | None) -> list[str]:
    """``output.answerRules`` when the agent sets them."""
    output = definition.get("output") if isinstance(definition, dict) else None
    raw = (
        output.get("answer_rules", output.get("answerRules")) if isinstance(output, dict) else None
    )
    if not isinstance(raw, list):
        return []
    return [" ".join(str(item).split()) for item in raw if str(item).strip()][:10]


def closing_rules(definition: dict[str, object] | None) -> str:
    """What the model reads last: the agent's answer rules, then the length rule.

    The agent's instructions come first in a long prompt, and the passages after them; a
    small model followed rules stated there much less often (an old page's job title
    stated as current, a legal verdict despite "do not give legal advice"). The rules the
    agent names are repeated here, next to the question.
    """
    parts: list[str] = []
    rules = answer_rules(definition)
    if rules:
        parts.append(
            "Before you answer, keep to these rules:\n" + "\n".join(f"- {r}" for r in rules)
        )
    length = length_rule(definition)
    if length:
        parts.append(length)
    return "\n\n".join(parts)


def length_rule(definition: dict[str, object] | None) -> str:
    """The answer-length rule the model reads last, or empty when the agent sets none."""
    words = max_words(definition)
    if words is None:
        return ""
    return (
        f"Length: your answer is at most {words} words. Lead with the direct answer and keep "
        "each citation. Cover every part the question asks for. When that does not fit, "
        "compress the wording rather than dropping a part, and say explicitly what you left out."
    )


def _definition(store: Any, run: dict[str, object]) -> dict[str, object] | None:
    version_id = run.get("agent_version_id")
    version = store.versions.get(version_id) if isinstance(version_id, uuid.UUID) else None
    if not isinstance(version, dict):
        return None
    definition = version.get("definition")
    return definition if isinstance(definition, dict) else None


def _wants_plan(definition: dict[str, object]) -> bool:
    from ar_domain.knowledge.planning import wants_plan  # noqa: PLC0415

    return wants_plan(definition)


def _planner_alias(store: Any, tenant_id: uuid.UUID, definition: dict[str, object]) -> str:
    from ar_domain.knowledge.planning import planner_alias  # noqa: PLC0415

    return planner_alias(store, tenant_id, definition)


def _optional_int(definition: dict[str, object], *names: str) -> int | None:
    """A positive integer from ``knowledge``, or None when the agent leaves the default."""
    knowledge = definition.get("knowledge")
    if not isinstance(knowledge, dict):
        return None
    for name in names:
        raw = knowledge.get(name)
        if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
            return raw
    return None


def _pinned_documents(definition: dict[str, object]) -> list[str]:
    """The documents the agent reads with every question (``knowledge.pinnedDocuments``)."""
    knowledge = definition.get("knowledge")
    if not isinstance(knowledge, dict):
        return []
    raw = knowledge.get("pinned_documents", knowledge.get("pinnedDocuments"))
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in raw if isinstance(item, str) and item.strip()]


def _collection_slugs(definition: dict[str, object]) -> set[str]:
    knowledge = definition.get("knowledge")
    if not isinstance(knowledge, dict):
        return set()
    raw = knowledge.get("collections") or []
    if not isinstance(raw, list):
        return set()
    return {str(item) for item in raw if str(item).strip()}


def _collection_ids(store: object, definition: dict[str, object]) -> set[str]:
    del store
    return _collection_slugs(definition)


def _skill_names(definition: dict[str, object]) -> list[str]:
    raw = definition.get("skills")
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item).strip()]
