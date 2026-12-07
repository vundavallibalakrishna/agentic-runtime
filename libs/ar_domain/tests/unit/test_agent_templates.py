"""An agent may be a template: copied by people to start their own, never run itself.

A template is an ordinary agent row with its ordinary versions and one flag, so it
follows every change to the agent's design. Industry templates come in content packs;
core holds only the mechanism.
"""

from __future__ import annotations

import uuid

import pytest

from ar_common.errors import ArError, ErrorCode, NotFoundError
from ar_domain.agents.access import Actor
from ar_domain.agents.logic import assistant_definition
from ar_domain.agents.packs import PackService
from ar_domain.agents.service import AgentLifecycle
from ar_domain.chat.service import ChatService, demo_id
from ar_domain.exposure.runs import published_agent
from ar_domain.identity.permissions import PERMISSION_KEYS
from ar_testing.demo import demo_store


def _admin() -> Actor:
    return Actor(demo_id("tenant"), demo_id("admin"), PERMISSION_KEYS, display_name="Dev Admin")


def _maker() -> Actor:
    """Someone who may build agents but not share them with the workspace."""
    keys = frozenset(PERMISSION_KEYS) - {"agents:publish", "agents:manage_all"}
    return Actor(demo_id("tenant"), uuid.uuid4(), keys, display_name="Maker")


def _definition(instructions: str) -> dict[str, object]:
    raw = assistant_definition()
    raw["instructions"] = instructions
    return raw


def _published(store: ChatService, life: AgentLifecycle, actor: Actor, slug: str) -> uuid.UUID:
    created = life.create(
        actor,
        slug=slug,
        name=slug.title(),
        description="",
        visibility="private",
        definition=_definition("Answer from the policy library."),
    )
    agent_id = uuid.UUID(str(created["id"]))
    life.publish(actor, agent_id, change_note="first")
    return agent_id


def _template(store: ChatService, slug: str = "gap-analysis") -> tuple[AgentLifecycle, uuid.UUID]:
    life = AgentLifecycle(store)
    agent_id = _published(store, life, _admin(), slug)
    life.update(_admin(), agent_id, if_match=None, fields={"is_template": True})
    return life, agent_id


def test_marking_a_published_agent_shares_it_as_a_template() -> None:
    store = demo_store()
    life, agent_id = _template(store)

    agent = store.agents[agent_id]
    assert agent["is_template"] is True
    assert agent["visibility"] == "tenant"
    assert life.detail(agent, _admin())["is_template"] is True
    assert any(row["action"] == "agent.template_changed" for row in store.audit_log)


def test_a_draft_cannot_be_a_template() -> None:
    store = demo_store()
    life = AgentLifecycle(store)
    created = life.create(
        _admin(), slug="unfinished", name="Unfinished", description="", visibility="private"
    )

    with pytest.raises(ArError) as refused:
        life.update(
            _admin(), uuid.UUID(str(created["id"])), if_match=None, fields={"is_template": True}
        )
    assert refused.value.code is ErrorCode.INVALID_STATE


def test_making_a_template_needs_the_right_to_share_with_the_workspace() -> None:
    store = demo_store()
    life = AgentLifecycle(store)
    maker = _maker()
    created = life.create(
        maker,
        slug="mine",
        name="Mine",
        description="",
        visibility="private",
        definition=_definition("Mine."),
    )
    agent_id = uuid.UUID(str(created["id"]))
    store.agents[agent_id]["status"] = "published"
    store.agents[agent_id]["published_version_id"] = store.agents[agent_id]["draft_version_id"]

    with pytest.raises(ArError) as refused:
        life.update(maker, agent_id, if_match=None, fields={"is_template": True})
    assert refused.value.code is ErrorCode.FORBIDDEN


def test_a_built_in_agent_is_not_a_template() -> None:
    store = demo_store()
    life = AgentLifecycle(store)
    assistant = next(row for row in store.agents.values() if row.get("slug") == "assistant")

    with pytest.raises(ArError) as refused:
        life.update(_admin(), assistant["id"], if_match=None, fields={"is_template": True})
    assert refused.value.code is ErrorCode.INVALID_STATE


def test_a_template_stays_shared_until_it_is_an_ordinary_agent_again() -> None:
    store = demo_store()
    life, agent_id = _template(store)

    with pytest.raises(ArError):
        life.update(_admin(), agent_id, if_match=None, fields={"visibility": "private"})
    life.update(_admin(), agent_id, if_match=None, fields={"is_template": False})
    life.update(_admin(), agent_id, if_match=None, fields={"visibility": "private"})
    assert store.agents[agent_id]["is_template"] is False


def test_lists_can_hold_only_templates_or_only_agents() -> None:
    store = demo_store()
    life, agent_id = _template(store)

    templates = life.list_agents(_admin(), template=True)
    agents = life.list_agents(_admin(), template=False)
    everything = life.list_agents(_admin())

    assert [row["id"] for row in templates] == [str(agent_id)]
    assert str(agent_id) not in {row["id"] for row in agents}
    assert len(everything) == len(agents) + 1


