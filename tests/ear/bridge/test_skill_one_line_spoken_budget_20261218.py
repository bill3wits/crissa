"""b30 12-18 talkfix: a short answer the User asked to HEAR was cut to its first line because the brain looked a skill up on that turn.
An answer within the spoken-length budget is not 'at length': it is spoken whole (CRISSA_SKILL_SPOKEN_BUDGET, default on)."""
import pytest

import crissa_bridge.ear_bridge as eb
from crissa_bridge import own_tools


@pytest.fixture(autouse=True)
def _q(monkeypatch):
    monkeypatch.setattr(eb.display_call, "show_document", lambda *a, **k: "shown")
    monkeypatch.setattr(eb, "_log", lambda ev: None)
    monkeypatch.delenv("CRISSA_SKILL_SPOKEN_BUDGET", raising=False)


def _words(n):
    return "Here is the first sentence. " + " ".join(["word"] * (n - 5)) + "."


def test_a_short_answer_on_a_look_up_turn_is_spoken_whole():
    t = _words(70)
    assert len(t.split()) == 70
    assert eb.skill_one_line(t, {"skill_read": True}) == t


def test_after_tool_kind_kept_whole():
    out = eb.skill_one_line(eb.AfterTool(_words(70)), {"skill_read": True})
    assert getattr(out, "after_tool", False) and str(out) == _words(70)


def test_a_long_answer_is_cut_as_before():
    t = _words(300)
    assert eb.skill_one_line(t, {"skill_read": True}) == "Here is the first sentence."


def test_the_budget_is_the_spoken_length_rules_own_number():
    n = own_tools.SPOKEN_WORDS_MAX
    assert f"{n} words or fewer" in own_tools.SPOKEN_LINE
    top = int(n * own_tools.AT_LENGTH_FACTOR)          # "at length" starts clearly past the budget (a 95-word summary was cut live, 12-18 22:05)
    assert eb.skill_one_line(_words(n + 5), {"skill_read": True}) == _words(n + 5)
    assert eb.skill_one_line(_words(top), {"skill_read": True}) == _words(top)
    assert eb.skill_one_line(_words(top + 1), {"skill_read": True}) == "Here is the first sentence."


def test_steps_carried_turns_keep_the_old_rule():
    t = _words(70)
    assert eb.skill_one_line(t, {"skill_note": "x", "skill_read": True}) == "Here is the first sentence."


def test_switch_off_is_today_exactly(monkeypatch):
    monkeypatch.setenv("CRISSA_SKILL_SPOKEN_BUDGET", "0")
    assert eb.skill_one_line(_words(70), {"skill_read": True}) == "Here is the first sentence."
