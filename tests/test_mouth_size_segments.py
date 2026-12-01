"""`size: segments` (the User 2026-11-01): the tile sized to her nose-chin segment and her face's width, one anisotropic
scale about her lip line after whichever landing drew it. The geometry in lib/mouth_pins, the dial in the conductor."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

import lib.mouth_pins as MP

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()

# corners, lip centre, nose, chin
HER = np.array([[80.0, 200.0], [120.0, 200.0], [100.0, 200.0], [100.0, 150.0], [100.0, 260.0]])
SQUARE = np.array([[40.0, 100.0], [160.0, 100.0], [160.0, 300.0], [40.0, 300.0]])


def test_chord_is_the_faces_width_square_to_the_axis():
    l, r = MP.chord(SQUARE, [100.0, 200.0], [0.0, 1.0])
    assert abs(float(r[0] - l[0])) == 120.0 and l[1] == r[1] == 200.0
    # a tilted axis cuts a longer chord across the same square
    l2, r2 = MP.chord(SQUARE, [100.0, 200.0], [0.2, 1.0])
    assert np.linalg.norm(r2 - l2) > 120.0
    assert MP.chord(SQUARE, [100.0, 500.0], [0.0, 1.0]) is None       # the line misses the face
    assert MP.chord([[0, 0], [1, 1]], [0, 0], [0, 1]) is None


def test_segments_makes_the_landed_tiles_nose_chin_and_width_hers():
    tile = HER.copy()
    tile[3] = [100.0, 170.0]          # the landed tile's nose-chin is 90 where hers is 110
    tile[4] = [100.0, 260.0]
    C, kv, kh = MP.segments_2x3(HER, tile, ((40.0, 200.0), (160.0, 200.0)), ((55.0, 200.0), (145.0, 200.0)))
    assert abs(kv - 110.0 / 90.0) < 1e-9 and abs(kh - 120.0 / 90.0) < 1e-9
    got = MP.apply(C, tile)
    assert np.allclose(got[2], HER[2])                                # her lip line stays put
    assert abs(float(got[4][1] - got[3][1]) - 110.0) < 1e-6           # the segment is hers
    w = MP.apply(C, np.array([[55.0, 200.0], [145.0, 200.0]]))
    assert abs(float(w[1][0] - w[0][0]) - 120.0) < 1e-6              # so is the width


def test_a_bad_mark_leaves_its_axis_alone():
    tile = HER.copy()
    tile[3] = [100.0, 250.0]          # a nose 10 px above the chin: k_v would be 11
    C, kv, kh = MP.segments_2x3(HER, tile, None, None)
    assert kv == 1.0 and kh == 1.0 and np.allclose(C, [[1, 0, 0], [0, 1, 0]])
    assert MP.segments_2x3(HER[:3], HER, None, None) is None


def test_the_dial_is_a_lock_key_and_head_is_today():
    assert re.search(r'^MOUTH_SIZE = os\.environ\.get\("HOUSE_MOUTH_SIZE", "head"\)', SRC, re.M)
    assert '"size": ("head", "segments")' in SRC and '"size": "HOUSE_MOUTH_SIZE"' in SRC
    assert '"size": MOUTH_SIZE, "size_level": MOUTH_SIZE_LEVEL' in SRC          # live_dials: a lock saves it
    # every chin pin and jaw stretch site gives way to segments, so nothing is stretched twice
    assert SRC.count('MOUTH_SIZE == "segments"') >= 5
    assert 'elif MOUTH_CHIN_PIN and tile is not None and base is not None:' in SRC
    assert 'elif MOUTH_CHIN_PIN and MOUTH_PIN == "nose-pixel" and MOUTH_CHEEKS_PIN and maps is not None:' in SRC
    assert 'elif S is not None and MOUTH_LIPS_JAW:' in SRC
    assert 'elif self._turn_cfg().get("jaw") is True:' in SRC
