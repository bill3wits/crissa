"""b29 (12-14, his live words 'trim the circle overlapping knees'): the pose set's PASTE WINDOW. A pose set may name, per loop film, the frame row where the
drawn paste ends; nothing below it is painted. Data absent = today's paste. Pure functions + the slot with a fake transport; no card, no sound."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
LOOP, READ, UP = "clip-v2-knees-loop-multitask", "clip-v2-knees-loop-read", "clip-v2-knees-way-up"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("CRISSA_FLASHHEAD_POSE_WINDOW", raising=False)
    monkeypatch.delenv("CRISSA_FLASHHEAD_POSE_SET", raising=False)


def _frame(h=200, w=200):
    return np.full((h, w, 3), 40, np.uint8)


def test_paste_head_without_a_window_is_unchanged():
    f, pic = _frame(), np.full((100, 100, 3), 220, np.uint8)
    a = FL.paste_head(f, pic, (50, 40, 100, 100))
    b = FL.paste_head(f, pic, (50, 40, 100, 100), window=None)
    assert np.array_equal(a, b)


def test_nothing_is_pasted_from_the_window_row_down():
    f, pic = _frame(), np.full((100, 100, 3), 220, np.uint8)
    out = FL.paste_head(f, pic, (50, 40, 100, 100), window=(110, 10))
    assert np.array_equal(out[110:], f[110:])                       # not one pixel at or under the end row
    assert (out[70:98, 80:120].astype(int) > 150).all()             # the head's inside is whole above the soft edge
    assert (out[100:110, 80:120] != f[100:110, 80:120]).any()       # and the edge is soft, not a cut at row 100


def test_the_window_edge_is_never_wider_than_the_default_edge():
    f, pic = _frame(), np.full((100, 100, 3), 220, np.uint8)
    out = FL.paste_head(f, pic, (50, 40, 100, 100), window=(130, 500))
    full = FL.paste_head(f, pic, (50, 40, 100, 100))
    # a 500 px edge is capped at the square's own feather (0.088 of 100 = 9 px): rows far above the line are as today
    assert np.array_equal(out[60:110, 80:120], full[60:110, 80:120])


def test_a_window_above_the_box_pastes_nothing():
    f, pic = _frame(), np.full((100, 100, 3), 220, np.uint8)
    assert np.array_equal(FL.paste_head(f, pic, (50, 40, 100, 100), window=(30, 6)), f)


def test_the_block_carries_the_window_and_absent_means_none():
    d = {"head_box": [10, 0, 100, 100], "frame_wh": [200, 200], "still": "a.png",
         "pose_sets": {"knees": {"films": [LOOP, READ], "no_paste": [UP], "head_box": [10, 0, 100, 100], "frame_wh": [200, 200],
                                 "still": "p.png", "paste_bottom": {READ: 422, LOOP: "407", "clip-bad": "x"}, "paste_feather": 10}}}
    st = FL._pose_sets(d)["knees"]
    assert st["window"] == {"bottom": {"v2-knees-loop-read": 422, "v2-knees-loop-multitask": 407}, "feather": 10, "top": {}, "top_feather": 20}
    d["pose_sets"]["knees"].pop("paste_bottom")
    assert FL._pose_sets(d)["knees"]["window"] == {}


def _live(tmp_path, window=True, monkeypatch=None):
    block = {"films": [LOOP, READ], "no_paste": [UP], "head_box": [10, 0, 100, 100], "frame_wh": [200, 200], "still": "p.png"}
    if window:
        block.update({"paste_bottom": {READ: 90}, "paste_feather": 6})
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [10, 0, 100, 100], "frame_wh": [200, 200], "still": "a.png", "pose_sets": {"knees": block}}))
    monkeypatch.setenv("CRISSA_FLASHHEAD_POSE_SET", "1")
    live = FL.Live.__new__(FL.Live)
    live._lib_box = FL.read_box_file(tmp_path)
    return live


def test_win_by_film_and_switch(tmp_path, monkeypatch):
    live = _live(tmp_path, True, monkeypatch)
    assert live._pose_win(READ, _frame()) == (90, 6)
    assert live._pose_win(LOOP, _frame()) is None                  # a loop of the set with no row: today's paste
    assert live._pose_win(UP, _frame()) is None                    # a slide is never pasted at all
    assert live._pose_win("v2-listen-screen", _frame()) is None    # a desk film
    assert live._pose_win(READ, _frame(400, 400)) == (180, 12)     # a frame of another size: the row scales
    monkeypatch.setenv("CRISSA_FLASHHEAD_POSE_WINDOW", "0")
    assert live._pose_win(READ, _frame()) is None                  # the kill switch: today's paste


def test_no_window_data_is_today(tmp_path, monkeypatch):
    live = _live(tmp_path, False, monkeypatch)
    assert live._pose_win(READ, _frame()) is None


def test_the_tool_computes_the_window_from_the_chins():
    s = importlib.util.spec_from_file_location("ps_tool", ROOT / "scripts" / "flashhead-pose-set.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    w = m.paste_window({"v2-knees-loop-read": [380.0, 413.8, 400.0], "v2-knees-loop-listen": [379.2, 397.3], "empty": []}, fc=179.0)
    assert w["paste_bottom"] == {"v2-knees-loop-read": 422, "v2-knees-loop-listen": 406}       # lowest chin + 0.045 x head size, rounded up
    assert w["paste_feather"] == 10


def test_a_top_row_keeps_the_film_above_it():
    f, pic = _frame(), np.full((100, 100, 3), 220, np.uint8)
    out = FL.paste_head(f, pic, (50, 0, 100, 100), window=(None, 0, 40, 10))
    assert np.array_equal(out[:40], f[:40])                          # the film above the top row, not a pixel pasted
    assert (out[55:90, 80:120].astype(int) > 150).all()              # whole below the soft edge
    assert (out[40:50, 80:120] != f[40:50, 80:120]).any()            # and the edge is soft


def test_top_data_and_the_tool():
    d = {"head_box": [10, 0, 100, 100], "frame_wh": [200, 200], "still": "a.png",
         "pose_sets": {"knees": {"films": [LOOP], "no_paste": [], "head_box": [10, 0, 100, 100], "frame_wh": [200, 200], "still": "p.png",
                                 "paste_top": {LOOP: 60}, "paste_top_feather": 12}}}
    w = FL._pose_sets(d)["knees"]["window"]
    assert w["top"] == {"v2-knees-loop-multitask": 60} and w["top_feather"] == 12 and w["bottom"] == {}
    s = importlib.util.spec_from_file_location("ps_tool2", ROOT / "scripts" / "flashhead-pose-set.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    assert m.paste_top({"a": [380.0, 400.0]}, fc=180.0) == {"paste_top": {"a": 173}, "paste_top_feather": 20}     # 380 - 180 - 27 = 173
