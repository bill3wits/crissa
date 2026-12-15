"""12-14 15:28, his live run ('missing mouth during speech'): a tool call turned her to the way down; the NEXT piece of the lead-in was spoken over the film with
no mouth (painted 0 of 195). Cause: the film's voice hold ended 'at once' whenever `conversation` was true, and `conversation` is the OPEN SESSION (true for the
whole talk on his Wall). The hold now ends only when the person is really being HEARD (the player's last-heard stamp within 2 s). Session open (conversation
TRUE) in every test here."""
import importlib.util
import os
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "scripts"), str(ROOT / "tests")]
_s = importlib.util.spec_from_file_location("lift_tests_k2", ROOT / "tests" / "test_lift_smooth_hold_20261212.py")
LT = importlib.util.module_from_spec(_s)
_s.loader.exec_module(LT)
import conductor as C  # noqa: E402
import crissa_knees_loops as K  # noqa: E402

UP, DOWN = K.KEYS["up"], K.KEYS["down"]


class _Lib:
    def frames(self, key):
        return np.zeros((139, 2, 2, 3), np.uint8)

    def tilt(self, key):
        return [0.0] * 139


class _Seq:
    """A Sequencer on his Wall: the session is open (conversation True); `heard_ago` = seconds since he was last heard."""
    def __init__(self, heard_ago):
        self.conversation = True
        self.k = K.KneesPose(rng=random.Random(1))
        import time
        self.k.voice_at = None if heard_ago is None else time.time() - heard_ago

    def _knees(self):
        return self.k

    def knees_film_hold(self, key):
        return key in (UP, DOWN)

    def knees_he_speaking(self, now=None):
        return C.Sequencer.knees_he_speaking(self, now)


class _Ph:
    def __init__(self, key, i, heard_ago):
        self.key, self.i, self.lib, self.seq = key, i, _Lib(), _Seq(heard_ago)
        self._rise_run = None
        self.began, self.lifted = [], []

    def early(self, ph, who):
        return False


def test_the_way_down_film_holds_the_next_piece_in_an_open_session_when_he_is_quiet(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    out = LT._state(_Ph(DOWN, 25, heard_ago=12.0), 1.3)                 # piece 2 arrives 2 s into the way down; he was last heard 12 s ago
    assert out["hold"] is True and out["cap_s"] > 4.0 and "film" in out["why"]


def test_the_way_up_too(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    assert LT._state(_Ph(UP, 5, heard_ago=30.0), 1.0)["hold"] is True


def test_he_really_speaking_ends_the_hold_at_once(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    out = LT._state(_Ph(DOWN, 25, heard_ago=0.5), 1.3)
    assert out["hold"] is False and "speaking" in out["why"]
    assert LT._state(_Ph(DOWN, 25, heard_ago=None), 1.3)["hold"] is False       # an unknown stamp counts as heard (fail safe, as before)


def test_the_melt_into_the_film_holds_too(monkeypatch):
    import time
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    ph = _Ph("v2-knees-loop-multitask", 30, heard_ago=12.0)
    ph._knees_film_until = time.time() + 6.0                                   # the move taken 'at once': melt + film
    out = LT._state(ph, 1.3)
    assert out["hold"] is True and 5.0 < out["wait_s"] <= 6.0
    ph2 = _Ph("v2-knees-loop-multitask", 30, heard_ago=0.5)
    ph2._knees_film_until = time.time() + 6.0
    assert LT._state(ph2, 1.3)["hold"] is False


def test_a_stuck_voice_is_released_by_the_ceiling(monkeypatch):
    import time
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    ph = _Ph("v2-knees-loop-multitask", 30, heard_ago=12.0)
    ph._knees_film_until = time.time() - 0.1                                   # the film's end has passed: no hold left
    assert LT._state(ph, 1.3)["hold"] is False
    out = LT._state(_Ph(DOWN, 25, heard_ago=12.0), 1.3)
    assert out["cap_s"] <= 139 / 24.0 + 0.01                                    # house-speak waits at most the film's remaining time


def test_the_switch_off_is_the_old_rule(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    monkeypatch.setenv("CRISSA_KNEES_HOLD_THROUGH_SESSION", "0")
    assert LT._state(_Ph(DOWN, 25, heard_ago=12.0), 1.3)["hold"] is False       # session open = 'the person is speaking', as before


def test_a_tool_call_under_a_line_in_the_pose_waits_for_the_line_then_moves_silently():
    """This run's order: piece 1 on air in the pose at the tool call -> no way down under it (decided, waits for a piece start); never a film under a voice."""
    import test_knees_in_session_20261214 as S
    g = S._room()
    p = K.KneesPose(rng=random.Random(1))
    p.entered_at, p.voice_at = 1000.0, 0.0
    loop = K.KEYS["multitask"]
    p.note_tool(1010.0)
    got = p.next(1011.0, loop, g, secure=True, casual_on=True, speaking=True, conversation=True, env={k: v for k, v in S.ENV.items() if k != "CRISSA_KNEES_MOVE_AT_PIECE"}) 
    assert got[0] != K.KEYS["down"] and p.move == "down" and not p.armed
