"""12-15 07:17 (his: 'looks great but rest face covering speech ... Seemed like it was moving under the mask of rest too'). The player's log: piece
r31489-5-p4 (43 s of speech, ANNOUNCED, its end not yet known: end == t0) was CLOSED 2 s in, 'a knees move starts: the old line's tail is dropped', when the read
loop's seam changed to the speaking loop (read -> multitask, 'pose: speaking') - both loops of the SAME pose set. Nothing was drawn or pasted until p5 opened
41 s later. (1) drop_tail never closes an announced line whose end is not yet known (it is on the air or about to be), nor one still sounding; (2) no loop change
inside the pose set while a line is on air or announced: the loop goes round again, the change waits for a seam with no line (piece boundary). No card."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import flashhead_live as FL  # noqa: E402
import crissa_knees_loops as K  # noqa: E402
from test_flashhead_announce_20261128 import _slot  # noqa: E402


def test_drop_tail_leaves_an_announced_line_whose_end_is_unknown(monkeypatch):
    live, clock = _slot(monkeypatch)
    live.announce("r31489-5-p4", 1000.0)                     # 43 s of speech, the end not yet announced: end == t0
    clock.t = 1002.0                                         # 2 s in: the loop's seam
    assert live._line == "r31489-5-p4" and live._end <= live._t0
    assert live.drop_tail(1002.0) is False and live._line == "r31489-5-p4"


def test_drop_tail_still_closes_an_announced_line_whose_sound_is_over(monkeypatch):
    live, clock = _slot(monkeypatch)
    live.announce("p3", 1000.0, end=1003.0)
    clock.t = 1003.5
    assert live.drop_tail(1003.5) is True


def test_on_air_or_announced(monkeypatch):
    live, clock = _slot(monkeypatch)
    assert live.line_waiting(1000.0) is False
    live.announce("p4", 1000.0)
    assert live.line_waiting(1002.0) is True                 # open, end unknown
    live.announce("p4", 1000.0, end=1003.0)
    assert live.line_waiting(1002.0) is True and live.line_waiting(1004.0) is False
    live.announce("p5", 1006.0)
    assert live.line_waiting(1004.0) is True                 # a pending announced line


def test_a_loop_change_inside_the_pose_waits_while_a_line_is_on_air():
    keys = {"listen": "v2-knees-loop-listen", "read": "v2-knees-loop-read", "multitask": "v2-knees-loop-multitask"}
    cur, want = keys["read"], keys["multitask"]
    assert K.hold_loop_on_air(cur, want, keys, True, {}) is True       # on air: the loop goes round again
    assert K.hold_loop_on_air(cur, want, keys, False, {}) is False     # no line: the change at the seam, as before
    assert K.hold_loop_on_air(cur, "v2-knees-down", keys, True, {}) is False   # a move OUT of the set is never held here
    assert K.hold_loop_on_air(cur, cur, keys, True, {}) is False
    assert K.hold_loop_on_air(cur, want, keys, True, {"CRISSA_KNEES_LOOP_HOLD_ON_AIR": "0"}) is False   # switch off = today


def test_the_conductor_seam_asks_it_before_the_tail_drop():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    i = src.index("def _knees_seam")
    body = src[i:i + 6000]
    assert "hold_loop_on_air" in body and body.index("hold_loop_on_air") < body.index("drop_tail")
