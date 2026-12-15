"""b29 (12-15, his words: 'the shape too wide around her crown ... the macrame'): the pose set's PASTE OUTLINE. Data absent = today's paste byte for byte; with it,
the crown rows and the sides beside the hair are outside the paste, the face rows are inside, the bun stays whole. Pure functions + the slot's record reader."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

import flashhead_live as FL
import pose_outline as PO

READ = "clip-v2-knees-loop-read"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("CRISSA_FLASHHEAD_POSE_OUTLINE", "CRISSA_FLASHHEAD_POSE_WINDOW", "CRISSA_FLASHHEAD_POSE_SET"):
        monkeypatch.delenv(k, raising=False)


def _head_masks():
    """a 'head' on a 300 x 400 frame: a bun (rows 60-90, cols 180-220), a head (rows 90-200, cols 160-240), shoulders (rows 200-260, cols 100-300)"""
    m = np.zeros((300, 400), bool)
    m[60:90, 180:220] = True
    m[90:200, 160:240] = True
    m[200:260, 100:300] = True
    return [m]


def test_the_outline_is_the_silhouette_plus_a_margin():
    rows = PO.outline_from_masks(_head_masks(), 250, margin=5)
    assert rows[0][0] <= 60 and rows[0][0] >= 56                      # starts at the bun's top
    at = {r[0]: (r[1], r[2]) for r in rows}
    y = min(at, key=lambda k: abs(k - 150))
    assert abs(at[y][0] - 155) <= 1 and abs(at[y][1] - 245) <= 1      # the head's sides + the margin
    assert rows[-1][0] == 250


def test_crown_rows_outside_face_rows_inside_the_bun_whole():
    rows = PO.clean_outline(PO.outline_from_masks(_head_masks(), 250, margin=5))
    m = PO.outline_mask(rows, (50, 20, 300, 260), 12)
    px = lambda yy, xx: float(m[yy - 20, xx - 50])             # noqa: E731
    assert px(30, 200) == 0.0 and px(40, 120) == 0.0               # above the bun, and the wall beside the crown
    assert px(150, 100) == 0.0 and px(150, 300) == 0.0             # beside the hair, outside
    assert px(150, 200) == pytest.approx(1.0, abs=0.01)            # the face
    assert px(75, 200) == pytest.approx(1.0, abs=0.01)             # the bun is inside and unfaded


def test_paste_head_with_an_outline_leaves_the_wall_and_keeps_the_face():
    f = np.full((300, 400, 3), 40, np.uint8)
    pic = np.full((260, 300, 3), 220, np.uint8)
    rows = PO.clean_outline(PO.outline_from_masks(_head_masks(), 250, margin=5))
    out = FL.paste_head(f, pic, (50, 20, 300, 260), window=(250, 10, None, 20, (rows, 12, 1.0)))
    assert np.array_equal(out[20:36, 50:350], f[20:36, 50:350])          # the crown's wall: her film
    assert (out[150, 180:220].astype(int) > 200).all()                   # the face: the drawn head
    assert np.array_equal(out[250:], f[250:])                            # the bottom line still holds


def test_a_block_without_the_data_is_today_byte_for_byte():
    f = np.full((300, 400, 3), 40, np.uint8)
    pic = np.full((260, 300, 3), 220, np.uint8)
    a = FL.paste_head(f, pic, (50, 20, 300, 260), window=(250, 10))
    b = FL.paste_head(f, pic, (50, 20, 300, 260), window=(250, 10, None, 20))
    assert np.array_equal(a, b)
    r = {"films": [READ], "no_paste": [], "head_box": [50, 20, 300, 260], "paste_bottom": {READ: 250}, "paste_feather": 10}
    w = FL._pose_window_of(r)
    assert "outline" not in w and w == {"bottom": {FL._fkey(READ): 250}, "feather": 10, "top": {}, "top_feather": 20}


def test_the_reader_takes_the_rows_and_ignores_rubbish():
    r = {"paste_bottom": {READ: 250}, "paste_feather": 10,
         "paste_outline": {READ: [[60, 150, 250], [120, 140, 260], ["x"], [130, 9, 3]], "bad": "no"}, "paste_outline_feather": 14}
    w = FL._pose_window_of(r)
    assert w["outline"][FL._fkey(READ)] == [(60.0, 150.0, 250.0), (120.0, 140.0, 260.0)] and w["outline_feather"] == 14 and "bad" not in w["outline"]
    assert FL._pose_window_of({"paste_outline": {READ: [[1, 2, 1]]}}) == {}        # one unusable row = no data = no window


def test_the_switch_turns_it_off(monkeypatch):
    monkeypatch.setenv("CRISSA_FLASHHEAD_POSE_OUTLINE", "0")
    assert FL.pose_outline_on() is False
    monkeypatch.delenv("CRISSA_FLASHHEAD_POSE_OUTLINE")
    assert FL.pose_outline_on() is True


def test_his_library_rows_keep_the_macrame_out():
    """the real outline made from his knees loops (the proof of 12-15): the pasted region at the macrame's column (frame x 760-860, rows 40-300) is 0"""
    p = Path(__file__).with_name("data-pose-outline-20261215.json")
    if not p.exists():
        pytest.skip("no recorded outline")
    d = json.loads(p.read_text())
    for film, rows in d["paste_outline"].items():
        m = PO.outline_mask(PO.clean_outline(rows), (428, 28, 457, 457), d["paste_outline_feather"])
        assert m[100:270, 340:430].max() < 0.5, film            # frame x 768-858
        assert m[190:380, 90:300].mean() > 0.7, film            # her face and neck


