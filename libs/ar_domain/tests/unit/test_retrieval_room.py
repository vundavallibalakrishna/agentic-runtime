"""What a knowledge search may give the model follows the room the model has.

Fixed limits sized for a small model kept most of a search out of a 1M-token prompt: a
tool result was cut in 88 of 100 website answers, and 54% of expected facts reached the
model; 60 results with 4 passages a page reached 74%. Proof: unit.
"""

import uuid
from collections.abc import Iterator
from typing import TYPE_CHECKING

import pytest

from ar_common.settings import get_settings, set_settings
from ar_domain.knowledge.room import Room, agent_room, alias_window, room_for

if TYPE_CHECKING:
    from ar_common.settings import BaseServiceSettings


@pytest.fixture
def settings() -> Iterator[BaseServiceSettings]:
    before = get_settings()
    yield before
    set_settings(before)


def test_a_large_window_reads_much_more_than_a_small_one() -> None:
    assert room_for(1_048_576) == Room(
        top_k=60,
        per_document=4,
        tool_result_tokens=48_000,
        context_chars=400_000,
        whole_page_passages=8,
        front_passages=20,
    )
    assert room_for(128_000) == Room(
        top_k=24,
        per_document=3,
        tool_result_tokens=12_000,
        context_chars=120_000,
        whole_page_passages=4,
        front_passages=6,
    )


def test_a_small_or_unknown_window_keeps_the_install_settings() -> None:
    settings = get_settings()
    expected = Room(
        top_k=settings.knowledge_top_k,
        per_document=settings.knowledge_max_passages_per_document,
        tool_result_tokens=4_000,
        context_chars=settings.document_retrieval_budget,
    )
    assert room_for(32_000) == expected
    assert room_for(None) == expected


def test_the_operator_ceiling_caps_results(settings: BaseServiceSettings) -> None:
    set_settings(settings.model_copy(update={"knowledge_search_max_hits": 30}))
    assert room_for(1_048_576).top_k == 30


class _Store:
    def __init__(self, window: object) -> None:
        self.window = window

    def _alias_target(self, tenant: uuid.UUID, alias: str) -> tuple[str, dict[str, object]]:
        del tenant
        if alias != "inkling":
            raise KeyError(alias)
        return ("model", {"context_window": self.window})


def test_an_agent_gets_the_room_of_the_model_it_answers_with() -> None:
    store = _Store(1_048_576)
    tenant = uuid.uuid4()
    assert alias_window(store, tenant, "inkling") == 1_048_576
    assert alias_window(store, tenant, "missing") is None
    assert alias_window(_Store("big"), tenant, "inkling") is None
    assert agent_room(store, tenant, {"model": {"alias": "inkling"}}).top_k == 60
    assert agent_room(store, tenant, {}).tool_result_tokens == 4_000


def test_a_saved_agent_that_sets_no_page_share_gets_its_models() -> None:
    from ar_contracts.definitions import KnowledgeSpec
    from ar_domain.tools.handlers import _retrieval_limits

    # The contract's default of 2 was saved into every agent, so the window never decided it.
    knowledge = KnowledgeSpec(collections=["site"]).model_dump(by_alias=True)
    assert knowledge["maxPerDocument"] is None
    store = _Store(1_048_576)
    store.versions = {  # type: ignore[attr-defined]
        "v1": {"definition": {"model": {"alias": "inkling"}, "knowledge": knowledge}}
    }
    tenant = uuid.uuid4()
    limits = _retrieval_limits(store, {"_agent_version_id": "v1", "_tenant_id": tenant})
    assert limits["max_per_document"] == 4
    store.versions["v1"]["definition"]["knowledge"]["maxPerDocument"] = 2  # type: ignore[attr-defined]
    assert (
        _retrieval_limits(store, {"_agent_version_id": "v1", "_tenant_id": tenant})[
            "max_per_document"
        ]
        == 2
    )
