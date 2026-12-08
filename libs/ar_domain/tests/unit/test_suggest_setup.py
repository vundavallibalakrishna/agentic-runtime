"""Suggest an agent's setup from its instructions, checked against what the workspace has.

The workspace's reasoning model chooses from a catalogue of this workspace's own tools,
connector tools, skills and knowledge bases; every name it returns is checked, so a
suggestion never names something that does not exist. Nothing is applied.
"""

from __future__ import annotations

import uuid

import orjson
import pytest

from ar_common.errors import ArError, ErrorCode, ValidationFailedError
from ar_domain.agents.access import Actor
from ar_domain.agents.service import AgentLifecycle
from ar_domain.agents.suggest import SHORTLIST, bindings, catalogue, shortlist, suggest_setup
from ar_domain.chat.service import demo_id
from ar_domain.identity.permissions import PERMISSION_KEYS
from ar_testing.demo import connect_chat, demo_store


def _admin() -> Actor:
    return Actor(demo_id("tenant"), demo_id("admin"), PERMISSION_KEYS, display_name="Dev Admin")


def _answering(store: object, answer: dict[str, object] | str, seen: list | None = None) -> None:
    """The workspace's model, answering one fixed reply, and remembering what it was sent."""

    async def complete(messages: list, tools: list, **options: object) -> dict[str, object]:
        if seen is not None:
            seen.append({"messages": messages, **options})
        text = answer if isinstance(answer, str) else orjson.dumps(answer).decode()
        return {"text": text, "usage": {"tokens_in": 120, "tokens_out": 40}}

    store.complete_turn = complete  # type: ignore[attr-defined]


def test_the_catalogue_holds_what_may_be_granted_and_marks_connectors() -> None:
    store = demo_store()
    found = catalogue(store, _admin())

    assert "documents.read" in found.tools
    assert not any(name.startswith(("sandbox.", "session.")) for name in found.tools)
    connector = next(tool for tool in found.tools.values() if tool["connector"])
    assert connector["server"] == "connectors"
    # Nothing is connected in a fresh workspace.
    assert connector["ready"] is False


def test_the_shortlist_puts_the_tools_that_match_the_instructions_first() -> None:
    store = demo_store()
    found = catalogue(store, _admin())

    names = shortlist(store, _admin(), found, "compare two versions of a document")

    assert len(names) <= SHORTLIST
    assert "documents.diff" in names[:15]


async def test_a_suggestion_keeps_only_what_exists_here_with_its_reason() -> None:
    store = demo_store()
    seen: list = []
    _answering(
        store,
        {
            "tools": [
                {"name": "documents.read", "reason": "Read the policy."},
                {"name": "documents.diff", "reason": "Compare the versions."},
                {"name": "documents.read", "reason": "Twice."},
                {"name": "made.up_tool", "reason": "Invented."},
            ],
            "skills": [{"slug": "nowhere", "reason": "Invented."}],
            "collections": [],
            "missing": ["Sign the policy on paper."],
        },
        seen,
    )

    got = await suggest_setup(store, _admin(), "Compare two versions of our access policy.")

    assert [tool["name"] for tool in got["tools"]] == ["documents.read", "documents.diff"]
    assert got["tools"][0]["reason"] == "Read the policy."
    assert got["skills"] == []
    assert got["missing"] == ["Sign the policy on paper."]
    assert got["bindings"] == [{"server": "documents", "version": "*", "include": ["diff", "read"]}]
    # The model was told what the agent does and what this workspace has, and asked for
    # the answer's shape.
    sent = seen[0]
    assert "access policy" in sent["messages"][1]["content"]
    # The agent's instructions are marked as material to read, not rules for the answer.
    assert "<agent_instructions>" in sent["messages"][1]["content"]
    assert "documents.diff" in sent["messages"][0]["content"]
    assert sent["response_format"]["type"] == "json_schema"
    assert sent["model_alias"] == "reasoning"


async def test_a_tool_that_writes_or_sends_is_flagged_and_a_connector_says_if_connected() -> None:
    store = demo_store()
    found = catalogue(store, _admin())
    sending = next(
        name
        for name, tool in found.tools.items()
        if tool["connector"] and tool["risk_class"] in {"W2", "W3"}
    )
    _answering(
        store,
        {
            "tools": [{"name": sending, "reason": "Post the result."}],
            "skills": [],
            "collections": [],
            "missing": [],
        },
    )

    got = await suggest_setup(store, _admin(), "Post the weekly summary to the team.")

    tool = got["tools"][0]
    assert tool["writes"] is True
    assert tool["needs_approval"] is True
    (connector,) = got["connectors"]
    assert connector["slug"] == found.tools[sending]["connector"]
    assert connector["connected"] is False
    assert connector["connect_path"] == f"/connectors/{connector['slug']}"


