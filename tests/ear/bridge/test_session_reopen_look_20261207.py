"""12-07, his test of 26: 'it has me as Guest for a refusal but no FF tried to auth me'. After a TYPED line's reply the bridge's
after-reply extension reopened a dropped spoken session with no camera look (the look was asked only when a session OPENS),
so the next spoken turn found the window 'already open', read a 38 s old face stamp and was a Guest. A window that is open
without a look gets the open's look at the next spoken turn. Kill: EAR_BRIDGE_LOOK_ON_REOPEN=0 (the old rule)."""
from pathlib import Path

from crissa_bridge import ear_bridge as B

SRC = (Path(__file__).resolve().parents[3] / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")


def test_a_window_open_without_a_look_is_looked_at_the_next_spoken_turn(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_LOOK_ON_REOPEN", raising=False)
    assert B.session_open_needs_look(0.0, False) is True          # a plain open: the look, as before
    assert B.session_open_needs_look(100.0, True) is False        # an open window that already looked: nothing new
    assert B.session_open_needs_look(100.0, False) is True        # reopened by the after-reply extension: no look yet


def test_the_old_rule_is_one_switch_away(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_LOOK_ON_REOPEN", "0")
    assert B.session_open_needs_look(100.0, False) is False and B.session_open_needs_look(0.0, False) is True


def test_hold_session_asks_the_helper_and_the_window_length_is_unchanged():
    body = SRC.split("    def hold_session(")[1].split("    def drop_session(")[0]
    assert "session_open_needs_look(was, session_looking)" in body
    assert "session_until = max(was, until) if was else until" in body        # the window's length rule, untouched
    assert "if was:\n            return" not in body                       # the old early return before the look
