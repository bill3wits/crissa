"""E3 fix 2 (build 26, HOUSE_STALL_WARM_PAUSE_SHORT, dark): the plain hold is warm though it is no longer a stall film.

The relief valve plays the plain hold (HOUSE_RELIEF_VALVE_HOLD_KEY, default v2-pause-hold) at a paragraph end, and the
silent-fill ladder's short rung takes the role pause_short. The player warmed only roles.stall (and the spoken roles):
once the hold leaves roles.stall (E3 fix 3, the role move) it would be decoded on its first use, inside a wait. With the
switch on, both warm lists (the start's "stall films warm" and _stall_warm) add the pause_short clips and the hold key.
The conductor cannot be imported here (cv2, the card), so the three functions are taken from its source and run."""
from __future__ import annotations

import ast
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import tool_work_down  # noqa: E402

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
WANT = ("_stall_warm_pause_short_keys", "_stall_warm", "_stall_warm_at_start")
HUB = "v2-listen-screen"
HOLD = "v2-pause-hold"


def _funcs():
    tree = ast.parse(COND)
    got = {n.name: ast.get_source_segment(COND, n) for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in WANT}
    return got


class Graph:
    """A library whose hold clip sits ONLY in pause_short (after the role move); one stall film stays in stall."""

    def __init__(self):
        self.clips = {HOLD: {"start": HUB}, "v2-stall-sip": {"start": HUB}, HUB: {"start": HUB}}
        self.roles = {"stall": ["v2-stall-sip"], "pause_short": [HOLD]}
        self.listen_loop = HUB

    def role_pool(self, role):
        return list(self.roles.get(role) or [])

    def row(self, k):
        return self.clips.get(k)

    def compose_ok(self, k):
        return True

    def start(self, k):
        return HUB if k else None


class Lib:
    def __init__(self):
        self.decoded = []

    def frames(self, k):
        self.decoded.append(k)
        return [0] * 10


class PH:
    def __init__(self):
        self.seq = type("S", (), {"graph": Graph()})()
        self.lib = Lib()
        self.key = HUB


def _ns(ph, printed):
    ns = {"os": os, "time": time, "tool_work_down": tool_work_down, "STATE": {"playhead": ph}, "STALL_SPOKEN": False,
          "action": lambda *a: None, "print": lambda *a, **k: printed.append(a[0] if a else "")}
    fs = _funcs()
    missing = [n for n in WANT if n not in fs]
    assert not missing, "not in the conductor: %s" % missing
    for n in WANT:
        exec(compile(fs[n], "house-conductor.py:" + n, "exec"), ns)
    return ns


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("HOUSE_STALL_WARM_PAUSE_SHORT", "HOUSE_RELIEF_VALVE_HOLD_KEY", "HOUSE_STALL_SPOKEN"):
        monkeypatch.delenv(k, raising=False)


def test_a_library_whose_hold_clip_is_only_in_pause_short_is_warm_at_start(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_WARM_PAUSE_SHORT", "1")
    ph, printed = PH(), []
    _ns(ph, printed)["_stall_warm_at_start"]()
    assert HOLD in ph.lib.decoded and "v2-stall-sip" in ph.lib.decoded
    assert any("stall films warm: 2 of 2" in p for p in printed), printed


def test_the_route_warm_takes_it_too(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_WARM_PAUSE_SHORT", "1")
    ph = PH()
    _ns(ph, [])["_stall_warm"](ph)
    assert HOLD in ph.lib.decoded


def test_the_valve_hold_key_is_warm_even_when_no_role_names_it(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_WARM_PAUSE_SHORT", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_HOLD_KEY", "v2-pause-other")
    ph = PH()
    ph.seq.graph.clips["v2-pause-other"] = {"start": HUB}
    _ns(ph, [])["_stall_warm_at_start"]()
    assert "v2-pause-other" in ph.lib.decoded and HOLD in ph.lib.decoded


def test_off_is_today_only_stall(monkeypatch):
    ph, printed = PH(), []
    _ns(ph, printed)["_stall_warm_at_start"]()
    assert ph.lib.decoded == ["v2-stall-sip"]
    ph2 = PH()
    _ns(ph2, [])["_stall_warm"](ph2)
    assert ph2.lib.decoded == ["v2-stall-sip"]


def test_a_hold_key_not_in_the_library_is_never_asked_for(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_WARM_PAUSE_SHORT", "1")
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_HOLD_KEY", "v2-not-here")
    ph = PH()
    _ns(ph, [])["_stall_warm_at_start"]()
    assert "v2-not-here" not in ph.lib.decoded
