"""Document flows found by a live end-to-end run: long tool results, extraction, anchors.

Proof: unit.
"""

from __future__ import annotations

import uuid

import pytest

from ar_common.errors import UnavailableError, ValidationFailedError
from ar_domain.agents.access import Actor
from ar_domain.documents.judgement import judge_items
from ar_domain.documents.library import DocumentLibrary
from ar_domain.knowledge.room import room_for
from ar_domain.loop.context import context_limits, fit_messages, has_shortened, read_part
from ar_domain.research.handlers import dispatch_context
from ar_domain.tools.agent_loop import _offer_retrieve
from ar_testing.demo import demo_store

_POLICY = {
    "id": "doc-1",
    "passages": [
        {
            "anchor": "p1-s0",
            "page": 1,
            "heading": "Policy",
            "text": "Version 1.0. Owner: Security.",
        },
        {
            "anchor": "p1-s1",
            "page": 1,
            "heading": "Logging",
            "text": "4.2 Security logs are retained for 365 days.",
        },
    ],
}


def _fit(text: str, tokens: int) -> tuple[str, dict[str, object]]:
    retained: dict[str, object] = {}
    messages, _note = fit_messages(
        [{"role": "tool", "content": text}],
        max_tokens=1_000_000,
        retained=retained,
        tool_result_max_tokens=tokens,
        threshold=0.7,
    )
    return str(messages[0]["content"]), retained


def test_a_tool_result_within_the_agents_setting_reaches_the_model_whole() -> None:
    text = "clause " * 500
    # An agent that sets no limit gets what its model has room for; the smallest is 4,000.
    assert context_limits({})["tool_result_max_tokens"] is None
    shown, retained = _fit(text, room_for(None).tool_result_tokens)
    assert shown == text
    assert not retained.get("outputs")


def test_the_agents_own_setting_decides_where_a_result_is_shortened() -> None:
    limits = context_limits({"context": {"tool_result_max_tokens": 100}})
    assert limits["tool_result_max_tokens"] == 100
    assert context_limits({"context": {"tool_result_max_tokens": "many"}}) == context_limits({})
    shown, retained = _fit("x" * 2000, 100)
    assert len(shown) <= 100 * 4
    assert "context.retrieve" in shown
    assert "offset=" in shown
    assert retained["outputs"]


def test_a_shortened_result_is_read_to_its_end_a_part_at_a_time() -> None:
    full = "".join(f"line {index}\n" for index in range(400))
    shown, retained = _fit(full, 100)
    run: dict[str, object] = {"checkpoint": {"context": retained}}
    output_id = shown.split("output_id=", 1)[1].split(" ", 1)[0]
    offset = int(shown.rsplit("offset=", 1)[1].split(" ", 1)[0])
    joined = full[:offset]
    while True:
        part = read_part(run, output_id, offset)
        assert part is not None
        text = str(part["text"])
        # Each part fits the prompt whole, so reading on never shortens again.
        assert len(text) <= 100 * 4
        following = part["next_offset"]
        joined += text.split("\n[shortened:", 1)[0] if following is not None else text
        if not isinstance(following, int):
            break
        offset = following
    assert joined == full
    assert read_part(run, "missing", 0) is None


def test_the_retrieve_tool_is_offered_once_a_result_was_shortened() -> None:
    store = demo_store()
    run: dict[str, object] = {"id": uuid.uuid4()}
    by_name: dict[str, dict[str, object]] = {}
    tools: list[dict[str, object]] = []
    offered: set[str] = set()
    _offer_retrieve(store, run, by_name, tools, offered)
    assert tools == []
    _shown, retained = _fit("y" * 2000, 100)
    run["checkpoint"] = {"context": retained}
    assert has_shortened(run)
    _offer_retrieve(store, run, by_name, tools, offered)
    _offer_retrieve(store, run, by_name, tools, offered)
    assert len(tools) == 1
    assert "context.retrieve" in by_name
    store.runs[run["id"]] = run
    output_id = next(iter(retained["outputs"]))  # type: ignore[call-overload]
    answer = dispatch_context(
        store, "retrieve", {"output_id": output_id, "offset": 0, "_run_id": run["id"]}
    )
    assert answer["is_error"] is False
    assert str(answer["text"]).startswith("y")
    assert answer["structured"]["next_offset"]  # type: ignore[index]