async def test_an_agents_saved_instructions_are_read_when_none_are_given() -> None:
    store = demo_store()
    life = AgentLifecycle(store)
    created = life.create(
        _admin(),
        slug="policy-diff",
        name="Policy diff",
        description="",
        visibility="private",
        definition={"instructions": "Compare two versions of a policy, clause by clause."},
    )
    seen: list = []
    _answering(store, {"tools": [], "skills": [], "collections": [], "missing": []}, seen)

    await suggest_setup(store, _admin(), "", agent_id=uuid.UUID(str(created["id"])))

    assert "clause by clause" in seen[0]["messages"][1]["content"]


async def test_no_instructions_and_no_agent_is_refused() -> None:
    with pytest.raises(ValidationFailedError):
        await suggest_setup(demo_store(), _admin(), "   ")


async def test_an_answer_that_is_not_json_is_asked_for_again_then_refused() -> None:
    store = demo_store()
    seen: list = []
    _answering(store, "I think you need some document tools.", seen)

    with pytest.raises(ArError) as refused:
        await suggest_setup(store, _admin(), "Read contracts.")

    assert refused.value.code is ErrorCode.UPSTREAM_ERROR
    assert len(seen) == 2


async def test_a_model_that_did_not_answer_is_said_plainly() -> None:
    store = demo_store()

    async def failed(*_a: object, **_k: object) -> dict[str, object]:
        return {
            "text": "The model alias 'reasoning' is not connected to a registered model.",
            "usage": {"tokens_in": 0, "tokens_out": 0},
        }

    store.complete_turn = failed  # type: ignore[attr-defined]

    with pytest.raises(ArError) as refused:
        await suggest_setup(store, _admin(), "Read contracts.")

    assert "Connect a model" in str(refused.value.detail)


async def test_the_call_counts_toward_usage_without_its_content() -> None:
    store = demo_store()
    _answering(store, {"tools": [], "skills": [], "collections": [], "missing": []})
    before = len(store.usage)

    await suggest_setup(store, _admin(), "Read contracts and list the renewal dates.")

    added = list(store.usage.values())[before:]
    assert {row.metric for row in added} == {"model_input_tokens", "model_output_tokens"}
    assert all("renewal" not in repr(row) for row in added)


async def test_with_the_stand_in_model_the_whole_way_through() -> None:
    store = demo_store()
    connect_chat(store, demo_id("tenant"))

    got = await suggest_setup(store, _admin(), "Review the quarterly vendor report.")

    # The stand-in proposed one tool the workspace does not have; it is dropped.
    assert [tool["name"] for tool in got["tools"]] == ["documents.read", "documents.search"]
    assert got["missing"] == ["Sending the findings to the vendor by post."]


def test_bindings_group_tool_names_by_server_and_drop_unknown_ones() -> None:
    store = demo_store()
    found = catalogue(store, _admin())

    grouped = bindings(["documents.read", "knowledge.search", "documents.read", "x.y"], found)

    assert grouped == [
        {"server": "documents", "version": "*", "include": ["read"]},
        {"server": "knowledge", "version": "*", "include": ["search"]},
    ]


def test_a_connector_named_in_the_instructions_is_offered_whole() -> None:
    store = demo_store()
    found = catalogue(store, _admin())

    names = shortlist(store, _admin(), found, "Draft replies to customer complaints in Zendesk.")

    zendesk = {name for name, tool in found.tools.items() if tool["connector"] == "zendesk"}
    assert zendesk <= set(names)


def test_a_connector_with_one_matching_tool_brings_its_others() -> None:
    store = demo_store()
    found = catalogue(store, _admin())

    names = shortlist(store, _admin(), found, "read customer email messages by id")

    email = {name for name, tool in found.tools.items() if tool["connector"] == "email"}
    if email & set(names):
        assert email <= set(names)


async def test_a_placeholder_the_model_echoes_is_never_shown() -> None:
    store = demo_store()
    _answering(
        store,
        {
            "tools": [{"name": "documents.read", "reason": "<why>"}],
            "skills": [],
            "collections": [],
            "missing": ["<what no part can do>", "  "],
        },
    )

    got = await suggest_setup(store, _admin(), "Read the contracts.")

    assert got["missing"] == []
    assert got["tools"][0]["reason"] == ""
