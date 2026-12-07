"""Fault (a), 12-05 (95; his kit's xspaces-live.log: "demo mode: nothing to play. No recording of your voice is in
place"): the panel's Demo key went dead with no reason. The lap printed its reason AFTER the panel had read the status, and
the panel toasted "Demo on" whatever happened. Now the start is checked first: with nothing to play the lap is not
started, the answer says why (status "refused" + "note", kept 60 s), and the panel toasts that line."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import demo_hold  # noqa: E402

PANEL = (ROOT / "display" / "voiceonly-panel.html").read_text(encoding="utf-8")


@pytest.fixture
def home(monkeypatch, tmp_path):
    for name in ("MODE_FILE", "OFF_FILE", "PID_FILE", "LOG_FILE", "HOLD_FILE", "DEV_FILE"):
        monkeypatch.setattr(demo_hold, name, tmp_path / name.lower())
    started = []
    monkeypatch.setattr(demo_hold, "start_demo", lambda: started.append(1) or True)
    demo_hold.set_mode(True)
    return started


def test_nothing_to_play_is_refused_with_its_reason(home, monkeypatch):
    monkeypatch.setattr(demo_hold, "why_not_demo", lambda: "nothing to play: no recording of your voice is in place")
    st = demo_hold.apply_body({"demo": True})
    assert home == [] and st["demo"] is False
    assert st["refused"].startswith("nothing to play") and st["note"] == st["refused"]


def test_ready_starts_as_before(home, monkeypatch):
    monkeypatch.setattr(demo_hold, "why_not_demo", lambda: "")
    st = demo_hold.apply_body({"demo": True})
    assert home == [1] and not st.get("refused")


def test_the_panel_toasts_the_refusal_not_demo_on():
    a = PANEL.index("function setScript(body)")
    body = PANEL[a:PANEL.index('toast("Demo on.', a)]
    assert "d.refused" in body