def test_a_missing_model_is_an_error_and_a_quote_must_be_stored() -> None:
    with pytest.raises(UnavailableError):
        judge_items(
            _POLICY,
            [("1", "Logs are retained")],
            None,
            model_id="",
            rule_set_id="",
            rule_set_version="",
        )

    def ask(_task: str, evidence: str) -> str:
        assert "retained for 365 days" in evidence
        if "90 days" in _task:
            return (
                '{"verdict":"supported","passageId":"p1-s1","quote":"Logs are kept for 90 days."}'
            )
        return (
            '{"verdict":"supported","passageId":"p1-s1",'
            '"quote":"Security logs are retained for 365 days."}'
        )

    kept = judge_items(
        _POLICY,
        [("1", "How long are logs retained")],
        ask,
        model_id="test",
        rule_set_id="",
        rule_set_version="",
    )
    assert kept[0]["verdict"] == "supported"
    assert kept[0]["citation"]["anchor"] == "p1-s1"  # type: ignore[index]
    refused = judge_items(
        _POLICY,
        [("1", "kept for 90 days")],
        ask,
        model_id="test",
        rule_set_id="",
        rule_set_version="",
    )
    assert refused[0]["verdict"] == "not_supported"


def test_reading_an_anchor_the_document_does_not_have_says_so() -> None:
    store = demo_store()
    library = DocumentLibrary(store)
    actor = Actor(tenant_id=uuid.uuid4(), user_id=uuid.uuid4(), permissions=frozenset({"chat:use"}))
    saved = library.ingest(
        actor, data=b"# Access\n\nStaff use badges at the door.", filename="a.md"
    )
    document_id = uuid.UUID(str(saved["id"]))
    with pytest.raises(ValidationFailedError) as raised:
        library.read(actor, document_id, anchor="p1-2")
    assert "no anchor 'p1-2'" in raised.value.detail
    assert "without an anchor" in raised.value.detail
    assert "badges" in str(library.read(actor, document_id)["text"])


def test_a_comparison_names_which_document_is_left_and_which_is_right() -> None:
    from ar_domain.tools.documents import _change_text

    text = _change_text(
        {
            "left_title": "vendor-draft.md",
            "right_title": "our-standard.md",
            "changes": [
                {"op": "added", "heading": "9. Audit", "right_anchor": "p1-s8", "after": "Audits."}
            ],
        }
    )
    assert "Left and before are vendor-draft.md" in text
    assert "Right and after are our-standard.md" in text
    assert "An added passage is only in the right" in text
    assert "added 9. Audit" in text


def test_the_model_reads_the_whole_tool_result_not_the_screen_preview() -> None:
    from ar_domain.tools.agent_loop import _model_text

    whole = "<tool_result>" + "clause " * 1000 + "the last clause</tool_result>"
    result: dict[str, object] = {"wrapped": whole, "result_preview": whole[:2047] + "…"}
    assert _model_text(result, "documents.compare", "c1", "short", failed=False) == whole
    failed = _model_text(result, "documents.compare", "c1", "It did not run.", failed=True)
    assert "It did not run." in failed
    assert "the last clause" not in failed
    bare = _model_text({}, "documents.compare", "c1", "", failed=False)
    assert "empty" in bare


def test_a_markdown_document_is_named_by_its_first_heading() -> None:
    from ar_domain.documents.extract import extract_bytes

    titled = extract_bytes(
        b"# Vendor addendum\n\n## 1. Scope\nThe vendor processes data.\n", filename="draft.md"
    )
    assert titled.title == "Vendor addendum"
    plain = extract_bytes(b"No heading here, only text.\n", filename="note.md")
    assert plain.title == "note"


_CONTROLS = (
    b"control_id,framework,statement\n"
    b"AC-1,House,Staff use badges at the door.\n"
    b"AC-2,House,Visitors are escorted on a Mars colony.\n"
)


def _checked(arguments: dict[str, object]) -> tuple[dict[str, object], str]:
    """Check a small policy with the given rule arguments; returns the result and its text."""
    from ar_domain.documents.grounding import table_items
    from ar_domain.documents.judgement import judge_items
    from ar_domain.tools.documents import _check_text

    store = demo_store()
    library = DocumentLibrary(store)
    actor = Actor(tenant_id=uuid.uuid4(), user_id=uuid.uuid4(), permissions=frozenset({"chat:use"}))
    policy = library.ingest(
        actor, data=b"# Access\n\nStaff use badges at the door.", filename="policy.md"
    )
    controls = library.ingest(actor, data=_CONTROLS, filename="controls.csv")
    source = arguments.get("source_file_id") or arguments.get("sourceFileId")
    if source == "CONTROLS" or arguments.get("items"):
        items = table_items("controls.csv", _CONTROLS)
    else:
        items = []
    if isinstance(arguments.get("items"), list):
        items = [
            (str(item.get("item_id") or ""), str(item.get("statement") or ""))
            for item in arguments["items"]
            if isinstance(item, dict)
        ]
    document = store.library_documents[uuid.UUID(str(policy["id"]))]

    def ask(_task: str, _evidence: str) -> str:
        return '{"verdict":"not_supported","passageId":"","quote":""}'

    rows = judge_items(
        document,
        items,
        ask,
        model_id="test",
        rule_set_id=str(controls["id"]),
        rule_set_version="1",
    )
    body = {"rows": rows, "kind": "check"}
    return body, _check_text(body)


