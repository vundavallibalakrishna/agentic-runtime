"""A run may be limited to named cases of its suite, so one answer can be checked again.

Checking one answer again ran the whole suite: a run could be limited by tags only.
Proof: unit; the column is read back by tests/integration/test_eval_run_persistence.py.
"""

import uuid

import pytest

from ar_common.errors import ValidationFailedError
from ar_domain.evals.book import EvalBook
from ar_domain.evals.runner import _cases


class _Store:
    def __init__(self) -> None:
        self.suite = uuid.uuid4()
        self.other = uuid.uuid4()
        self.eval_cases: dict[uuid.UUID, dict[str, object]] = {}
        for name, suite in (("a", self.suite), ("b", self.suite), ("c", self.other)):
            case_id = uuid.uuid4()
            self.eval_cases[case_id] = {"id": case_id, "suite_id": suite, "name": name}

    def named(self, name: str) -> uuid.UUID:
        return next(key for key, row in self.eval_cases.items() if row["name"] == name)


def test_a_run_names_only_cases_of_its_own_suite() -> None:
    store = _Store()
    book = EvalBook(store)
    a, c = store.named("a"), store.named("c")
    assert book._suite_cases(store.suite, None) == []
    assert book._suite_cases(store.suite, [str(a), a]) == [a]
    with pytest.raises(ValidationFailedError):
        book._suite_cases(store.suite, [str(c)])
    with pytest.raises(ValidationFailedError):
        book._suite_cases(store.suite, ["not-an-id"])
    with pytest.raises(ValidationFailedError):
        book._suite_cases(store.suite, "a")


def test_a_run_limited_to_named_cases_runs_only_those() -> None:
    store = _Store()
    a = store.named("a")
    every = _cases(store, {"suite_id": store.suite, "case_ids": []})
    assert [row["name"] for row in every] == ["a", "b"]
    only = _cases(store, {"suite_id": store.suite, "case_ids": [a]})
    assert [row["name"] for row in only] == ["a"]