def test_replace_keeps_the_old_outline_for_films_still_named():
    import importlib.util
    sp = importlib.util.spec_from_file_location("pose_set_t", Path(__file__).resolve().parents[1] / "scripts" / "flashhead-pose-set.py")
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    old = {"paste_outline": {READ: [[1, 2, 3]], "gone": [[1, 2, 3]]}, "paste_outline_feather": 9}
    blk = {"films": [READ]}
    m.keep_outline(old, blk)
    assert blk["paste_outline"] == {READ: [[1, 2, 3]]} and blk["paste_outline_feather"] == 9
    blk2 = {"films": [READ]}
    m.keep_outline(None, blk2)
    assert "paste_outline" not in blk2


def test_the_slot_hands_the_outline_to_the_paste_for_a_pose_loop_only(tmp_path, monkeypatch):
    d = json.loads(Path(__file__).with_name("data-pose-outline-20261215.json").read_text())
    block = {"films": [READ, "clip-v2-knees-loop-multitask"], "no_paste": ["clip-v2-knees-way-up"], "head_box": [428, 28, 457, 457], "frame_wh": [1280, 720],
             "still": "p.png", "paste_bottom": {READ: 422, "clip-v2-knees-loop-multitask": 408}, "paste_feather": 10, **d}
    (tmp_path / "flashhead.json").write_text(json.dumps({"head_box": [428, 28, 457, 457], "frame_wh": [1280, 720], "still": "a.png", "pose_sets": {"knees": block}}))
    monkeypatch.setenv("CRISSA_FLASHHEAD_POSE_SET", "1")
    live = FL.Live.__new__(FL.Live)
    live._lib_box = FL.read_box_file(tmp_path)
    fr = np.zeros((720, 1280, 3), np.uint8)
    w = live._pose_win(READ, fr)
    assert w[:2] == (422, 10) and len(w) == 5 and w[4][1] == d["paste_outline_feather"]
    assert live._pose_win("clip-v2-knees-way-up", fr) is None and live._pose_win("v2-listen-screen", fr) is None
    monkeypatch.setenv("CRISSA_FLASHHEAD_POSE_OUTLINE", "0")
    assert live._pose_win(READ, fr) == (422, 10)                 # the switch: the bottom line alone, as before