def test_a_table_of_rules_is_read_a_row_at_a_time_with_its_ids() -> None:
    from ar_domain.documents.grounding import table_items

    assert table_items("controls.csv", _CONTROLS) == [
        ("AC-1", "Staff use badges at the door."),
        ("AC-2", "Visitors are escorted on a Mars colony."),
    ]
    assert table_items("notes.md", _CONTROLS) == []
    assert table_items("empty.csv", b"") == []
    body, text = _checked({"source_file_id": "CONTROLS"})
    ids = [row["item_id"] for row in body["rows"]]  # type: ignore[union-attr, index]
    assert ids == ["AC-1", "AC-2"]
    # The file's name is not a rule.
    assert "controls:" not in text
    assert "AC-1 | Staff use badges at the door." in text


def test_a_rule_set_with_items_is_not_read_again_from_its_source_file() -> None:
    body, text = _checked(
        {
            "id": "house",
            "items": [{"item_id": "AC-1", "statement": "Staff use badges at the door."}],
            "source_file_id": "CONTROLS",
        }
    )
    assert [row["item_id"] for row in body["rows"]] == ["AC-1"]  # type: ignore[union-attr, index]
    assert "Mars" not in text


def test_a_gap_shows_what_the_document_says_on_the_subject() -> None:
    from ar_domain.documents.judgement import judge_items
    from ar_domain.tools.documents import _check_text

    def ask(_task: str, _evidence: str) -> str:
        # The model copies the passage with a line break the stored text does not have.
        return (
            '{"verdict":"not_supported","passageId":"p1-s1",'
            '"quote":"Security logs are retained\\nfor 365 days."}'
        )

    rows = judge_items(
        _POLICY,
        [("LOG-1", "Logs are retained for at least two years.")],
        ask,
        model_id="m",
        rule_set_id="",
        rule_set_version="",
    )
    assert rows[0]["verdict"] == "not_supported"
    assert rows[0]["citation"]["anchor"] == "p1-s1"  # type: ignore[index]
    text = _check_text({"rows": rows})
    assert "LOG-1 | Logs are retained for at least two years.: not_supported [p1-s1 p.1]" in text
    assert "retained" in text
    assert "(None)" not in text


def test_a_document_id_given_as_the_rule_set_is_read_as_the_list() -> None:
    store = demo_store()
    library = DocumentLibrary(store)
    actor = Actor(tenant_id=uuid.uuid4(), user_id=uuid.uuid4(), permissions=frozenset({"chat:use"}))
    policy = library.ingest(
        actor, data=b"# Access\n\nStaff use badges at the door.", filename="policy.md"
    )
    controls = library.ingest(actor, data=_CONTROLS, filename="controls.csv")
    del policy
    from ar_domain.documents.grounding import table_items
    from ar_domain.documents.judgement import judge_items

    document = store.library_documents[uuid.UUID(str(controls["id"]))]
    rows = judge_items(
        document,
        table_items("controls.csv", _CONTROLS),
        lambda _task, _evidence: '{"verdict":"not_supported","passageId":"","quote":""}',
        model_id="test",
        rule_set_id=str(controls["id"]),
        rule_set_version="1",
    )
    assert [row["item_id"] for row in rows] == ["AC-1", "AC-2"]


