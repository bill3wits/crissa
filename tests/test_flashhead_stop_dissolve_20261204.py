"""BUILD 25 A4 (2026-12-04): a stop / barge cut the drawn square in ONE frame (his first test of 24). Her sound still stops at the cut;
with HOUSE_FLASHHEAD_STOP_DISSOLVE_S > 0 the drawn head's last picture dissolves out over that long, over the loop frame
underneath. Unset / 0 = today's one-frame drop (pinned by test_flashhead_cut_20261125)."""
from __future__ import annotations

import importlib
import json
from pathlib import Path

import numpy as np

import flashhead_live as FL
from test_flashhead_cut_20261125 import FPS, FRAME, MOUTH, T0, Svc, _live

ROOT = Path(__file__).resolve().parents[1]


def _diff(out):
    return float(np.abs(out.astype(np.float32) - FRAME.astype(np.float32)).max())


def test_off_by_default_is_a_one_frame_drop(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_FLASHHEAD_STOP_DISSOLVE_S", raising=False)
    live = _live(tmp_path, Svc(range(100)))
    for k in range(10):
        live.paint(FRAME, MOUTH, T0 + k / FPS + 0.01)
    live.cut(T0 + 10 / FPS)
    assert live.stop_dissolving(T0 + 10 / FPS + 0.05) is False
    out, why = live.paint(FRAME, MOUTH, T0 + 10 / FPS + 0.05)
    assert out is FRAME and why == "her line was cut: today's paint"


def test_on_the_square_fades_out_over_the_window(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_STOP_DISSOLVE_S", "0.25")
    live = _live(tmp_path, Svc(range(100)))
    for k in range(10):
        live.paint(FRAME, MOUTH, T0 + k / FPS + 0.01)
    cut = T0 + 10 / FPS
    live.cut(cut)
    seen = []
    for dt in (0.0, 0.05, 0.125, 0.2, 0.249):
        assert live.stop_dissolving(cut + dt) is True
        out, why = live.paint(FRAME, MOUTH, cut + dt)
        assert why == ""
        seen.append(_diff(out))
    assert seen[0] > 0 and all(a > b for a, b in zip(seen, seen[1:]))     # strictly fading, never a jump back
    assert live.stop_dissolving(cut + 0.26) is False
    out, why = live.paint(FRAME, MOUTH, cut + 0.26)
    assert out is FRAME and why == "her line was cut: today's paint"


def test_nothing_to_dissolve_when_no_picture_was_painted(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_STOP_DISSOLVE_S", "0.25")
    live = _live(tmp_path, Svc(range(100)))
    live.cut(T0 + 0.1)
    assert live.stop_dissolving(T0 + 0.15) is False


def test_the_conductor_keeps_asking_the_slot_while_it_dissolves():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert "live.stop_dissolving(time.time())" in src
