"""The agent's answer rules are read last, next to the question, with the length rule.

A small model followed rules stated at the top of long instructions much less often than
a larger one (10 of 18 website answers broke one against 3). Proof: unit.
"""

from ar_contracts.definitions import OutputSpec
from ar_domain.workspace.turn import answer_rules, closing_rules


def test_rules_are_listed_then_the_length_rule() -> None:
    definition: dict[str, object] = {
        "output": {
            "answerRules": ["Give an old page's date.", "  Do not give legal advice. "],
            "maxWords": 120,
        }
    }
    text = closing_rules(definition)
    assert text.startswith(
        "Before you answer, keep to these rules:\n- Give an old page's date.\n"
        "- Do not give legal advice."
    )
    assert text.index("Do not give legal advice") < text.index("at most 120 words")


def test_no_rules_and_no_limit_add_nothing() -> None:
    assert closing_rules({}) == ""
    assert closing_rules({"output": {"answer_rules": ["", "  "]}}) == ""
    assert answer_rules({"output": {"answer_rules": "not a list"}}) == []


def test_the_contract_keeps_the_list_short() -> None:
    assert OutputSpec().answer_rules == []
    assert len(OutputSpec(answer_rules=["a"] * 10).answer_rules) == 10
    try:
        OutputSpec(answer_rules=["a"] * 11)
    except ValueError:
        pass
    else:
        raise AssertionError("eleven rules were accepted")
