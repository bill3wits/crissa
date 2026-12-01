"""(e4 2026-11-28, from ae's findings) (1) one log line per piece from the player's slot, always on: drawn / tiles / bare, its
frame counts and why it closed. (2) The tile prebake child (--mouth-patch-prefill) never makes a drawn-head slot
(HOUSE_FLASHHEAD_PREFILL_NO_SLOT=1): it fed the service and fetched pictures beside the player's own slot. Model-free."""
from __future__ import annotations

import base64
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import flashhead_live as FL  # noqa: E402

SR = 24000


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _rows(t0, n, name):
    blob = base64.b64encode(b"\x01\x00" * 2400).decode()
    return [[round(t0 + i * 0.1, 4), blob, name] for i in range(n)]


def _piece(capfd):
    return [json.loads(l.split("] ", 1)[1]) for l in capfd.readouterr().err.splitlines() if l.startswith("[flashhead-piece]")]


def test_one_line_per_piece_names_drawn_tiles_or_bare_and_why(monkeypatch, capfd):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LINE_BY_NAME", "1")
    clock = Clock(1000.0)
    live = FL.Live(url="http://127.0.0.1:9", start=False, clock=clock)
    live.feed(_rows(1000.0, 10, "A"), SR)
    live.gens += 20; live._ln = "drawn"                            # 20 frames drawn
    live.feed(_rows(1001.5, 10, "B"), SR)                          # B's rows close A
    live.misses += 7; live._ln = "left"                            # B left to the tiles
    clock.t = 1003.0
    live.feed([], SR)                                              # B ends
    live.feed(_rows(1003.0, 5, "C"), SR)
    clock.t = 1004.0
    live.feed([], SR)                                              # C: nothing painted
    got = _piece(capfd)
    assert [(p["line"], p["result"]) for p in got] == [("A", "drawn"), ("B", "tiles"), ("C", "bare")]
    assert got[0]["drawn_frames"] == 20 and got[1]["tile_frames"] == 7
    assert "another line" in got[0]["why_closed"] and got[1]["why_closed"] == "no rows on the sheet"


_h = importlib.util.spec_from_file_location("fh_lead_helpers_pf", ROOT / "tests" / "test_flashhead_sound_lead_20261124.py")
H = importlib.util.module_from_spec(_h)
_h.loader.exec_module(H)


def _ns(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", argv)
    ns = H._field_ns("flashhead", slot=H._Slot(True), monkeypatch=monkeypatch)
    ns["sys"] = sys
    return H._lift({"_prefill_no_slot", "_w2l_live", "_w2l_device", "_flashhead_field", "_flashhead_loop_clock"}, ns)


def test_the_prebake_child_makes_no_slot_with_the_switch(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_PREFILL_NO_SLOT", "1")
    assert _ns(monkeypatch, ["house-conductor.py", "--mouth-patch-prefill"])["_w2l_live"]() is None
    assert _ns(monkeypatch, ["house-conductor.py"])["_w2l_live"]() is not None          # the player still makes its own


def test_off_the_prebake_child_makes_one_as_today(monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_PREFILL_NO_SLOT", raising=False)
    assert _ns(monkeypatch, ["house-conductor.py", "--mouth-patch-prefill"])["_w2l_live"]() is not None
