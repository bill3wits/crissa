"""b29 12-14 (his words: 'we need to pause while she pulls back'): a line that BEGINS while the hug-knees way up (or way down) is on the glass holds its first
word until the film ends. Player answer (GET /v1/lift-hold), house-speak's cap, the service's way_up mapping, the switch. No card, no sound."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "scripts"), str(ROOT / "tests")]
_s = importlib.util.spec_from_file_location("lift_tests_k", ROOT / "tests" / "test_lift_smooth_hold_20261212.py")
LT = importlib.util.module_from_spec(_s)
_s.loader.exec_module(LT)
import crissa_knees_loops as K  # noqa: E402

UP, DOWN, LOOP = K.KEYS["up"], K.KEYS["down"], K.KEYS["multitask"]


class _Seq:
    def __init__(self, on=True, conv=False):
        self.on, self.conversation = on, conv

    def knees_film_hold(self, key):
        return self.on and key in (UP, DOWN)


class _KLib:
    def frames(self, key):
        return np.zeros((139, 2, 2, 3), np.uint8)

    def tilt(self, key):
        return [0.0] * 139


class _KPh:
    def __init__(self, key, i, on=True, conv=False):
        self.key, self.i, self.lib, self.seq = key, i, _KLib(), _Seq(on, conv)
        self._rise_run = None
        self.began, self.lifted = [], []

    def early(self, ph, who):
        return False


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(K.HOLD_VOICE, raising=False)


def test_the_way_up_holds_the_first_word_for_the_films_remaining_time(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    out = LT._state(_KPh(UP, 0), 1.0)
    assert out["hold"] is True and abs(out["cap_s"] - 139 / 24.0) < 0.01 and abs(out["wait_s"] - 139 / 24.0) < 0.01
    assert LT._state(_KPh(UP, 130), 1.0)["hold"] is True                      # (12-14) the lead no longer covers what is left: the hold runs to the last frame
    assert LT._state(_KPh(UP, 138), 1.0)["hold"] is True
    assert LT._state(_KPh(DOWN, 10), 0.5)["hold"] is True                      # the reversed way down too (the same three lines)


def test_the_person_speaking_ends_it_at_once(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    out = LT._state(_KPh(UP, 0, conv=True), 1.0)
    assert out["hold"] is False and "speaking" in out["why"]


def test_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    out = LT._state(_KPh(UP, 0, on=False), 1.0)
    assert out["hold"] is False and out["why"] == "not the heads-down clip"


def test_fast_lift_row_is_never_held(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "0")
    assert LT._state(_KPh(UP, 0), 1.0)["why"] == "off"


def test_the_switch_reads_and_defaults_on():
    assert K.hold_voice_on({}) is True and K.hold_voice_on({K.HOLD_VOICE: "0"}) is False and K.hold_voice_on({K.HOLD_VOICE: "on"}) is True



def test_speak_cap_and_release(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(tmp_path / "p.json"))
    for k in ("HOUSE_SPEAK_PIECE", "HOUSE_CONDUCTOR_ROLE", "HOUSE_SPEECH_HOLD_CHILD", "HOUSE_SPEAK_LIFT_HOLD", "HOUSE_SPEAK_VOICE_OVER"):
        monkeypatch.delenv(k, raising=False)
    hs = LT._speak()
    c = LT.Clock()
    hs._LIFT_HOLD["done"], hs._NOT_BEFORE = False, 0.0
    w = hs.lift_hold(get=lambda lead=None: {"hold": True, "cap_s": 5.8}, sleep=c.sleep, now=c.now)
    assert 5.7 <= w <= 5.95                                                    # the film's remaining time, not the 2.0 s cap
    c = LT.Clock()
    hs._LIFT_HOLD["done"] = False
    w = hs.lift_hold(get=lambda lead=None: {"hold": True}, sleep=c.sleep, now=c.now)
    assert 2.0 <= w < 2.1                                                      # a heads-down hold keeps its own cap
    c = LT.Clock()
    hs._LIFT_HOLD["done"] = False
    w = hs.lift_hold(get=lambda lead=None: {"hold": c.t < 101.0, "cap_s": 5.8}, sleep=c.sleep, now=c.now)
    assert 0.95 <= w < 1.1                                                     # the player says 'no hold' (his words): the voice goes at the next poll
    poll = hs.LIFT_HOLD_POLL_S
    assert poll <= 0.05


def test_the_service_reads_way_up_and_maps_it_to_the_sets_anchor(tmp_path):
    sp = importlib.util.spec_from_file_location("svc_k", ROOT / "scripts" / "flashhead-service.py")
    S = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(S)
    d = {"pose_sets": {"knees": {"films": ["clip-v2-knees-loop-read"], "no_paste": [], "head_box": [10, 0, 100, 100], "frame_wh": [200, 200],
                                 "still": "p.png", "way_up": "clip-v2-knees-way-up"}}}
    ps = S.pose_sets_of(d, tmp_path)
    assert ps["knees"]["way_up"] == "v2-knees-way-up"
    del d["pose_sets"]["knees"]["way_up"]
    assert "way_up" not in S.pose_sets_of(d, tmp_path)["knees"]                # absent = today
    src = (ROOT / "scripts" / "flashhead-service.py").read_text()
    assert 'self.pose_by_film[_r["way_up"]] = _r["anchor"]' in src


def test_tool_writes_way_up_only_when_asked():
    sp = importlib.util.spec_from_file_location("ps_tool3", ROOT / "scripts" / "flashhead-pose-set.py")
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    src = (ROOT / "scripts" / "flashhead-pose-set.py").read_text()
    assert '{"way_up": clip_key(way_up)} if way_up else {}' in src and "--way-up" in src


def test_the_clock_names_the_desk_during_a_melt_and_the_reversed_way_down(monkeypatch):
    import ast
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    node = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_knees_landing_clock")
    ns = {}
    exec(compile(ast.Module([node], []), "kl", "exec"), ns)

    class Seq:
        def __init__(self, hold=True):
            self.hold = hold

        def knees_film_hold(self, key):
            return self.hold and key in (UP, DOWN)

        def knees_desk(self):
            return "v2-listen-screen"

        def _knees(self):
            return type("K", (), {"keys": K.KEYS})()

    class Lib:
        def frames(self, key):
            return np.zeros((259 if key == "v2-listen-screen" else 139, 2, 2, 3), np.uint8)

    ph = type("Ph", (), {})()
    ph.seq, ph.lib, ph.key, ph.i, ph.i_at = Seq(), Lib(), LOOP, 5, 1000.0
    ph._cam = {"knees_exit": DOWN, "t0": 2000.0, "dur": 0.5}
    out = ns["_knees_landing_clock"](ph)
    assert out["key"] == "v2-listen-screen" and out["frame"] == 0 and abs(out["at"] - 2000.5) < 1e-6          # a melt: the desk, at its end
    ph._cam = None
    assert ns["_knees_landing_clock"](ph) is None                              # an ordinary loop: the glass's own clock
    ph.key, ph.i = DOWN, 39
    out = ns["_knees_landing_clock"](ph)
    assert abs(out["at"] - (1000.0 + 100 / 24.0)) < 1e-3                       # the reversed way down: the desk at the film's end
    ph.seq = Seq(hold=False)
    assert ns["_knees_landing_clock"](ph) is None                              # off = today


def test_nothing_is_composited_on_the_melt():
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    assert 'and not (self._cam or {}).get("knees_exit")):      # (b29, 12-14) nothing is painted on the pose\'s melt' in src


def test_during_the_short_melt_into_the_knees_film_the_first_word_waits_unless_he_speaks(monkeypatch):
    """(12-14) the melt into the film (a cam with knees_entry): the voice waits for the melt's rest + the film; his reply inside the melt ends the hold at once."""
    import time as _t
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    ph = _KPh("some-desk-loop", 12)
    ph._cam = {"kind": "fade", "to": UP, "t0": _t.time() - 0.1, "dur": 0.4, "knees_exit": UP, "knees_entry": True}
    out = LT._state(ph, None)
    assert out["hold"] is True and abs(out["cap_s"] - (0.3 + 139 / 24.0)) < 0.4 and "starting" in out["why"]
    ph.seq.conversation = True
    out = LT._state(ph, None)
    assert out["hold"] is False and "speaking" in out["why"]


