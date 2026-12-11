"""A14 part 2, step 2 (build 28): the agent's NAME said alone over her reading must cut her. Measured 12-10 on his
Wall: the recogniser wrote his "Crissa" as Krisa / Chrisa (already on the cut list), Kresta and Kristen (not). Those, and
the spellings a quick probe of the recogniser with five synthetic voices wrote (Chriser, Criser, Chrisser, Crisser:
11 of 45 clips), join the list that CUTS her line while she is on the air. NOT the wake tables (wake.CRISSA_HEARD has
its own measured table, and Kristen is a common name there: NOT_HER). Only while the worn agent is Crissa. Kill:
CRISSA_BARGE_NAME_SIBLINGS=0. No sound, model or network."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from crissa_ear import barge as EB
from crissa_ear import turn_end

HER = "In the beginning God created the heaven and the earth and the earth was without form"
SIB = ("kresta", "kristen", "chriser", "criser", "chrisser", "crisser")


@pytest.fixture(autouse=True)
def _rule(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_WORDS_ONLY", "1")
    monkeypatch.delenv("CRISSA_BARGE_NAME_SIBLINGS", raising=False)
    EB.reset_settings()


def _worn(monkeypatch, name):
    class H:
        @staticmethod
        def her_name():
            return name
    monkeypatch.setattr(turn_end, "_zh", lambda: H)


@pytest.mark.parametrize("w", SIB)
def test_the_siblings_cut_her_alone_and_after_a_greeting(monkeypatch, w):
    _worn(monkeypatch, "Crissa")
    for text in (w.capitalize() + ".", "Hey, " + w.capitalize() + ".", w.capitalize() + ", stop."):
        v = EB.judge_words(text, HER)
        assert v["strength"] == 2, (text, v)


def test_today_s_readings_krisa_and_chrisa_were_already_names(monkeypatch):
    _worn(monkeypatch, "Crissa")
    for t in ("Krisa.", "Chrisa."):
        assert EB.judge_words(t, HER)["strength"] == 2


@pytest.mark.parametrize("w", SIB)
def test_an_agent_with_another_name_gets_none_of_them(monkeypatch, w):
    _worn(monkeypatch, "Ada")
    assert w not in EB.her_names()
    assert EB.judge_words(w.capitalize() + ".", HER)["strength"] < 2


def test_the_kill_switch_restores_today(monkeypatch):
    _worn(monkeypatch, "Crissa")
    monkeypatch.setenv("CRISSA_BARGE_NAME_SIBLINGS", "0")
    for w in SIB:
        assert w not in EB.her_names()
    assert EB.judge_words("Kristen.", HER)["strength"] < 2


def test_a_sibling_in_the_middle_of_a_sentence_is_still_not_a_call(monkeypatch):
    _worn(monkeypatch, "Crissa")
    assert EB.judge_words("I told Kristen about the plan yesterday.", HER)["strength"] < 2


def test_the_near_name_rule_does_not_grow_the_new_spellings(monkeypatch):
    _worn(monkeypatch, "Crissa")
    assert EB.judge_words("Kristens.", HER)["strength"] < 2
    assert EB.judge_words("Krestas.", HER)["strength"] < 2


def test_the_wake_tables_are_untouched(monkeypatch):
    from crissa_bridge import wake
    for w in SIB:
        assert w not in wake.CRISSA_HEARD
    for t in ("Kristen.", "Hey, Kristen.", "Kresta.", "Chriser."):
        assert not wake.wake_match(t).get("hit"), t


def test_kristen_while_she_is_silent_wakes_nothing_and_cuts_nothing(monkeypatch):
    """She is not on the air: the ear opens no look lane (no episode, no window), and the wake does not hit."""
    from crissa_bridge import wake
    _worn(monkeypatch, "Crissa")
    spec = importlib.util.spec_from_file_location("_r17h", Path(__file__).parent / "test_round17_barge_20261013.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    st = m._Probe(["Kristen."] * 20, strengths={"Kristen.": 2})
    metas, _el = m._run_loop(monkeypatch, speech=[False] * 2 + [True] * 4, probe=st.p, on_air=False, armed=False)
    assert not st.windows and not st.told
    assert not wake.wake_match("Kristen.").get("hit")
