"""12-19: a figure with a unit letter is said whole ('1.199x' -> 'one point one nine nine times'). CRISSA_SPEAKABLE_RATIOS=0 = as before."""
import importlib.util
import pathlib

import pytest

_P = pathlib.Path(__file__).resolve().parents[1] / "lib" / "speakable.py"
_spec = importlib.util.spec_from_file_location("speakable_ratios_t", _P)
sp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sp)


@pytest.fixture(autouse=True)
def _acronym_step_off(monkeypatch):
    """These tests are about the ratio step on its own; the acronym step (CRISSA_SPOKEN_ACRONYMS) has its own file."""
    monkeypatch.setenv("CRISSA_SPOKEN_ACRONYMS", "0")


def say(t):
    """What the voice gets: the bridge's text step, then the voice's own number step."""
    return sp.numbers_to_words(sp.for_speech(t))


CASES = {
    "1.199x": "one point one nine nine times",
    "1.20x": "one point two zero times",
    "0.001": "zero point zero zero one",
    "$6.24M": "six point two four million dollars",
    "$552,800": "five hundred fifty-two thousand eight hundred dollars",
    "$461,049": "four hundred sixty-one thousand forty-nine dollars",
    "trailing-12": "trailing twelve",
    "0.65 seconds": "zero point six five seconds",
    "a 16,000-token prompt": "a sixteen thousand token prompt",
    "24 of 25": "twenty-four of twenty-five",
    "2.7 words a second": "two point seven words a second",
    "12.5%": "twelve point five percent",
    "1.25x DSCR": "one point two five times DSCR",
    "$1.2 million": "one point two million dollars",
    "3.5 years": "three point five years",
    "0.5": "zero point five",
    ".5": "point five",
    "1,234.56": "one thousand two hundred thirty-four point five six",
    "7.0": "seven point zero",
    "1.10": "one point one zero",
    "5x": "five times",
    "1.20\u00d7": "one point two zero times",
    "$1.5MM": "one point five million dollars",
    "250 bps": "two hundred fifty basis points",
    "10x": "ten times",
}


@pytest.mark.parametrize("src,want", list(CASES.items()))
def test_forms(src, want):
    assert say(src) == want


def test_not_ratios():
    for t in ("0x1F", "4x4", "a box x", "3 x 4 grid", "x86"):
        assert "times" not in say(t), t


def test_real_replies_whole():
    a = ("The actual trailing-12 NOI is $552,800, and annual debt service on the $6.24M loan is $461,049, so DSCR is 1.199x. "
         "That's just below the 1.20x covenant, short by a hair, 0.001.")
    out = say(a)
    assert "one point one nine nine times" in out and "one point two zero times covenant" in out
    assert "trailing twelve NOI" in out and "six point two four million dollars loan" in out
    assert "zero point zero zero one." in out
    assert not any(c.isdigit() for c in out)
    b = "the deal comes in at 1.199x, short by 0.001. That's roughly a $460 NOI gap"
    out = say(b)
    assert "one point one nine nine times, short by zero point zero zero one." in out
    assert not any(c.isdigit() for c in out)


def test_screen_unchanged():
    src = "DSCR is 1.199x (5x) at 250 bps, trailing-12."
    assert sp.strip_unspeakable(src) == sp.strip_unspeakable(src, spoken=False)
    assert "1.199x" in sp.strip_unspeakable(src) and "trailing-12" in sp.strip_unspeakable(src)


def test_screen_same_with_switch_off(monkeypatch):
    src = "DSCR is 1.199x (5x) at 250 bps, trailing-12, .5, $1.5MM."
    on = sp.strip_unspeakable(src)
    monkeypatch.setenv("CRISSA_SPEAKABLE_RATIOS", "0")
    assert on == sp.strip_unspeakable(src)


def test_switch_off_is_today(monkeypatch):
    monkeypatch.setenv("CRISSA_SPEAKABLE_RATIOS", "0")
    assert say("DSCR 1.199x") == "DSCR 1.199x"
    assert say("trailing-12") == "trailing-twelve"
    assert say("a 16,000-token prompt") == "a sixteen thousand-token prompt"
    assert say("250 bps") == "two hundred fifty bps"
    assert say(".5") == ".5"
    assert say("$1.5MM") == "one dollar and fifty cents MM"
    assert say("5x") == "5x"
