"""Suggest an agent's tools, connectors, skills and knowledge bases from its instructions.

Spec: docs/03-specs/05-agent-registry.md §3b.

A person writes what the agent should do; they may not know which of the workspace's many
tools that takes. The workspace's reasoning model reads the instructions against a
catalogue of what this workspace really has, and proposes a short list with a reason for
each. Nothing is applied here: the person reviews and ticks. Every name the model returns
is checked against the catalogue, so a suggestion never names something that does not
exist.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import orjson

from ar_common.errors import ArError, ErrorCode, ValidationFailedError

if TYPE_CHECKING:
    from ar_domain.agents.access import Actor

MAX_INSTRUCTIONS = 8000
# How many tools the model is shown: the best matches for the instructions. Enough to
# cover a real agent; few enough that the prompt stays small with a hundred connector tools.
SHORTLIST = 60
# Tools that are part of how every agent runs, not something a person grants.
_NOT_OFFERED = ("sandbox.", "session.", "conversations.", "context.")
_WRITES = {"W1", "W2", "W3"}
_ASKS_APPROVAL = {"W2", "W3"}
_ALIAS = "reasoning"
_STEP = "suggest_setup"

_SCHEMA: dict[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["tools", "skills", "collections", "missing"],
    "properties": {
        "tools": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "reason"],
                "properties": {"name": {"type": "string"}, "reason": {"type": "string"}},
            },
        },
        "skills": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["slug", "reason"],
                "properties": {"slug": {"type": "string"}, "reason": {"type": "string"}},
            },
        },
        "collections": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["slug", "reason"],
                "properties": {"slug": {"type": "string"}, "reason": {"type": "string"}},
            },
        },
        "missing": {"type": "array", "items": {"type": "string"}},
    },
}


@dataclass
class Catalogue:
    """What this workspace has that an agent may be given, as the person may grant it."""

    tools: dict[str, dict[str, object]] = field(default_factory=dict)
    skills: dict[str, dict[str, object]] = field(default_factory=dict)
    collections: dict[str, dict[str, object]] = field(default_factory=dict)


def catalogue(store: Any, actor: Actor) -> Catalogue:
    """The tools, connector tools, skills and knowledge bases this person may give an agent.

    Tools come from approved, enabled servers; connector tools from the connector catalogue,
    each marked whether this workspace has it connected; skills that are published;
    knowledge bases the person can see.
    """
    from ar_domain.agents.service import AgentLifecycle  # noqa: PLC0415
    from ar_domain.tools.registry import ToolRegistry  # noqa: PLC0415

    found = Catalogue()
    servers = AgentLifecycle(store)._approved_servers(actor.tenant_id)
    for row in ToolRegistry(store).list_tools(actor):
        name = str(row.get("qualified_name") or "")
        server = row.get("server") if isinstance(row.get("server"), dict) else {}
        slug = str(server.get("slug") or "") if isinstance(server, dict) else ""
        if (
            not name
            or row.get("disabled")
            or slug not in servers
            or slug == "connectors"
            or name.startswith(_NOT_OFFERED)
        ):
            continue
        found.tools[name] = {
            "name": name,
            "server": slug,
            "tool": name.split(".", 1)[-1],
            "title": str(row.get("title") or ""),
            "description": str(row.get("description") or ""),
            "risk_class": str(row.get("risk_class") or "R0"),
            "connector": None,
        }
    if "connectors" in servers:
        _connector_tools(store, actor, found)
    _skills(store, actor, found)
    _collections(store, actor, found)
    return found


def _connector_tools(store: Any, actor: Actor, found: Catalogue) -> None:
    from ar_domain.connectors.catalog import CONNECTORS  # noqa: PLC0415
    from ar_domain.proof import offered_to_model  # noqa: PLC0415

    for connector in CONNECTORS:
        for tool in connector.tools:
            name = f"connectors.{tool.name}"
            found.tools[name] = {
                "name": name,
                "server": "connectors",
                "tool": tool.name,
                "title": tool.title,
                "description": tool.description,
                "risk_class": tool.risk,
                "connector": connector.slug,
                "connector_name": connector.name,
                "ready": offered_to_model(name, store, actor.tenant_id),
            }


def _skills(store: Any, actor: Actor, found: Catalogue) -> None:
    from ar_domain.skills.book import SkillBook  # noqa: PLC0415

    try:
        rows = SkillBook(store).list_skills(actor, status="published")
    except ArError:
        return
    for row in rows:
        slug = str(row.get("slug") or "")
        if slug:
            found.skills[slug] = {
                "slug": slug,
                "name": str(row.get("name") or slug),
                "description": str(row.get("description") or ""),
            }


def _collections(store: Any, actor: Actor, found: Catalogue) -> None:
    from ar_domain.knowledge.book import KnowledgeBook  # noqa: PLC0415

    try:
        rows = KnowledgeBook(store).list_collections(actor)
    except ArError:
        return
    for row in rows:
        slug = str(row.get("slug") or "")
        if slug:
            found.collections[slug] = {
                "slug": slug,
                "name": str(row.get("name") or slug),
                "description": str(row.get("description") or ""),
            }


def shortlist(store: Any, actor: Actor, found: Catalogue, instructions: str) -> list[str]:
    """The tools most likely to matter for these instructions, best first.

    The best matches by meaning and words, then every tool of a connector the instructions
    name or that already has a tool on the list: a connector's tools work together (a
    mailbox needs "list" as well as "read"), and a product named outright ("Zendesk") must
    be offered even when its tools' wording does not match the instructions.
    """
    from ar_domain.tools.search import rank_tools  # noqa: PLC0415

    ranked, _how = rank_tools(store, actor.tenant_id, instructions, list(found.tools.values()))
    names = [str(tool["name"]) for _score, tool in ranked[:SHORTLIST]]
    asked = _words(instructions)
    wanted = {
        str(tool["connector"])
        for tool in found.tools.values()
        if tool.get("connector")
        and (
            str(tool["name"]) in names
            or _words(str(tool.get("connector_name") or "")) <= asked
            or str(tool["connector"]) in asked
        )
    }
    for name, tool in found.tools.items():
        if tool.get("connector") in wanted and name not in names:
            names.append(name)
    return names


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


def catalogue_text(found: Catalogue, names: list[str]) -> str:
    """The parts a model is shown, one line each: name, what it does, and its kind."""
    lines = ["TOOLS"]
    for name in names:
        tool = found.tools[name]
        risk = str(tool["risk_class"])
        kind = "writes or sends" if risk in _WRITES else "reads"
        where = f", connector {tool['connector_name']}" if tool.get("connector") else ""
        lines.append(f"- {name} ({kind}{where}): {_short(tool['description'])}")
    lines.append("SKILLS")
    lines.extend(
        f"- {slug}: {item['name']}. {_short(item['description'])}"
        for slug, item in found.skills.items()
    )
    if not found.skills:
        lines.append("- none")
    lines.append("KNOWLEDGE BASES")
    lines.extend(
        f"- {slug}: {item['name']}. {_short(item['description'])}"
        for slug, item in found.collections.items()
    )
    if not found.collections:
        lines.append("- none")
    return "\n".join(lines)


def _short(text: object, limit: int = 240) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


async def suggest_setup(
    store: Any, actor: Actor, instructions: str, *, agent_id: uuid.UUID | None = None
) -> dict[str, object]:
    """What the agent should be given for these instructions, each with a reason.

    With ``agent_id`` and no instructions, the agent's own saved instructions are read.
    Raises when no model is connected, or when the model answers with nothing usable.
    """
    text = instructions.strip() or _saved_instructions(store, actor, agent_id)
    if not text:
        raise ValidationFailedError("Write what the agent should do first.")
    if len(text) > MAX_INSTRUCTIONS:
        raise ValidationFailedError(
            f"The instructions are over {MAX_INSTRUCTIONS} characters. Shorten them first."
        )
    found = catalogue(store, actor)
    names = shortlist(store, actor, found, text)
    answer = await _ask(store, actor, text, catalogue_text(found, names))
    return _checked(found, answer)


def _saved_instructions(store: Any, actor: Actor, agent_id: uuid.UUID | None) -> str:
    if agent_id is None:
        return ""
    from ar_domain.agents.service import AgentLifecycle  # noqa: PLC0415

    agent = AgentLifecycle(store)._agent(actor, agent_id)
    version_id = agent.get("draft_version_id") or agent.get("published_version_id")
    version = store.versions.get(version_id) if isinstance(version_id, uuid.UUID) else None
    definition = version.get("definition") if isinstance(version, dict) else None
    return str(definition.get("instructions") or "") if isinstance(definition, dict) else ""


async def _ask(store: Any, actor: Actor, instructions: str, parts: str) -> dict[str, object]:
    """One question to the workspace's reasoning model; asked again once if unusable."""
    from ar_domain.prompts.budget import read_prompt  # noqa: PLC0415

    complete = getattr(store, "complete_turn", None)
    if complete is None:
        raise _no_model()
    messages: list[dict[str, object]] = [
        {"role": "system", "content": f"{read_prompt('suggest_setup.md')}\n\n{parts}"},
        {
            "role": "user",
            "content": (
                "Choose the parts this agent needs.\n"
                f"<agent_instructions>\n{instructions}\n</agent_instructions>"
            ),
        },
    ]
    response_format = {
        "type": "json_schema",
        "json_schema": {"name": "agent_setup", "schema": _SCHEMA, "strict": True},
    }
    for attempt in range(2):
        turn = await complete(
            messages,
            [],
            tenant_id=actor.tenant_id,
            model_alias=_ALIAS,
            # A model that reasons first spends much of this before it answers.
            max_tokens=4000,
            response_format=response_format,
        )
        if not isinstance(turn, dict):
            raise _no_model()
        if not _answered(turn):
            # A call that failed reports no tokens; its text says why (no model connected,
            # the provider refused). It is not taken as an answer.
            raise _no_model() if "not connected" in str(turn.get("text") or "") else _no_answer()
        _meter(store, actor, turn, attempt)
        parsed = _json(str(turn.get("text") or ""))
        if parsed is not None:
            return parsed
        messages = [
            *messages,
            {"role": "assistant", "content": str(turn.get("text") or "")[:4000]},
            {"role": "user", "content": "That was not the JSON object asked for. Return it only."},
        ]
    raise _no_answer()


