"""12-07, his test of 26: 'a habit we used to have but lost' (say a request back when unsure or it seems off, like a weird title).
(a) one standing sentence in her rule; (b) the reading source's miss lines say what she understood and wait for his yes or the
title again. Kill EAR_BRIDGE_SAY_BACK=0."""
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import ear_bridge as EB  # noqa: E402
from crissa_bridge import reading_source as rs  # noqa: E402


def test_her_rule_carries_the_sentence():
    assert "I think you asked me to ..., is that right?" in EB.SYSTEM_LANGUAGE and EB.SAY_BACK_RULE in EB.SYSTEM_LANGUAGE


def test_the_miss_line_says_what_she_understood_first(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_SAY_BACK", raising=False)
    line = rs.say_back_miss("Genesis 1", rs.NOT_FOUND_LINE % "Genesis 1")
    assert line.startswith("I think you asked me to read Genesis 1, and I couldn't find that. Is that right?") and "tell me the title again" in line


def test_the_rule_waits_for_their_answer_not_his():
    assert "wait for their answer" in EB.SAY_BACK_RULE and "his answer" not in EB.SAY_BACK_RULE


def test_the_kill_is_the_old_bare_line(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SAY_BACK", "0")
    assert rs.say_back_miss("X", "I couldn't find X on the web.") == "I couldn't find X on the web."
