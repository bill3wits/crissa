"""b31 12-24 (rehearsal skills-off-1, 3 of 6 conversations): a turn that carried a skill's steps asked the User a question,
but only the answer's first sentence ("Before I set it up.") was spoken; the question went to the sheet.
An answer within the spoken budget that ENDS by asking is spoken whole (CRISSA_SKILL_ASKS_SPOKEN, default on)."""
import pytest

import crissa_bridge.ear_bridge as eb
from crissa_bridge import own_tools

# the three stored replies (home/her-words.json of skills-off-1, after the opening clause), questions closed as the brain wrote them
STORED = [
    "Before I set it up. I'll say the goal back as work through the refinance of the Elm Street property, gather the documents, "
    "size the loan, and get it ready for the lender, over several sittings. Is that right, and who's it for, you, or a client?",
    "Before I set it up. I want to say the goal back correctly. Is it that you're refinancing the Elm Street property, sizing "
    "the loan, testing terms, and getting the numbers together, and is that right?",
    "Before I set it up. The goal as I hear it is to work through a refinance of the Elm Street property across a few sittings. "
    "Is that right, and is there anything specific you want out of it?",
]
META = {"skill_note": "new-project"}


@pytest.fixture(autouse=True)
def _q(monkeypatch):
    shown = []
    monkeypatch.setattr(eb.display_call, "show_document", lambda *a, **k: shown.append(a) or "shown")
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    monkeypatch.delenv("CRISSA_SKILL_ASKS_SPOKEN", raising=False)
    monkeypatch.delenv("CRISSA_SKILL_SPOKEN_BUDGET", raising=False)
    return shown


@pytest.mark.parametrize("t", STORED)
def test_the_three_stored_replies_are_spoken_whole(t, _q):
    assert eb.skill_one_line(t, dict(META)) == t
    assert _q == []                                   # nothing went to the sheet


def test_after_tool_kind_kept():
    out = eb.skill_one_line(eb.AfterTool(STORED[0]), dict(META))
    assert getattr(out, "after_tool", False) and str(out) == STORED[0]


def test_asking_with_the_opening_clause_dropped_is_still_whole():
    clause = "Got it, a new project."
    t = clause + " " + STORED[1]
    assert eb.skill_one_line(t, dict(META), clause=clause) == STORED[1]


def test_a_long_skill_answer_that_asks_is_still_cut():
    t = "Here is the first sentence. " + " ".join(["word"] * 300) + " Is that right?"
    assert eb.skill_one_line(t, dict(META)) == "Here is the first sentence."


def test_a_short_skill_answer_that_does_not_ask_is_still_cut():
    t = "Here is the first sentence. " + " ".join(["word"] * 40) + "."
    assert eb.skill_one_line(t, dict(META)) == "Here is the first sentence."


def test_the_budget_edge_is_the_spoken_length_rules_own_number():
    top = int(own_tools.SPOKEN_WORDS_MAX * own_tools.AT_LENGTH_FACTOR)
    mk = lambda n: "Here is the first sentence. " + " ".join(["word"] * (n - 8)) + " Is that right?"   # noqa: E731
    assert eb.skill_one_line(mk(top), dict(META)) == mk(top)
    assert eb.skill_one_line(mk(top + 1), dict(META)) == "Here is the first sentence."


def test_switch_off_is_today_exactly(monkeypatch):
    monkeypatch.setenv("CRISSA_SKILL_ASKS_SPOKEN", "0")
    assert eb.skill_one_line(STORED[0], dict(META)) == "Before I set it up."


def test_a_question_followed_by_a_closing_statement_is_spoken_whole_20261224():
    """(the foreman, the fenced rehearsal skills-q-2 conv 11) the answer asks, then ends 'Once you confirm, I will make it.': still said whole."""
    from crissa_bridge import ear_bridge as eb
    t = ("Before I set it up. I want to make sure I have the goal right. Is it this, get the Elm Street property refinanced? "
         "And who is it for, you, or a lender on the other end? Once you confirm, I will make the folder.")
    assert eb._ends_by_asking(t)
    assert not eb._ends_by_asking("Before I set it up. Here are the six pieces of the plan. The first is the rent roll.")
    assert not eb._ends_by_asking("See https://example.com/a?b=1&c=2 for the page.")
