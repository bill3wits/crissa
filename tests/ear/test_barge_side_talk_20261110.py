"""2026-11-10 (the User, after "Be kidding! Got three." cut her while she read): "we had stop words in an array for anything like hang on, wait, her name -
any of that stops her - but 'oh wow look at that' or 'yes, okay, uh huh' do not stop her." Round 29's 'three words that are not hers cut her' rule is
behind CRISSA_BARGE_WORDS_TO_CUT=3 and OFF by default (0) since cut 7; the stop-word list and her name cut as before."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "lib"))

from crissa_ear import barge as B  # noqa: E402


def verdict(text: str) -> dict:
    words = re.findall(r"[a-z']+", text.lower())
    return B.judge_interrupt(words, text.lower(), [], None, {})


def test_chatter_over_her_does_not_cut_her(monkeypatch):
    monkeypatch.delenv("CRISSA_BARGE_WORDS_TO_CUT", raising=False)
    for t in ("Oh wow look at that", "Be kidding! Got three.", "yes okay uh huh", "That is really something else"):
        assert verdict(t)["strength"] == 0, t


def test_a_stop_word_or_her_name_still_cuts_her(monkeypatch):
    monkeypatch.delenv("CRISSA_BARGE_WORDS_TO_CUT", raising=False)
    for t in ("hang on", "wait", "hold on a second", "stop", "Crissa", "Hey Crissa stop"):
        assert verdict(t)["strength"] == 2, t


def test_round_29s_rule_is_back_with_its_switch(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_WORDS_TO_CUT", "3")
    r = verdict("Be kidding! Got three.")
    assert r["strength"] == 2 and r["why"] == "three_words"
