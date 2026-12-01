"""The brain-busy file for the drawing service's think gate (2026-11-25, house-rails-09 with house-rails-1d; A7: her brain
runs at 50 tok/s instead of 122 while FlashHead draws). <home>/run/brain-busy.json {"since", "token", "why"} is written
when a turn goes to her brain and removed when her first clause is in hand or the turn ends. Dark:
EAR_BRIDGE_BRAIN_BUSY_SIGNAL=1."""
from __future__ import annotations

import json
from pathlib import Path

from crissa_bridge import think_gate as G

ROOT = Path(__file__).resolve().parents[3]
SRC = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()


def test_off_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_BRAIN_BUSY_SIGNAL", raising=False)
    G.busy(3, home=tmp_path)
    assert not G.path(tmp_path).exists()
    G.done(home=tmp_path)                                       # nothing to remove: no error


def test_on_writes_since_token_why_atomically_and_done_removes_it(tmp_path, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_BRAIN_BUSY_SIGNAL", "1")
    G.busy(7, home=tmp_path, now=1000.5)
    d = json.loads(G.path(tmp_path).read_text())
    assert d == {"since": 1000.5, "token": 7, "why": "first_clause"}
    assert not list((tmp_path / "run").glob("*.tmp"))          # written by rename, no half file left
    G.busy(8, home=tmp_path, now=1001.0)                       # a re-send (his rule): the newest turn
    assert json.loads(G.path(tmp_path).read_text())["token"] == 8
    G.done(home=tmp_path)
    assert not G.path(tmp_path).exists()
    G.done(home=tmp_path)                                       # twice is fine


def test_the_bridge_raises_it_at_dispatch_and_drops_it_at_the_clause_and_the_end():
    disp = SRC.split("def dispatch(user: str, meta: dict) -> None:", 1)[1]
    assert disp.index("t_turn = time.time()") < disp.index("think_gate.busy(_cancel_token)") < disp.index("presence = _get(")
    kick = SRC.split("    def _kick_clause(clause: str) -> None:", 1)[1].split("\n        def _run", 1)[0]
    assert "think_gate.done()" in kick
    fin = SRC.split("def _finish_dispatch(", 1)[1].split("\ndef ", 1)[0]
    assert "think_gate.done()" in fin
