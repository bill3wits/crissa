"""The drawn head paints through her pauses (the owner 2026-11-24: "It paints rest of course or she will disappear when she
pauses"). Every playlist-path return that keeps her filmed mouth inside a line now goes through `_film_or_head`: the drawn
head when the slot says a line is in hand for this moment, else exactly today's fade to her film. The methods are lifted from
scripts/house-conductor.py as written and run with stand-ins; where they are called is pinned on the source."""
from __future__ import annotations

import ast
import base64
import time
import types
from pathlib import Path

import numpy as np

import flashhead_live as FL

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()
FILM = np.full((4, 4, 3), 7, np.uint8)
BASE = np.zeros((4, 4, 3), np.uint8)


def _methods(mode, live):
    tree = ast.parse(SRC)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Playhead")
    fns = [n for n in cls.body if isinstance(n, ast.FunctionDef)
           and n.name in ("_flashhead_through", "_film_or_head", "_flashhead_paint")]
    ns = {"np": np, "time": time, "W2L_MODE": mode, "W2L_MS": 0.0, "W2L_MISSES": 0, "W2L_GENS": 0, "W2L_HOLDS": 0,
          "W2L_WHY": {}, "_w2l_live": lambda: live}
    exec(compile(ast.Module(body=fns, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    head = types.SimpleNamespace(key="v2-listen-screen", i=5, vel=0.0, painted=0, skip="", faded=0,
                                 mouth=types.SimpleNamespace(pcm_rows=[], sr=24000))
    head.box = (1, 1, 2, 2)
    head.lib = types.SimpleNamespace(box=lambda k, i: head.box, lips_own=lambda k, i: False)
    head.head_alpha = lambda box, dt: 1.0
    head._bow_refused = lambda: False                    # the bow guard (build 29) has its own file: test_flashhead_bow_guard_20261211
    head._film_kept = lambda: False                      # (b29 A2) the guard held nothing on this stand-in

    def fade(base):
        head.faded += 1
        return FILM
    head._fade_out = fade
    for name in ("_flashhead_through", "_film_or_head", "_flashhead_paint"):
        setattr(head, name, types.MethodType(ns[name], head))
    return head, ns


class _Slot:
    is_flashhead = True

    def __init__(self, in_line=True, why=""):
        self.line, self.why_next = in_line, why
        self.skips, self.misses, self.gens, self.holds, self.ms = [], 0, 0, 0, 1.0

    def in_line(self, now):
        return self.line

    def feed(self, rows, sr):
        pass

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


def test_off_is_todays_fade_to_her_film():
    slot = _Slot()
    head, _ = _methods("off", slot)
    assert head._film_or_head(BASE, 0.04, "filmed pause") is FILM and head.faded == 1
    assert slot.gens == 0 and slot.misses == 0


def test_inside_a_line_the_drawn_head_paints_the_pause():
    slot = _Slot()
    head, _ = _methods("flashhead", slot)
    out = head._film_or_head(BASE, 0.04, "filmed pause")
    assert int(out[0, 0, 0]) == 1 and head.faded == 0 and head.painted == 1


def test_between_lines_her_film_shows_as_today_and_nothing_is_counted():
    slot = _Slot(in_line=False)
    head, _ = _methods("flashhead", slot)
    assert head._film_or_head(BASE, 0.04, "filmed rest") is FILM and slot.misses == 0


def test_a_lost_face_or_no_box_is_a_counted_miss_and_her_film():
    slot = _Slot()
    head, _ = _methods("flashhead", slot)
    assert head._film_or_head(BASE, 0.04, "carried frame under the floor", usable=False) is FILM
    head.box = None
    assert head._film_or_head(BASE, 0.04, "head back") is FILM
    assert slot.skips == ["the face track lost her on this frame (carried frame under the floor)",
                          "no mouth box on this frame (head back)"]


def test_a_late_picture_falls_back_to_her_film():
    slot = _Slot(why="picture late (x)")
    head, ns = _methods("flashhead", slot)
    assert head._film_or_head(BASE, 0.04, "filmed pause") is FILM and ns["W2L_WHY"] == {"picture late": 1}


def test_every_filmed_return_of_the_playlist_path_goes_through_it():
    block = SRC.split("            if pl:\n", 1)[1].split("        # NEURAL MOUTH FIRST, WHEN IT IS ON.", 1)[0]
    assert "return self._fade_out(base)" not in block
    for where in ("profile take facing front", "head back", "loops_film", "station geometry", "filmed rest, bowed frame",
                  "bowed past every tile", "filmed pause", "filmed rest"):
        assert 'return self._film_or_head(base, dt, "%s")' % where in block, where
    assert 'return self._film_or_head(base, dt, "carried frame under the floor", usable=False)' in block
    assert ('                if W2L_MODE == "flashhead" and not (pair and box):\n'
            '                    _fh = self._flashhead_through(base, dt, "no tile for this frame")') in block


def _row(pts, seconds):
    return [pts, base64.b64encode(np.zeros(int(seconds * 24000), "<i2").tobytes()).decode("ascii")]


def test_the_slot_says_when_a_line_is_in_hand():
    live = FL.Live(start=False, transport=types.SimpleNamespace(get=lambda p: {}, post=lambda p, b: {}),
                   clock=lambda: 100.0)                 # (11-26) rows long past never open a line: the slot's own clock
    assert live.in_line(100.0) is False
    live.feed([_row(100.0, 1.0), _row(101.0, 1.0)], 24000)
    assert live.in_line(99.9) is False and live.in_line(100.0) is True and live.in_line(101.9) is True
    assert live.in_line(102.0) is False


def test_the_drawn_head_is_not_painted_once_her_head_leaves_the_box(tmp_path):
    (tmp_path / "flashhead.json").write_text('{"head_box": [40, 0, 100, 100], "frame_wh": [320, 180]}')
    jpg = base64.b64encode(__import__("cv2").imencode(".jpg", np.full((8, 8, 3), 90, np.uint8))[1].tobytes()).decode()
    tx = types.SimpleNamespace(get=lambda p: {"ok": True} if p == "/health" else
                               {"line": "1000.000", "fps": 25.0, "pictures": [{"k": 0, "jpg": jpg}]},
                               post=lambda p, b: {})
    live = FL.Live(library=tmp_path, transport=tx, start=False, clock=lambda: 1000.0)
    live.feed([_row(1000.0, 1.0)], 24000)
    live.pump()
    frame = np.zeros((180, 320, 3), np.uint8)
    out, why = live.paint(frame, (200, 60, 20, 10), 1000.01)      # mouth centre at x 210: outside x 40-140
    assert why.startswith("her head has left the head box") and out is frame
    out, why = live.paint(frame, (80, 60, 20, 10), 1000.01)
    assert why == ""
