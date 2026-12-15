"""THE BOW GUARD ON THE DRAWN SQUARE (build 29, job 1; share RESULT-20261211-b28-row26-bowed-square-read.md).

The drawn head's square is a forward-facing mouth. In 1.0.26 to 1.0.28 nothing in its paint path looked at how far her head is
bowed, so on a quick wake out of the heads-down loop (v2-work-down, frame 117 = -16.1 in the clip's tilt.json) it was pasted on a
bowed head for about 4 passes. HOUSE_FLASHHEAD_BOW_GUARD (default ON) makes Playhead._flashhead_paint refuse a frame whose own pitch
(tilt.json scale, limit HOUSE_FLASHHEAD_BOW_LIMIT_DEG = -15) is at or below the limit: None, her film shows, the slot is not asked.
0 = the old behaviour. A frame with no pitch on record is not refused. Method lifted from scripts/house-conductor.py as written."""
from __future__ import annotations

import ast
import time
import types
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()
BASE = np.zeros((4, 4, 3), np.uint8)
BOX = (0, 0, 2, 2)
PITCH = [-4.0] * 259
PITCH[117], PITCH[148] = -16.12, -18.3          # v2-work-down as the kit's library has it


def _paint(live, head, guard=True, limit=-15.0):
    """Run the lifted _flashhead_paint on a stand-in head that carries the lifted _bow_refused too."""
    ns = _ns(live, guard, limit)
    if "_bow_refused" in ns:
        head._bow_refused = types.MethodType(ns["_bow_refused"], head)
    return ns["_flashhead_paint"](head, BASE, BOX, 0.04)


def _ns(live, guard=True, limit=-15.0):
    tree = ast.parse(SRC)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Playhead")
    fns = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("_flashhead_paint", "_bow_refused")]
    ns = {"np": np, "time": time, "W2L_MS": 0.0, "W2L_MISSES": 0, "W2L_GENS": 0, "W2L_HOLDS": 0, "W2L_WHY": {},
          "TILES_GHOST": False, "BOW_GUARD": guard, "BOW_LIMIT_DEG": limit, "_w2l_live": lambda: live}
    exec(compile(ast.Module(body=fns, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


class _Lib:
    def __init__(self, pitch):
        self.p = pitch

    def lips_own(self, key, i):
        return False

    def tilt(self, key):
        return self.p


class _Head:
    def __init__(self, i, pitch=PITCH):
        self.lib, self.key, self.i, self.vel, self.painted, self.skip = _Lib(pitch), "v2-work-down", i, 0.0, 0, "before"
        self.mouth = types.SimpleNamespace(pcm_rows=[], sr=24000)

    def head_alpha(self, box, dt):
        return 1.0


class _Slot:
    is_flashhead = True

    def __init__(self):
        self.asked = 0
        self.ms, self.misses, self.gens, self.holds = 1.5, 0, 0, 0

    def feed(self, rows, sr):
        pass

    def paint(self, frame, box, now, fail=None):
        self.asked += 1
        return frame + 1, ""


def test_a_bowed_frame_inside_a_line_keeps_her_film():
    for i in (117, 148):
        slot, head = _Slot(), _Head(i)
        assert _paint(slot, head) is None
        assert head.painted == 0 and "bow guard" in head.skip and slot.asked == 0


def test_a_forward_frame_still_paints():
    slot, head = _Slot(), _Head(10)
    out = _paint(slot, head)
    assert out is not None and head.painted == 1 and slot.asked == 1


def test_the_limit_is_at_or_below_and_is_a_dial():
    p = [-4.0] * 5 + [-15.0, -14.9]
    assert _paint(_Slot(), _Head(5, p)) is None       # at the limit: refused
    assert _paint(_Slot(), _Head(6, p)) is not None   # just above: paints
    assert _paint(_Slot(), _Head(117), limit=-20.0) is not None


def test_no_pitch_on_record_is_not_a_bow():
    for pitch, i in (([], 117), ([None] * 200, 117), (PITCH, 900)):
        assert _paint(_Slot(), _Head(i, pitch)) is not None


def test_the_kill_switch_restores_the_old_behaviour():
    slot, head = _Slot(), _Head(117)
    out = _paint(slot, head, guard=False)
    assert out is not None and head.painted == 1 and slot.asked == 1


def test_every_road_to_the_square_goes_through_the_one_guarded_method():
    # all five callers (through her pauses x3, the tile pair, the tiles ghost) call _flashhead_paint; none paints the slot itself
    assert SRC.count("self._flashhead_paint(") == 5
    # the strip-bank road (W2L_MODE != off) also asks the slot: it takes the same guard before its own paint
    assert SRC.count("live.paint(") == 2 and SRC.count("self._bow_refused()") == 2
    assert 'BOW_GUARD = os.environ.get("HOUSE_FLASHHEAD_BOW_GUARD", "1")' in SRC


def test_the_tally_line_names_the_painted_frames():
    t = SRC.split("    def _tally(self, p0: int) -> None:", 1)[1].split("\n    def ", 1)[0]
    assert "[painted frames %d-%d]" in t
