"""12-15 (his: 'Try start with a pause like sip water. Makes sense before a reading.'): the desk's reading opens on ONE pause clip, so the drawing is ahead of
the voice from the first word. CRISSA_READING_SIP (default 0 until his eye). Scripted on house-speak's real wait under his Wall's settings (the World of
test_relief_valve_20261205): no port, no card, nothing aloud."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "tests")]
import test_relief_valve_20261205 as T  # noqa: E402
from test_relief_valve_20261205 import fresh  # noqa: E402,F401

hs = T.hs
WALL_KEYS = ("HOUSE_RELIEF_VALVE", "HOUSE_SPEAK_STALL", "HOUSE_STALL", "HOUSE_FLASHHEAD_SIZED", "HOUSE_FLASHHEAD_FIRST_PIECE")
READING = ("The memorandum describes a ninety-six unit garden style apartment community in suburban Phoenix, acquired in two thousand eighteen "
           "and renovated in phases since, with an average in place rent of one thousand four hundred dollars a month.")        # about 14 s


@pytest.fixture(autouse=True)
def wall_settings(fresh, monkeypatch):
    env = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]
    for k, v in env.items():
        if k.startswith(WALL_KEYS):
            monkeypatch.setenv(k, str(v))
    monkeypatch.delenv("CRISSA_READING_SIP", raising=False)


def _world(monkeypatch, text=READING, switch="1", plate_key="v2-desk-loop"):
    if switch is not None:
        monkeypatch.setenv("CRISSA_READING_SIP", switch)
    w = T.World(monkeypatch, rho=0.95, quiet=0.95, recent=(0.95,) * 4)      # a QUIET card: no measured load
    hs._PIECE_TEXT["text"] = text
    monkeypatch.setattr(hs, "inreply_why", lambda *a, **k: (False, "no earlier piece of this reply"))
    monkeypatch.setattr(hs, "_plate_clock", lambda *a, **k: {"key": plate_key, "frame": 0, "frames": 100, "at": 0.0, "fps": 24.0})
    return w


def test_a_reading_at_the_desk_opens_on_one_pause_clip(monkeypatch):
    w = _world(monkeypatch)
    w.wait()
    v = hs._LINE["relief_valve"]
    assert v["act"] == "hold" and v.get("sip") is True and v["rule"] == "trigger-need" and 1.0 <= v["hold_s"] <= 2.5
    assert len(w.asks()) == 1 and w.t > w.t0 + 0.5


def test_switch_off_is_today(monkeypatch):
    w = _world(monkeypatch, switch=None)
    w.wait()
    assert w.asks() == [] and "keeps its own guards" in str(hs._LINE["relief_valve"].get("why"))


def test_a_short_piece_gets_no_sip(monkeypatch):
    w = _world(monkeypatch, text="Okay, one moment.")
    w.wait()
    assert w.asks() == []


def test_in_the_pose_the_sip_is_not_asked_the_pose_has_its_own_floor(monkeypatch):
    w = _world(monkeypatch, plate_key="v2-knees-loop-read")
    w.wait()
    assert w.asks() == []


def test_a_later_piece_is_never_given_a_sip(monkeypatch):
    w = _world(monkeypatch)
    monkeypatch.setattr(hs, "inreply_why", lambda *a, **k: (True, "an earlier piece"))
    w.wait()
    assert hs._LINE["relief_valve"].get("sip") is None
