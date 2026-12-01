"""(e4 2026-11-28, his traced run 10:48) the first line after a player restart was left to the tiles: the drawn head's slot was
made by house-speak's own read of _flashhead_field at that line's start, had no answer from its service yet (lead_ready False),
so her sound was not held for the first picture. HOUSE_FLASHHEAD_SLOT_AT_BOOT=1 makes the slot at boot. Model-free."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("fh_sound_lead_helpers", ROOT / "tests" / "test_flashhead_sound_lead_20261124.py")
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)


def _ns(mode, slot, monkeypatch):
    ns = H._field_ns(mode, slot=slot, monkeypatch=monkeypatch)
    return H._lift({"_flashhead_slot_at_boot", "_flashhead_field", "_w2l_device", "_w2l_live", "_flashhead_loop_clock"}, ns)


def test_off_by_default_the_slot_is_made_on_first_need(monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_SLOT_AT_BOOT", raising=False)
    ns = _ns("flashhead", H._Slot(True), monkeypatch)
    ran = []
    assert ns["_flashhead_slot_at_boot"](delay_s=0, spawn=lambda f: ran.append(f) or f()) is False
    assert ran == [] and ns["_W2L_LIVE"] is None


def test_on_the_slot_is_made_at_boot_before_any_line(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_SLOT_AT_BOOT", "1")
    slot = H._Slot(True)
    ns = _ns("flashhead", slot, monkeypatch)
    assert ns["_flashhead_slot_at_boot"](delay_s=0, spawn=lambda f: f()) is True
    assert ns["_W2L_LIVE"] is slot                                     # made before her first line asks
    assert ns["_flashhead_field"]()["flashhead"]["answering"] is True   # its ping answered: her sound is held for it


def test_on_but_tiles_mode_or_a_render_never_makes_it(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_SLOT_AT_BOOT", "1")
    ns = _ns("off", H._Slot(True), monkeypatch)
    assert ns["_flashhead_slot_at_boot"](delay_s=0, spawn=lambda f: f()) is False and ns["_W2L_LIVE"] is None


def test_the_player_calls_it_once_before_serving():
    cond = (ROOT / "scripts" / "house-conductor.py").read_text()
    i, j = cond.index("    _flashhead_slot_at_boot()"), cond.index("    srv = ThreadingHTTPServer((HOST, PORT), Handler)")
    assert cond.count("    _flashhead_slot_at_boot()") == 1 and i < j