def test_using_a_template_makes_the_persons_own_agent_from_its_published_version() -> None:
    store = demo_store()
    life, template_id = _template(store)
    # The template's owner keeps working on it; that draft is not what is copied.
    life.save_draft(_admin(), template_id, _definition("Work in progress, not ready."))
    maker = _maker()

    copy = life.duplicate(maker, template_id, slug="my-gap-analysis", name="My gap analysis")

    row = store.agents[uuid.UUID(str(copy["id"]))]
    assert row["is_template"] is False
    assert row["visibility"] == "private"
    assert str(row["owner_user_id"]) == str(maker.user_id)
    version = store.versions[row["draft_version_id"]]
    assert version["definition"]["instructions"] == "Answer from the policy library."
    # The template itself is untouched.
    assert store.agents[template_id]["is_template"] is True


def test_a_template_is_never_run() -> None:
    store = demo_store()
    _, template_id = _template(store, "vendor-review")

    # Not in a chat.
    with pytest.raises(ArError):
        store.create_conversation(demo_id("tenant"), demo_id("admin"), template_id)
    # Not through the API a published agent answers on.
    with pytest.raises(NotFoundError):
        published_agent(store, demo_id("tenant"), "vendor-review")
    # Not as an agent another agent may call.
    graph, _edges = AgentLifecycle(store)._agent_graph(demo_id("tenant"))
    assert "vendor-review" not in graph


def _pack(*, version: str = "1.0.0", instructions: str = "Compare two versions.") -> dict:
    return {
        "apiVersion": "agentic-runtime.dev/v1",
        "kind": "ContentPack",
        "metadata": {"id": "starter", "version": version, "name": "Starter"},
        "spec": {
            "resources": [
                {
                    "kind": "Agent",
                    "metadata": {
                        "slug": "policy-compare",
                        "name": "Policy comparison",
                        "template": True,
                    },
                    "spec": _definition(instructions),
                },
                {
                    "kind": "Agent",
                    "metadata": {"slug": "plain-helper", "name": "Plain helper"},
                    "spec": _definition("Help."),
                },
            ]
        },
    }


def test_a_pack_installs_its_templates_ready_to_copy_and_its_agents_as_before() -> None:
    store = demo_store()
    packs = PackService(store)

    packs.install(_admin(), _pack(), signature=None, key_id=None)

    rows = {row["slug"]: row for row in store.agents.values()}
    template = rows["policy-compare"]
    assert template["is_template"] is True
    assert template["status"] == "published"
    assert template["visibility"] == "tenant"
    # A resource that does not ask to be a template arrives as before: a private draft.
    assert rows["plain-helper"]["is_template"] is False
    assert rows["plain-helper"]["status"] == "draft"
    # Someone else in the workspace sees it among the templates and can use it.
    listed = AgentLifecycle(store).list_agents(_maker(), template=True)
    assert [row["slug"] for row in listed] == ["policy-compare"]


def test_a_pack_upgrade_publishes_the_new_template() -> None:
    store = demo_store()
    packs = PackService(store)
    packs.install(_admin(), _pack(), signature=None, key_id=None)

    packs.upgrade(
        _admin(),
        "starter",
        _pack(version="1.1.0", instructions="Compare two versions, clause by clause."),
        signature=None,
        key_id=None,
        accept_conflicts=False,
    )

    template = next(row for row in store.agents.values() if row["slug"] == "policy-compare")
    published = store.versions[template["published_version_id"]]["definition"]
    assert published["instructions"] == "Compare two versions, clause by clause."


def test_a_pack_installed_again_offers_an_agent_it_marks_as_a_template() -> None:
    # An earlier install stopped after the agent was made and before it was offered (the
    # workspace had no model yet): installing again offers it.
    store = demo_store()
    packs = PackService(store)
    packs.install(_admin(), _pack(), signature=None, key_id=None)
    row = next(item for item in store.agents.values() if item["slug"] == "policy-compare")
    row.update(is_template=False, status="draft", visibility="private")
    row["draft_version_id"], row["published_version_id"] = row["published_version_id"], None
    # The install that stopped never recorded the pack as installed.
    store.packs.clear()

    PackService(store).install(_admin(), _pack(), signature=None, key_id=None)

    assert row["is_template"] is True
    assert row["status"] == "published"


def test_a_pack_whose_templates_cannot_be_published_is_refused_and_saves_nothing() -> None:
    store = demo_store()
    manifest = _pack()
    manifest["spec"]["resources"][0]["spec"]["model"] = {"alias": "not-set-up-here"}
    before = len(store.agents)

    with pytest.raises(ArError) as refused:
        PackService(store).install(_admin(), manifest, signature=None, key_id=None)

    assert refused.value.code is ErrorCode.VALIDATION_FAILED
    assert "not-set-up-here" in str(refused.value.detail) + str(refused.value.errors)
    assert len(store.agents) == before
