"""A knowledge agent can ask the model for a few search queries before it searches."""

import uuid

import pytest

from ar_domain.knowledge.planning import plan_search_queries, planner_alias, wants_plan


class _Store:
    def __init__(self, text: str, *, connected: bool = True) -> None:
        self.text = text
        self.connected = connected
        self.aliases: list[str] = []

    def _completion_call(
        self, tenant_id: uuid.UUID, alias: str
    ) -> tuple[str, dict[str, str], float] | None:
        del tenant_id
        if not self.connected or alias == "missing":
            return None
        return (alias, {}, 5.0)

    async def complete_turn(
        self,
        messages: list[dict[str, object]],
        tools: list[object],
        **kwargs: object,
    ) -> dict[str, str]:
        del messages, tools
        self.aliases.append(str(kwargs.get("model_alias")))
        return {"text": self.text}


def test_planning_is_on_for_an_agent_with_a_library_and_off_when_told() -> None:
    assert wants_plan({"knowledge": {"collections": ["site"]}}) is True
    assert wants_plan({"knowledge": {"collections": ["site"], "planQueries": False}}) is False
    assert wants_plan({"knowledge": {"collections": []}}) is False
    assert wants_plan({"instructions": "Help."}) is False


def test_the_quick_alias_is_used_when_it_is_connected() -> None:
    tenant = uuid.uuid4()
    store = _Store("{}")
    definition = {
        "knowledge": {"collections": ["site"]},
        "model": {"alias": "reasoning", "fastAlias": "fast"},
    }
    assert planner_alias(store, tenant, definition) == "fast"
    store.connected = False
    assert planner_alias(store, tenant, definition) == "reasoning"
    named = {**definition, "knowledge": {"collections": ["site"], "plannerAlias": "quick"}}
    assert planner_alias(store, tenant, named) == "quick"


@pytest.mark.asyncio
async def test_the_model_reply_becomes_a_few_queries() -> None:
    tenant = uuid.uuid4()
    store = _Store('{"queries": ["desk hours", "desk hours", "north dock", "  "]}')
    found = await plan_search_queries(store, tenant, "fast", "When is the desk open?")
    assert found == ["desk hours", "north dock"]
    assert store.aliases == ["fast"]


@pytest.mark.asyncio
async def test_a_reply_that_is_not_queries_leaves_the_question_alone() -> None:
    tenant = uuid.uuid4()
    store = _Store("I would search for the desk.")
    assert await plan_search_queries(store, tenant, "fast", "When is the desk open?") is None
    quiet = _Store("{}", connected=False)
    assert await plan_search_queries(quiet, tenant, "fast", "When is the desk open?") is None


def test_a_search_the_model_asks_for_is_run_as_written_without_a_planning_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only the visitor's question is planned. The model's own query is already a query."""
    from ar_domain.tools import handlers

    store = _Store('{"queries": ["rewritten one", "rewritten two"]}')
    store.versions = {  # type: ignore[attr-defined]
        "v1": {"definition": {"knowledge": {"collections": ["site"], "planQueries": True}}}
    }
    store.knowledge_documents = {}  # type: ignore[attr-defined]
    site = uuid.uuid4()
    sent: list[dict[str, object]] = []

    class _Book:
        def __init__(self, store: object) -> None:
            del store

        def list_collections(self, actor: object) -> list[dict[str, object]]:
            del actor
            return [{"id": site, "slug": "site", "name": "Site"}]

        def search(self, actor: object, body: dict[str, object]) -> dict[str, object]:
            del actor
            sent.append(body)
            return {"hits": [], "answerable": False}

    monkeypatch.setattr("ar_domain.knowledge.book.KnowledgeBook", _Book)
    handlers._knowledge(
        store,
        "search",
        {
            "query": "Cura Continuity partner",
            "_tenant_id": uuid.uuid4(),
            "_user_id": uuid.uuid4(),
            "_agent_version_id": "v1",
        },
    )
    assert [body["query"] for body in sent] == ["Cura Continuity partner"]
    assert store.aliases == []