def _answered(turn: dict[str, object]) -> bool:
    usage = turn.get("usage")
    if not isinstance(usage, dict):
        return bool(str(turn.get("text") or "").strip())
    return bool(_whole(usage.get("tokens_in")) or _whole(usage.get("tokens_out")))


def _whole(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _no_model() -> ArError:
    return ArError(
        ErrorCode.UPSTREAM_ERROR,
        "Connect a model to the reasoning alias in Models to get suggestions.",
    )


def _no_answer() -> ArError:
    return ArError(
        ErrorCode.UPSTREAM_ERROR,
        "The model did not return usable suggestions. Try again, or choose the tools yourself.",
    )


def _json(text: str) -> dict[str, object] | None:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = orjson.loads(text[start : end + 1])
    except orjson.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _meter(store: Any, actor: Actor, turn: dict[str, object], attempt: int) -> None:
    """Count the call toward the workspace's usage, as any model call is. Not its content."""
    from ar_domain.tools.agent_loop import note_model_usage, price_step  # noqa: PLC0415

    usage = turn.get("usage")
    if not isinstance(usage, dict):
        return
    tokens_in, tokens_out = _whole(usage.get("tokens_in")), _whole(usage.get("tokens_out"))
    if not tokens_in and not tokens_out:
        return
    # Not a run: the ids the usage record carries, under a key of its own.
    call: dict[str, object] = {
        "id": uuid.uuid4(),
        "tenant_id": actor.tenant_id,
        "user_id": actor.user_id,
    }
    _cost, model_id = price_step(store, call, _ALIAS, tokens_in, tokens_out)
    note_model_usage(
        store,
        call,
        _ALIAS,
        model_id,
        step=f"{_STEP}{attempt}",
        tokens_in=tokens_in,
        tokens_out=tokens_out,
    )


def _items(answer: dict[str, object], key: str) -> list[dict[str, object]]:
    raw = answer.get(key)
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _checked(found: Catalogue, answer: dict[str, object]) -> dict[str, object]:
    """Keep what exists here, in the form the screens and a definition need."""
    tools: list[dict[str, object]] = []
    seen: set[str] = set()
    for item in _items(answer, "tools"):
        name = str(item.get("name") or "").strip()
        tool = found.tools.get(name)
        if tool is None or name in seen:
            continue
        seen.add(name)
        risk = str(tool["risk_class"])
        tools.append(
            {
                "name": name,
                "server": tool["server"],
                "tool": tool["tool"],
                "title": tool["title"],
                "description": tool["description"],
                "risk_class": risk,
                "writes": risk in _WRITES,
                "needs_approval": risk in _ASKS_APPROVAL,
                "connector": tool.get("connector"),
                "reason": _short(item.get("reason") if _real(item.get("reason")) else "", 300),
            }
        )
    connectors: dict[str, dict[str, object]] = {}
    for tool in tools:
        slug = tool.get("connector")
        if not isinstance(slug, str):
            continue
        entry = found.tools[str(tool["name"])]
        group = connectors.setdefault(
            slug,
            {
                "slug": slug,
                "name": entry.get("connector_name") or slug,
                "connected": True,
                "connect_path": f"/connectors/{slug}",
                "tools": [],
            },
        )
        group["tools"].append(tool["name"])  # type: ignore[attr-defined]
        if not entry.get("ready"):
            group["connected"] = False
    return {
        "tools": tools,
        "connectors": list(connectors.values()),
        "skills": _picked(found.skills, _items(answer, "skills")),
        "collections": _picked(found.collections, _items(answer, "collections")),
        "missing": _missing(answer.get("missing")),
        "bindings": bindings([str(tool["name"]) for tool in tools], found),
    }


def _missing(raw: object) -> list[str]:
    """What the instructions ask for that no part here can do, a few short lines.

    A line that is only a placeholder (``<...>``) is the model echoing a format, not
    content, and is never shown.
    """
    if not isinstance(raw, list):
        return []
    return [_short(item, 200) for item in raw if _real(item)][:5]


def _real(item: object) -> bool:
    text = str(item or "").strip()
    return bool(text) and not (text.startswith("<") and text.endswith(">"))


def _picked(
    known: dict[str, dict[str, object]], chosen: list[dict[str, object]]
) -> list[dict[str, object]]:
    picked: list[dict[str, object]] = []
    for item in chosen:
        slug = str(item.get("slug") or "").strip()
        if slug in known and all(row["slug"] != slug for row in picked):
            reason = item.get("reason") if _real(item.get("reason")) else ""
            picked.append({**known[slug], "reason": _short(reason, 300)})
    return picked


def bindings(names: list[str], found: Catalogue) -> list[dict[str, object]]:
    """Tool names as the ``tools`` of an agent definition: one binding per server."""
    by_server: dict[str, list[str]] = {}
    for name in names:
        tool = found.tools.get(name)
        if tool is not None:
            by_server.setdefault(str(tool["server"]), []).append(str(tool["tool"]))
    return [
        {"server": server, "version": "*", "include": sorted(set(tools))}
        for server, tools in by_server.items()
    ]
