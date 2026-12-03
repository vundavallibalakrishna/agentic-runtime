"""The default assistant does not bind web tools. An editor adds them back."""

from ar_domain.agents.logic import assistant_definition


def _general(definition: dict[str, object]) -> list[str]:
    tools = definition["tools"]
    assert isinstance(tools, list)
    for grant in tools:
        if isinstance(grant, dict) and grant.get("server") == "general":
            include = grant["include"]
            assert isinstance(include, list)
            return [str(name) for name in include]
    return []


def test_the_default_assistant_has_no_web_tools() -> None:
    names = set(_general(assistant_definition()))
    assert {"fetch", "http", "search"}.isdisjoint(names)
    assert "code" in names
    assert "chart" in names
