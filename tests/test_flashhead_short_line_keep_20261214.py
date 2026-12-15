"""12-14 (his callout case): a line whose sound fits the pictures already drawn is not let go for its quiet tail (HOUSE_FLASHHEAD_SHORT_LINE_KEEP).
Fake service, no card. The case: a 1.04 s callout, 28 pictures (1.12 s) drawn, the tail chunk late."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "tests")]
_s = importlib.util.spec_from_file_location("live_tests_short", ROOT / "tests" / "test_flashhead_live_20261124.py")
TL = importlib.util.module_from_spec(_s)
_s.loader.exec_module(TL)
FL = TL.FL


def _short_line(tmp_path, monkeypatch, keep):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    monkeypatch.setenv("HOUSE_FLASHHEAD_DEAD_LINE", "1")
    monkeypatch.setenv("HOUSE_FLASHHEAD_SHORT_LINE_KEEP", "1" if keep else "0")
    svc = TL.FakeService(n_pictures=28)
    live = TL._live(tmp_path, svc)
    live.feed([TL._row(TL.T0, seconds=1.04)], 24000)
    live.pump()
    live._svc_line_end = TL.T0 + 1.6             # the service says the tail pictures reach 1.6 s
    return live, svc


def test_a_short_lines_tail_is_held_not_let_go(tmp_path, monkeypatch):
    live, svc = _short_line(tmp_path, monkeypatch, True)
    for t in (0.3, 0.9, 1.1):
        _, why = live.paint(TL.FRAME, TL.MOUTH, TL.T0 + t)
        assert why == ""
    for t in (1.2, 1.3, 1.45, 1.55):                         # past the last picture (1.12 s) and the hold cap: the tail
        out, why = live.paint(TL.FRAME, TL.MOUTH, TL.T0 + t)
        assert why == "" and out is not TL.FRAME, (t, why)   # the last drawn picture stays
    assert live.let_go == 0 and live.misses == 0 and live.short_kept == 4
    out, why = live.paint(TL.FRAME, TL.MOUTH, TL.T0 + 1.8)    # past the line's end: the film's own frame, nothing counted
    assert out is TL.FRAME and why == "after the line's last sound" and live.let_go == 0 and live.misses == 0
    live.pump()
    lets = [b for p, b in svc.posts if p == "/line/let_go"]
    assert len(lets) == 1                                    # the card goes to the next piece, told once


def test_switch_off_is_today_the_tail_is_let_go(tmp_path, monkeypatch):
    live, _svc = _short_line(tmp_path, monkeypatch, False)
    for t in (0.3, 0.9, 1.1):
        live.paint(TL.FRAME, TL.MOUTH, TL.T0 + t)
    for t in (1.2, 1.3):
        live.paint(TL.FRAME, TL.MOUTH, TL.T0 + t)
    _, why = live.paint(TL.FRAME, TL.MOUTH, TL.T0 + 1.2 + FL.HOLD_CAP_S + 0.04)
    assert why.startswith("let go of the line (picture late") and live.let_go == 1 and live.short_kept == 0


def test_a_long_line_is_not_held_by_this_rule(tmp_path, monkeypatch):
    """the sound reaches 3 s but only 28 pictures (1.12 s) are in hand: the pictures do not cover the sound: today's rule (hold, then let go)"""
    monkeypatch.setenv("HOUSE_FLASHHEAD_SHORT_LINE_KEEP", "1")
    svc = TL.FakeService(n_pictures=28)
    live = TL._live(tmp_path, svc)
    live.feed([TL._row(TL.T0, seconds=3.0)], 24000)
    live.pump()
    live.paint(TL.FRAME, TL.MOUTH, TL.T0 + 0.5)
    live.paint(TL.FRAME, TL.MOUTH, TL.T0 + 1.3)
    _, why = live.paint(TL.FRAME, TL.MOUTH, TL.T0 + 1.3 + FL.HOLD_CAP_S + 0.1)
    assert why.startswith("let go of the line") and live.short_kept == 0


# ---- (12-14) the old line's tail is dropped when a hug-knees move starts (CRISSA_KNEES_DROP_TAIL; the R2 frame)
def test_drop_tail_closes_a_line_whose_sound_is_over_and_leaves_a_sounding_one(tmp_path, monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    svc = TL.FakeService(n_pictures=28)
    live = TL._live(tmp_path, svc)
    live.feed([TL._row(TL.T0, seconds=1.04)], 24000)
    live.pump()
    live._svc_line_end = TL.T0 + 1.6
    assert live.drop_tail(TL.T0 + 0.5) is False                 # still sounding: left alone
    assert live.drop_tail(TL.T0 + 1.2) is True                  # sound over, tail pictures still to come: closed
    out, why = live.paint(TL.FRAME, TL.MOUTH, TL.T0 + 1.3)
    assert out is TL.FRAME and why == "no sound for a line yet"   # no tail picture is offered on the new film
    assert live.drop_tail(TL.T0 + 1.4) is False                 # nothing in hand


def test_the_knees_seam_drops_the_tail_behind_its_switch():
    import crissa_knees_loops as K
    assert K.drop_tail_on({}) is True and K.drop_tail_on({"CRISSA_KNEES_DROP_TAIL": "0"}) is False
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    i = src.index("def _knees_seam")
    assert "drop_tail" in src[i:i + 4000] and src[i:i + 4000].index("drop_tail") < src[i:i + 4000].index("_arm_cam")
