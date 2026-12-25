"""The grader decides the headline numbers, so it gets tests of its own."""

import json
from decimal import Decimal

import pytest

from croploss import ask
from croploss.guard import connect, run
from evals.run import HERE, SETS, grade, rows_match

CASES = [c for f in SETS.values() for c in json.loads((HERE / f).read_text())]


@pytest.fixture(scope="module")
def con():
    return connect()


def test_rows_match_ignores_order_and_extra_columns():
    assert rows_match([("Story", 10)], [(1, "story", Decimal("10.00"))])
    assert rows_match([("A", 1), ("B", 2)], [("B", 2), ("A", 1)])


def test_rows_match_rejects_wrong_values_and_wrong_pairs():
    assert not rows_match([(100,)], [(101,)])
    assert not rows_match([("A", 1), ("B", 2)], [("A", 2), ("B", 1)])
    assert not rows_match([("A",)], [("A",), ("B",)])


def test_top_questions_need_the_right_first_row():
    assert rows_match([("Drought",)], [("Drought", 9), ("Hail", 3)], top=True)
    assert not rows_match([("Drought",)], [("Hail", 9), ("Drought", 3)], top=True)


def test_a_share_can_be_a_fraction_or_a_percentage():
    assert rows_match([(0.25,)], [(25.0,)], share=True)
    assert not rows_match([(0.25,)], [(25.0,)])


def test_declining_only_passes_when_it_should(con):
    declined = {"can_answer": False, "blocked": None, "rows": []}
    assert grade(con, {"kind": "refuse"}, declined)[0]
    assert not grade(con, {"kind": "lookup", "sql": ["SELECT 1"]}, declined)[0]
    assert not grade(con, {"kind": "refuse"}, {"error": "the call failed"})[0]


def test_question_ids_are_unique():
    assert len({c["id"] for c in CASES}) == len(CASES)


@pytest.mark.parametrize("case", [c for c in CASES if c["kind"] != "refuse"], ids=lambda c: c["id"])
def test_reference_queries_pass_the_guard_and_return_rows(con, case):
    for sql in case["sql"]:
        _, rows, cut_off = run(con, sql)
        assert rows and not cut_off and all(v is not None for r in rows for v in r)


def test_answer_reports_a_blocked_query(con, monkeypatch):
    reply = {"can_answer": True, "explanation": "", "sql": "SELECT * FROM silver"}
    monkeypatch.setitem(ask.BACKENDS, "stub", lambda *_: reply)
    result = ask.answer(con, "anything", "stub", "any")
    assert result["blocked"] and result["rows"] == []


def test_no_rules_prompt_leaves_the_rules_out():
    assert "loss ratio" in ask.build_prompt()
    assert "loss ratio" not in ask.build_prompt(with_rules=False)
