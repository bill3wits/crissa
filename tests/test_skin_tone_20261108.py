"""1c + the User 2026-11-08: the painted skin around a down tile's mouth sat lighter / pinker than the film's ("patched" scroll frames). HOUSE_PLAYLIST_TONE_SKIN (default OFF) matches the tile's skin L* / a* to her skin just
outside the tile (lib/pose_mouth.skin_match_outside); lips and the dark of the mouth keep their colour."""
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import pose_mouth as pm  # noqa: E402


def lab(a):
    return cv2.cvtColor(np.clip(a, 0, 255).astype(np.uint8), cv2.COLOR_BGR2LAB).astype(float)


def scene():
    H, W = 200, 260
    base = np.zeros((H, W, 3), np.uint8)
    base[:] = (125, 145, 175)                                   # her skin
    warped = np.zeros((H, W, 3), np.uint8)
    warped[:] = (138, 150, 192)                                 # the tile's skin: lighter and pinker (within the clamps)
    warped[95:112, 110:150] = (70, 70, 205)                     # a red lip
    warped[103:108, 120:140] = (20, 20, 25)                     # the dark of an open mouth
    a = np.zeros((H, W, 1), np.float32)
    a[50:150, 60:200, 0] = 1.0
    return base, warped, a


def test_off_is_the_painter_exactly_as_before():
    base, warped, a = scene()
    assert pm.skin_match_outside(warped, base, a, on=False) is warped
    assert pm.skin_match_outside(warped, base, None, on=True) is warped


def test_on_pulls_the_tile_skin_to_her_skin_and_keeps_the_lips():
    base, warped, a = scene()
    out = pm.skin_match_outside(warped, base, a, on=True)
    sk0, sk1, tgt = lab(warped)[70, 80], lab(out)[70, 80], lab(base)[10, 10]
    assert abs(sk1[0] - tgt[0]) < abs(sk0[0] - tgt[0]) * 0.35 and abs(sk1[1] - tgt[1]) < abs(sk0[1] - tgt[1]) * 0.35, (sk0, sk1, tgt)
    assert np.array_equal(out[95:112, 110:150][2:5, 2:5], warped[95:112, 110:150][2:5, 2:5]) or abs(lab(out)[100, 112, 1] - lab(warped)[100, 112, 1]) < 3.0, "a lip keeps its red"
    assert abs(lab(out)[105, 130, 0] - lab(warped)[105, 130, 0]) < 3.0, "the dark of the mouth stays dark"


def test_a_tile_with_no_footprint_or_band_is_left_alone():
    base, warped, a = scene()
    assert pm.skin_match_outside(warped, base, np.zeros_like(a), on=True) is warped


def test_the_switch_is_default_off_and_named_the_same_in_the_conductor_and_the_painter():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'HOUSE_PLAYLIST_TONE_SKIN", "0"' in src and "PLAYLIST_TONE_SKIN" in src
    assert 'HOUSE_PLAYLIST_TONE_SKIN", "0"' in (ROOT / "lib" / "pose_mouth.py").read_text()
    assert src.count("skin_tone(warped, base, a_cut, rel)") == 2       # the two head-paste sites (the turn landing, where an olive patch showed on a profile cheek, is left out)
    assert "HOUSE_PLAYLIST_TONE_SKIN_DOWN\", \"0\"" in src
