"""(rr) 2026-12-05: his 14:07 reading showed "for you.. In the beginning" and "God s Spirit" (CRISSA_SPEAKABLE_TEXT_FIX)."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SP_PATH = Path(os.environ.get("HOUSE_TEST_RR_SPEAKABLE_PATH") or ROOT / "lib" / "speakable.py")

LEAD = "Pulling up Genesis chapter one for you."
READING = ("In the beginning, God created the heavens and the earth. The earth was formless and empty. Darkness was on "
           "the surface of the deep and God’s Spirit was hovering over the surface of the waters.")


def _sp():
    spec = importlib.util.spec_from_file_location("rr_speakable", SP_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("CRISSA_SPEAKABLE_TEXT_FIX", "1")
    return _sp()


@pytest.fixture
def off(monkeypatch):
    monkeypatch.delenv("CRISSA_SPEAKABLE_TEXT_FIX", raising=False)
    return _sp()


def test_his_1407_join_has_one_full_stop(on):
    out = on.for_display(LEAD + "\n\n" + READING)
    assert "for you.." not in out
    assert "for you. In the beginning" in out


def test_his_1407_curly_apostrophe_kept(on):
    out = on.for_display(READING)
    assert "God s Spirit" not in out
    assert "God's Spirit" in out


@pytest.mark.parametrize("mark", ["’", "‘", "ʼ"])
def test_each_apostrophe_mark_inside_a_word(on, mark):
    assert on.for_display(f"It{mark}s here.") == "It's here."


def test_the_mouth_gets_the_same(on):
    sp = on.for_speech(LEAD + "\n\n" + READING, max_chars=4000) if "max_chars" in on.for_speech.__code__.co_varnames \
        else on.for_speech(LEAD + "\n\n" + READING)
    assert "God's Spirit" in sp and ".." not in sp


def test_quotes_still_stripped(on):
    out = on.for_display("God said, “Let there be light,” and there was light. ‘Yes’ he said.")
    assert "“" not in out and "”" not in out and "‘" not in out and "’" not in out
    assert "Let there be light" in out


def test_a_break_without_an_end_still_gets_its_stop(on):
    assert on.for_display("Chapter one\n\nIn the beginning") == "Chapter one. In the beginning"


def test_a_break_after_question_and_bang(on):
    assert on.for_display("Ready?\n\nHere it is!\n\nGo.") == "Ready? Here it is! Go."


def test_off_is_today(off):
    assert off.for_display(LEAD + "\n\n" + READING).count("for you.. In") == 1
    assert "God s Spirit" in off.for_display(READING)
