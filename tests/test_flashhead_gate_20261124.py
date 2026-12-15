"""The drawn head is eligible exactly where his tiles paint today (2026-11-24, after the first painter-pair proof: the
desk library paints by playlists and has no strip bank, so the Wav2Lip-era gate never called the slot).

The hook (`Playhead._flashhead_paint`) is lifted out of scripts/house-conductor.py as written and run with a stand-in
playhead; where it sits in `_composite` is pinned on the source: inside the playlist path's own paint decision
(`if pair and box:`), before the head-motion guard and both pastes, so a drawn frame returns before any tile paints and
a miss falls through to the tiles unchanged. Wav2Lip's gate is pinned unchanged."""
from __future__ import annotations

import ast
import time
import types
import urllib.error
from pathlib import Path

import numpy as np

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()


def _method(name: str):
    tree = ast.parse(SRC)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Playhead")
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    return fn


def _hook(live):
    ns = {"np": np, "time": time, "W2L_MS": 0.0, "W2L_MISSES": 0, "W2L_GENS": 0, "W2L_HOLDS": 0, "W2L_WHY": {},
          "_w2l_live": lambda: live}
    exec(compile(ast.Module(body=[_method("_flashhead_paint")], type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


class _Lib:
    def __init__(self, lips_own=False):
        self.own = lips_own

    def lips_own(self, key, i):
        return self.own


class _Head:
    """The bits of a Playhead the hook reads."""

    def __init__(self, alpha=1.0, lips_own=False):
        self.lib = _Lib(lips_own)
        self.key, self.i, self.vel, self.painted, self.skip = "v2-listen-screen", 10, 3.0, 0, "before"
        self._alpha = alpha
        self.mouth = types.SimpleNamespace(pcm_rows=[], sr=24000)

    def head_alpha(self, box, dt):
        return self._alpha

    def _bow_refused(self):                      # the bow guard (build 29) has its own file: test_flashhead_bow_guard_20261211
        return False


class _Slot:
    is_flashhead = True

    def __init__(self, why=""):
        self.why_next, self.misses, self.gens, self.holds, self.ms = why, 0, 0, 0, 1.5
        self.fed, self.skips = 0, []

    def feed(self, rows, sr):
        self.fed += 1

    def paint(self, frame, box, now, fail=None):
        if fail:
            self.misses += 1
            self.skips.append(fail)
            return frame, fail
        if self.why_next:
            self.misses += 1
            return frame, self.why_next
        self.gens += 1
        return frame + 1, ""

    def note_skip(self, reason):
        self.misses += 1
        self.skips.append(reason)


BASE = np.zeros((4, 4, 3), np.uint8)
BOX = (0, 0, 2, 2)


def test_a_drawn_frame_is_returned_and_counted_as_painted():
    slot = _Slot()
    ns, head = _hook(slot), _Head()
    out = ns["_flashhead_paint"](head, BASE, BOX, 0.04)
    assert out is not None and int(out[0, 0, 0]) == 1
    assert head.painted == 1 and head.skip == "" and slot.fed == 1 and ns["W2L_GENS"] == 1


def test_a_miss_falls_through_to_the_tiles_with_its_reason():
    slot = _Slot(why="picture late (pictures reach 1.00 s of the line, this frame is at 2.00 s)")
    ns, head = _hook(slot), _Head()
    assert ns["_flashhead_paint"](head, BASE, BOX, 0.04) is None
    assert head.painted == 0 and head.skip.startswith("flashhead: picture late")
    assert ns["W2L_WHY"] == {"picture late": 1} and ns["W2L_MISSES"] == 1


def test_head_motion_keeps_her_film_and_is_counted_on_the_slot():
    slot = _Slot()
    ns, head = _hook(slot), _Head(alpha=0.0)
    assert ns["_flashhead_paint"](head, BASE, BOX, 0.04) is None
    # handed to the slot as `fail` (it holds or lets go: NEVER A FLASH); this stand-in answers a miss
    assert slot.skips == ["head moving (3.0 w/s)"] and ns["W2L_MISSES"] == 1
    # a frame whose lips are her own is not held back by the guard, as on the playlist path
    ns2, head2 = _hook(_Slot()), _Head(alpha=0.0, lips_own=True)
    assert ns2["_flashhead_paint"](head2, BASE, BOX, 0.04) is not None


def test_no_flashhead_slot_means_the_tiles_as_today():
    for live in (None, types.SimpleNamespace(is_flashhead=False)):
        ns, head = _hook(live), _Head()
        assert ns["_flashhead_paint"](head, BASE, BOX, 0.04) is None and head.skip == "before"


def test_the_hook_sits_on_the_playlist_paths_own_paint_decision():
    comp = SRC.split("    def _composite(self, base: np.ndarray, dt: float) -> np.ndarray:", 1)[1].split("\n    def ", 1)[0]
    at = comp.index("                if pair and box:\n                    if W2L_MODE == \"flashhead\":\n"
                    "                        _fh = self._flashhead_paint(base, box, dt)")
    after = comp[at:]
    # before the head-motion guard and both pastes, and a drawn frame returns at once
    assert after.index("return _fh") < after.index("self.head_alpha(box, dt) <= 0.02") \
        < after.index("self._paste_head_kept(") < after.index("self._paste_playlist(")
    # two calls in the whole painter: here, and the pause path (_flashhead_through, inside a line only; 2026-11-24)
    assert SRC.count("self._flashhead_paint(") == 5      # here + three in _flashhead_through (fresh, lost face, no box)
    #                                                      + one in _flashhead_ghost (HOUSE_FLASHHEAD_TILES_GHOST, b26, dark)
    assert "        return self._flashhead_paint(base, box, dt)" in SRC.split("    def _flashhead_through(", 1)[1].split("\n    def ", 1)[0]


def test_wav2lips_gate_is_unchanged():
    comp = SRC.split("    def _composite(self, base: np.ndarray, dt: float) -> np.ndarray:", 1)[1]
    assert "_hub_paints = bool(self.strip.bank(_pose_now)) if _pose_now else True" in comp
    assert ('if (W2L_MODE != "off" and self.mouth.painting()\n                and mouth_paints_on(role)\n'
            '                and _hub_paints):') in comp
    # its head guard now also counts on a slot that can count (Wav2Lip's has no note_skip: no change there)
    assert 'getattr(live, "note_skip", lambda _r: None)(self.skip)' in comp


def test_the_slot_counts_a_noted_skip():
    class _Down:
        def get(self, path):
            raise urllib.error.URLError("x")

        def post(self, path, body):
            raise urllib.error.URLError("x")

    live = FL.Live(transport=_Down(), start=False, clock=lambda: 0.0)
    live.note_skip("head moving (4.2 w/s)")
    live.note_skip(None)
    assert live.misses == 2 and live.why == {"head moving": 1, "skipped by the painter": 1}
    assert live.state()["miss_reasons"] == {"head moving": 1, "skipped by the painter": 1}
