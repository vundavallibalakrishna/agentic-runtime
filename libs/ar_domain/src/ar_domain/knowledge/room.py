"""How much a knowledge search may give the model, from the room the model has.

The limits on what reaches the model were fixed numbers sized for a small model: 16
results a search, 2 passages a page, 4,000 tokens a tool result. On a model with a
1,048,576-token window they kept most of what the search found out of the prompt: a
tool result was cut in 88 of 100 website answers, and 54% of the expected facts reached
the model. With 60 results and 4 passages a page, 74% did, for about 18,000 tokens a
search (OQ-219).

A passage cut from a short page often leaves out the line that answers. On a large
window, when a chosen passage comes from a page of at most 8 passages, the rest of that
page is added in order, up to as many passages again as the search returned: facts
reaching the model went from 68% to 75% with 2 passages a page (OQ-220). The tool
result for a large window is 48,000 tokens so the added passages fit.

Each limit now follows the context window of the model the agent answers with, unless
the agent sets its own. A window that is not known keeps the install's settings
(``AR_KNOWLEDGE_TOP_K``, ``AR_KNOWLEDGE_MAX_PASSAGES_PER_DOCUMENT``,
``AR_DOCUMENT_RETRIEVAL_BUDGET``) and the 4,000-token tool result. Results a search never
exceed ``AR_KNOWLEDGE_SEARCH_MAX_HITS``, the operator's ceiling.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any

# (smallest window in tokens, results a search, passages a page, tool-result tokens,
#  characters of passages placed in the prompt before a turn, largest page read whole,
#  first passages of a longer document read with it)
_TIERS: tuple[tuple[int, int, int, int, int, int, int], ...] = (
    (256_000, 60, 4, 48_000, 400_000, 8, 20),
    (64_000, 24, 3, 12_000, 120_000, 4, 6),
)
_SMALL_TOOL_RESULT_TOKENS = 4_000


@dataclass(frozen=True)
class Room:
    """The retrieval limits for one agent's model."""

    top_k: int
    per_document: int
    tool_result_tokens: int
    context_chars: int
    # A chosen passage brings the rest of its document when the document has at most
    # this many passages; 0 adds nothing.
    whole_page_passages: int = 0
    # A chosen passage of a longer document brings that document's first passages (its
    # title page, contents, authors and disclaimers); 0 adds nothing.
    front_passages: int = 0


def room_for(window: int | None) -> Room:
    """The limits for a model with ``window`` tokens; the install's settings when unknown."""
    from ar_common.settings import get_settings  # noqa: PLC0415

    settings = get_settings()
    ceiling = int(settings.knowledge_search_max_hits)
    if isinstance(window, int) and not isinstance(window, bool):
        for least, top_k, per_document, tool_tokens, chars, whole, front in _TIERS:
            if window >= least:
                return Room(min(top_k, ceiling), per_document, tool_tokens, chars, whole, front)
    return Room(
        top_k=min(int(settings.knowledge_top_k), ceiling),
        per_document=int(settings.knowledge_max_passages_per_document),
        tool_result_tokens=_SMALL_TOOL_RESULT_TOKENS,
        context_chars=int(settings.document_retrieval_budget),
    )


def alias_window(store: Any, tenant_id: object, alias: str) -> int | None:
    """The context window of the model an alias resolves to, or None when unknown."""
    finder = getattr(store, "_alias_target", None)
    if not callable(finder) or not alias:
        return None
    try:
        tenant = tenant_id if isinstance(tenant_id, uuid.UUID) else uuid.UUID(str(tenant_id))
    except ValueError:
        return None
    try:
        found = finder(tenant, alias)
    except KeyError, ValueError:
        return None
    if not isinstance(found, tuple) or len(found) < 2 or not isinstance(found[1], dict):
        return None
    raw = found[1].get("context_window")
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else None


def agent_room(store: Any, tenant_id: object, definition: dict[str, object] | None) -> Room:
    """The limits for the model an agent's definition answers with."""
    model = definition.get("model") if isinstance(definition, dict) else None
    alias = str(model.get("alias") or "") if isinstance(model, dict) else ""
    return room_for(alias_window(store, tenant_id, alias))


def whole_page_passages(definition: dict[str, object] | None, room: Room) -> int:
    """The agent's ``knowledge.wholePagePassages`` (0 turns it off), else the room's."""
    knowledge = definition.get("knowledge") if isinstance(definition, dict) else None
    if isinstance(knowledge, dict):
        for name in ("whole_page_passages", "wholePagePassages"):
            raw = knowledge.get(name)
            if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
                return raw
    return room.whole_page_passages


def front_passages(definition: dict[str, object] | None, room: Room) -> int:
    """The agent's ``knowledge.frontPassages`` (0 turns it off), else the room's."""
    knowledge = definition.get("knowledge") if isinstance(definition, dict) else None
    if isinstance(knowledge, dict):
        for name in ("front_passages", "frontPassages"):
            raw = knowledge.get(name)
            if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
                return raw
    return room.front_passages