def test_an_install_seeded_earlier_describes_its_tools_as_this_release_does() -> None:
    from ar_domain.tools.seed_tools import refresh_builtins, shipped_tools

    store = demo_store()
    shipped = shipped_tools()
    built_in = [
        row
        for row in store.tool_versions.values()
        if row.get("tenant_id") is None and str(row.get("qualified_name")) in shipped
    ]
    # Every built-in tool the product seeds is one the release can describe again. The
    # demo store also holds the approval tool the test library registers.
    from ar_testing.approval_tool import QUALIFIED_NAME

    scripted = {QUALIFIED_NAME}
    seeded = {
        str(row["qualified_name"])
        for row in store.tool_versions.values()
        if row.get("tenant_id") is None and not str(row["qualified_name"]).startswith("web.")
    }
    assert seeded - set(shipped) == scripted
    stale = next(row for row in built_in if row["qualified_name"] == "documents.map")
    stale["description"] = "An older release's words."
    stale["input_schema"] = {"type": "object"}
    refresh_builtins(store)
    assert "instruction" in str(stale["description"]).lower()
    assert "instruction" in str(stale["input_schema"])
    assert stale["description_hash"]
    mapped = shipped["documents.map"]
    assert "instruction" in str(mapped["description"]).lower()


def test_the_statements_of_a_check_are_asked_together() -> None:
    from ar_domain.documents.judgement import judge_items

    class Ask:
        def __init__(self) -> None:
            self.batches: list[int] = []

        def __call__(self, _task: str, _evidence: str) -> str | None:
            raise AssertionError("each statement was asked on its own")

        def many(self, prompts: list[tuple[str, str]]) -> list[str | None]:
            self.batches.append(len(prompts))
            return [
                '{"verdict":"supported","passageId":"p1-s1",'
                '"quote":"Security logs are retained for 365 days."}'
                if "retained" in task
                else None
                for task, _evidence in prompts
            ]

    ask = Ask()
    rows = judge_items(
        _POLICY,
        [("L-1", "Logs are retained."), ("", "  "), ("X-1", "A Mars site exists.")],
        ask,
        model_id="m",
        rule_set_id="",
        rule_set_version="",
    )
    assert ask.batches == [2]
    assert [(row["item_id"], row["verdict"]) for row in rows] == [
        ("L-1", "supported"),
        ("X-1", "failed"),
    ]


def test_a_call_a_busy_provider_turned_away_is_asked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ar_domain.documents.model import ask_model_many

    seen: list[str] = []

    class Response:
        def __init__(self, status: int, text: str) -> None:
            self.status_code = status
            self._text = text

        def json(self) -> dict[str, object]:
            return {"choices": [{"message": {"content": self._text}}]}

    class Client:
        def __init__(self, timeout: float, **kwargs: object) -> None:
            del timeout, kwargs

        def __enter__(self) -> Client:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(self, url: str, json: dict[str, object], headers: dict[str, str]) -> Response:
            del url, headers
            asked = str(json["messages"][1]["content"])  # type: ignore[index]
            seen.append(asked)
            # The second prompt is turned away the first time it is asked.
            if asked.startswith("two") and seen.count(asked) == 1:
                return Response(429, "")
            return Response(200, f"answer to {asked[:3]}")

    monkeypatch.setattr("ar_domain.documents.model.httpx.Client", Client)

    class Live:
        def _completion_call(
            self, tenant_id: uuid.UUID, alias: str
        ) -> tuple[str, dict[str, str], float]:
            del tenant_id, alias
            return "model", {}, 1.0

        def _completion_url_for(
            self, tenant_id: uuid.UUID, alias: str, headers: dict[str, str]
        ) -> str:
            del tenant_id, alias, headers
            return "https://example.test/v1/chat/completions"

    answers = ask_model_many(Live(), uuid.uuid4(), "reasoning", [("one", "e"), ("two", "e")])
    assert answers == ["answer to one", "answer to two"]
    assert len(seen) == 3


def test_comparing_a_text_with_a_list_points_at_the_tool_for_that() -> None:
    from ar_domain.tools.documents import _change_text

    unrelated = _change_text(
        {
            "changes": [
                {
                    "op": "added",
                    "heading": "controls",
                    "left_anchor": "",
                    "right_anchor": "p1-s0",
                    "before": "",
                    "after": "AC-1",
                }
            ],
            "left_title": "Policy",
            "right_title": "controls",
            "shared_sections": 0,
        }
    )
    assert "no section in common" in unrelated
    assert "documents.judge" in unrelated
    changed = _change_text(
        {
            "changes": [
                {
                    "op": "changed",
                    "heading": "Policy",
                    "left_anchor": "p1-s0",
                    "right_anchor": "p1-s0",
                    "before": "Version 1.0.",
                    "after": "Version 1.0. Reviewed.",
                }
            ],
            "left_title": "Policy",
            "right_title": "Policy",
            "shared_sections": 1,
        }
    )
    assert "no section in common" not in changed
