"""skill_one_line speaks the first sentence of her answer; when that sentence only repeats the lead-in already on the air
(demo cases run6-8: 'Looking for the sample lease now.' then the facts) the lead-in sentence is dropped first, so the
first spoken sentence of the answer is the fact. Model-free."""
import pytest

import crissa_bridge.ear_bridge as eb

LEAD = "Looking for the sample lease now."
ANSWER = LEAD + " The rent is 2,400 dollars a month for 14 Harbor Street. The term is three years. Notice is sixty days."


@pytest.fixture(autouse=True)
def _shown(monkeypatch):
    monkeypatch.setattr(eb.display_call, "show_document", lambda *a, **k: "shown")
    monkeypatch.setattr(eb, "_log", lambda ev: None)


def test_without_the_clause_it_is_as_before():
    out = eb.skill_one_line(ANSWER, {"skill_note": "file-brief"})
    assert out == LEAD


@pytest.mark.parametrize("clause", [LEAD, "Looking for the sample lease now", "looking for the SAMPLE lease, now!"])
def test_a_leading_repeat_of_the_clause_is_dropped(clause):
    out = eb.skill_one_line(ANSWER, {"skill_note": "file-brief"}, clause=clause)
    assert out == "The rent is 2,400 dollars a month for 14 Harbor Street."


def test_an_answer_that_is_only_the_clause_is_kept():
    assert eb.skill_one_line(LEAD, {"skill_note": "file-brief"}, clause=LEAD) == LEAD


def test_after_tool_kind_is_kept():
    out = eb.skill_one_line(eb.AfterTool(ANSWER), {"skill_note": "file-brief"}, clause=LEAD)
    assert getattr(out, "after_tool", False)
