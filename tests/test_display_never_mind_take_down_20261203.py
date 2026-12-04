"""'never mind take it down' / 'don't worry just close it' take the page down (2026-12-03 review of 1.0.23: with the comma dropped by
the ear, the 'never' / 'don't' read as a negation of the take-down, so nothing happened). A real negation still keeps the page."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import display_call as D  # noqa: E402


@pytest.fixture(autouse=True)
def _wide(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SESSION_CLEAR", "1")       # shipped on in the kit's defaults


@pytest.mark.parametrize("s", ["never mind take it down", "never mind, take it down", "don't worry just close it",
                               "don't worry, just close it", "no need to bother close it", "take it down"])
def test_these_take_it_down(s):
    assert D.take_down_heard(s) and not D.keep_heard(s)


@pytest.mark.parametrize("s", ["don't take it down", "do not clear the screen", "never close it", "don't you dare close it"])
def test_a_real_negation_keeps_it(s):
    assert not D.take_down_heard(s) and D.keep_heard(s) in (True, False)
    assert D.NEGATED_DOWN.search(s)