def test_the_voice_waits_through_the_hand_off_gap_between_the_melt_and_the_film(monkeypatch):
    """(12-14, found on the reading proof) after the melt's end and before the film's first frame the clip key is still the old loop and no cam is up: the hold
    must not release there (it did: 0.8 s of a 6.2 s hold). The move's own end time holds it."""
    import time as _t
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1")
    ph = _KPh("some-desk-loop", 12)
    ph._cam = None
    ph._knees_film_until = _t.time() + 5.0
    out = LT._state(ph, 0.4)
    assert out["hold"] is True and 4.0 < out["cap_s"] <= 5.0 and "starting" in out["why"]
    ph._knees_film_until = _t.time() - 1.0
    assert LT._state(ph, 0.4)["hold"] is False


def test_the_move_taken_at_once_marks_the_voice_hold_before_the_slow_work():
    """(12-14, found on the reading proof) the hold must be marked the moment the seam takes the move, before the film's frames load: else the
    second lift-hold poll (0.8 s later) found no melt and no film, and released the voice 6 s early."""
    src = (ROOT / "scripts" / "house-conductor.py").read_text()
    i = src.index("def _knees_seam")
    j = src.index("_kx = getattr(self.seq, \"knees_exit\"", i)
    assert "knees_film_until" in src[i:j]
