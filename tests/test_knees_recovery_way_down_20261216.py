"""12-16, his ruling on the leaned-back casual loop ('That delay clip must be return to forward transition ... A compute recover must not be sip water until a
return to forward transition plays. That is only special case'): in the hug-knees pose a compute-recovery pause that her loop cannot cover is the WAY DOWN film
(voice held for it, its length counted toward the need), and a desk pause clip may follow only from the forward desk. CRISSA_KNEES_RECOVERY_WAY_DOWN (default on).
Part 1 = the audit: every route that could put a desk pause clip on air while the glass is in the pose, on a real Sequencer. No card, no sound."""
from __future__ import annotations

import importlib.util
import os
import random
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "scripts"), str(ROOT / "tests")]
import conductor as C  # noqa: E402
import tool_work_down as TW  # noqa: E402
import crissa_knees_loops as K  # noqa: E402

UP, LA, LB, LC, DOWN = (K.KEYS[n] for n in ("up", "listen", "read", "multitask", "down"))
PAUSES = ["v2-pause-fist", "v2-pause-hold", "v2-pause-sip-quick"]
DESK = "desk"


def _row(role, start="down", end="down", **kw):
    r = {"role": role, "start": start, "end": end, "element": True}
    r.update(kw)
    return r


def _graph(same_hub=False):
    """same_hub=False = the library as built (the pose is its own hub 'knees'); True = the worst case, the pose loops on the desk's hub (a desk clip is placeable)."""
    ph_ = "down" if same_hub else "knees"
    clips = {DESK: _row("loop")}
    for k in PAUSES:
        clips[k] = _row("flourish", scheduled=True)
    clips[UP] = _row("slide", "down", ph_, category="casual")
    clips[DOWN] = _row("slide", ph_, "down", category="casual")
    for k in (LA, LB, LC):
        clips[k] = _row("loop", ph_, ph_, category="casual")
    g = C.Graph(clips, {"stall": list(PAUSES)})
    g.roles = {"stall": list(PAUSES)}
    g.listen_loop = g.rest_loop = LA if same_hub else DESK
    return g


class _Lib:
    def frames(self, k):
        return np.zeros((96 if k == DOWN else 100, 2, 2, 3), np.uint8)       # the way down = 4.0 s


class _Mouth:
    def painting(self):
        return False


def _ph(key=LC, same_hub=False, i=10):
    s = C.Sequencer(_graph(same_hub), rng=random.Random(1))
    s.private = True
    s.now = s._knees_cur = key
    ph = type("Ph", (), {})()
    ph.key, ph.seq, ph.mouth, ph._cam, ph.i, ph.i_at, ph.lib = key, s, _Mouth(), None, i, 1000.0, _Lib()
    return ph


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("CRISSA_CASUAL_KNEES_LOOPS", "1")
    for n in ("CRISSA_KNEES_RECOVERY_WAY_DOWN", "CRISSA_KNEES_RECOVERY_LOOP_MAX_S", "CRISSA_KNEES_POSE_STALL", "CRISSA_KNEES_WAY_DOWN"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("HOUSE_STALL_MIN_S", "1.2")


def _stall():
    t = {"n": 1000.0}
    st = TW.Stall(clock=lambda: t["n"])
    sp = TW.Spoken(clock=lambda: t["n"], stall=st)
    st.other = sp
    return st, sp, t


READY = lambda k: True  # noqa: E731


# ---- 1. THE AUDIT: no route plays a desk pause clip from the pose -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("key", [LA, LB, LC])
@pytest.mark.parametrize("route", ["plan", "play_pick", "plate_now", "spoken_plan", "spoken_play", "ask_valve"])
def test_audit_no_route_plays_a_desk_pause_clip_in_the_pose(key, route):
    ph = _ph(key, same_hub=True)                     # the worst case: a desk clip is placeable from the pose
    st, sp, t = _stall()
    if route == "plan":
        out = st.plan(ph, 6.0, (), busy=False, tool=None, ready=READY)
        assert not out.get("pick"), out
    elif route == "play_pick":
        st.reserved = {"pick": PAUSES[0], "until": 2000.0, "need": 6.0}
        out = st.play_pick(ph, PAUSES[0], "x", (), busy=False, tool=None)
        assert not out.get("played") and st.key is None, out
    elif route == "plate_now":
        out = st.plate_now(ph, (), None)
        assert out.get("lands_at") is None and ph._cam is None, out
    elif route == "spoken_plan":
        out = sp.plan(ph, ["stall"], (), tool=None, lib_dir="/nonexistent", ready=READY)
        assert not out.get("picks"), out
    elif route == "spoken_play":
        out = sp.play(ph, ["stall"], "x", (), busy=False, tool=None, lib_dir="/nonexistent", ready=READY)
        assert not out.get("played") and not sp.items, out
    else:
        out = st.ask(ph, 5.0, "x", (), busy=False, tool=None, ready=READY, chain={"hold": "x", "avoid": [], "n": 1, "valve": {"key": PAUSES[1], "hold_s": 5.0, "long": "repeat"}})
        assert out.get("played") != PAUSES[1] and out.get("played") not in PAUSES, out


def test_audit_reproduces_the_hole_when_the_switch_is_off(monkeypatch):
    """With the switch off the plan road in a pose that shares the desk's hub reserves a desk pause clip (the fault the guard closes)."""
    monkeypatch.setenv("CRISSA_KNEES_RECOVERY_WAY_DOWN", "0")
    st, sp, t = _stall()
    out = st.plan(_ph(LA, same_hub=True), 6.0, (), busy=False, tool=None, ready=READY)
    assert out.get("pick") in PAUSES, out


def test_audit_the_idle_bag_deals_no_pause_clip_in_the_pose():
    got = set()
    for seed in range(200):
        ph = _ph(LC, same_hub=True)
        ph.seq.rng = random.Random(seed)
        ph.seq.wraps = 10
        got.add(ph.seq.next_key())
    assert not (got & set(PAUSES)), got


def test_audit_the_land_op_in_the_pose_moves_nothing():
    st, sp, t = _stall()
    out = st.land(_ph(LC), 0, 1002.0, "x", ())
    assert out["ok"] is False and "pose" in out["why"]


def test_audit_the_stored_notice_never_runs_in_the_pose():
    s = importlib.util.spec_from_file_location("hs_audit", ROOT / "scripts" / "house-speak.py")
    hs = importlib.util.module_from_spec(s)
    s.loader.exec_module(hs)
    assert hs._in_knees_pose({"key": LA}) and not hs._in_knees_pose({"key": DESK})


# ---- 2. THE BUILD -------------------------------------------------------------------------------------------------------------------------------------------
def test_with_the_dial_above_zero_a_short_wait_is_the_loops_hold_first_rung(monkeypatch):
    monkeypatch.setenv("CRISSA_KNEES_RECOVERY_LOOP_MAX_S", "16")
    st, sp, t = _stall()
    out = st.ask(_ph(), 3.0, "x", (), busy=False, tool=None, ready=READY)
    assert out["played"] == LC and out.get("pose_loop") is True and abs(out["lands_at"] - 1003.0) < 1e-6


def test_with_the_dial_above_zero_a_wait_the_loop_cannot_cover_is_the_way_down_first(monkeypatch):
    monkeypatch.setenv("CRISSA_KNEES_RECOVERY_LOOP_MAX_S", "16")
    st, sp, t = _stall()
    ph = _ph()
    out = st.ask(ph, 20.0, "x", (), busy=False, tool=None, ready=READY)
    assert out["played"] == DOWN and out["way_down"] is True and out["key"] == DESK and out.get("pose_loop") is False
    assert abs(out["lands_at"] - (1000.0 + K.entry_melt_s() + 4.0)) < 1e-3          # the melt in + the film: its length counts toward the need
    assert ph.seq.knees_armed() and ph.seq.knees_move_pending() == "down"
    assert st.key is None                                                         # no desk pause clip was started


def test_with_the_dial_above_zero_a_second_ask_after_the_ceiling_is_the_way_down_not_a_refusal(monkeypatch):
    monkeypatch.setenv("CRISSA_KNEES_RECOVERY_LOOP_MAX_S", "16")
    st, sp, t = _stall()
    ph = _ph()
    a = st.ask(ph, 16.0, "x", (), busy=False, tool=None, ready=READY)
    assert a["played"] == LC
    b = st.ask(ph, 4.0, "x", (), busy=False, tool=None, ready=READY)
    assert b["played"] == DOWN and b["way_down"] is True


@pytest.mark.parametrize("need", [1.5, 3.0, 8.0, 20.0])
def test_his_ruling_by_default_any_pose_wait_is_the_way_down_no_loop_hold(need):
    st, sp, t = _stall()
    out = st.ask(_ph(), need, "x", (), busy=False, tool=None, ready=READY)
    assert out["played"] == DOWN and out["way_down"] is True and out["key"] == DESK and not out.get("pose_loop")


def test_after_the_way_down_the_forward_desk_may_get_a_desk_pause_clip():
    st, sp, t = _stall()
    ph = _ph(DESK)                                   # forward at the desk: the standard ladder
    assert ph.seq.knees_recovery_state(DESK) is None
    assert st.plan(ph, 6.0, (), busy=False, tool=None, ready=READY).get("pick") in PAUSES


def test_a_second_ask_while_the_way_down_is_pending_gives_the_same_film_not_a_desk_clip():
    st, sp, t = _stall()
    ph = _ph(same_hub=True)
    a = st.ask(ph, 20.0, "x", (), busy=False, tool=None, ready=READY)
    t["n"] += 0.2
    b = st.ask(ph, 5.0, "x", (), busy=False, tool=None, ready=READY)
    assert b["played"] == DOWN and abs(b["lands_at"] - a["lands_at"] - 0.2) < 0.05 and b["played"] not in PAUSES


def test_while_the_way_down_is_on_the_glass_the_answer_is_its_end_and_no_desk_clip():
    st, sp, t = _stall()
    ph = _ph(DOWN, same_hub=True, i=48)              # half-way through the 96-frame film
    out = st.ask(ph, 6.0, "x", (), busy=False, tool=None, ready=READY)
    assert out["played"] == DOWN and abs(out["lands_at"] - 1002.0) < 1e-3
    assert st.plan(ph, 6.0, (), busy=False, tool=None, ready=READY).get("pick") is None
    land = st.land(ph, 0, 1001.0, "x", ())
    assert land["ok"] is True and abs(land["lands_at"] - 1002.0) < 1e-3 and land["way_down"] is True


def test_a_desk_pause_clip_may_follow_from_the_forward_desk():
    st, sp, t = _stall()
    ph = _ph(DESK, same_hub=True)                    # the way down has played: she is forward at the desk
    assert ph.seq.knees_recovery_state(DESK) is None
    why = st._refuse(ph, 6.0, 1000.0, (), False, None)
    assert "hug-knees" not in why                    # the recovery guard is not what stops a desk clip at the desk


def test_the_switch_off_is_as_before(monkeypatch):
    monkeypatch.setenv("CRISSA_KNEES_RECOVERY_WAY_DOWN", "0")
    st, sp, t = _stall()
    monkeypatch.setenv("CRISSA_KNEES_RECOVERY_LOOP_MAX_S", "16")
    out = st.ask(_ph(), 40.0, "x", (), busy=False, tool=None, ready=READY)
    assert out["played"] == LC and out["capped"] is True and abs(out["lands_at"] - 1016.0) < 1e-6
    ph = _ph(DOWN, i=48)
    assert st.land(ph, 0, 1001.0, "x", ()).get("way_down") is None


def test_the_way_down_is_not_asked_while_her_voice_is_on_the_air():
    st, sp, t = _stall()
    ph = _ph()
    ph.mouth = type("M", (), {"painting": lambda self: True})()
    out = st.ask(ph, 20.0, "x", (), busy=False, tool=None, ready=READY)
    assert out["played"] is None and ph.seq.knees_move_pending() is None


# ---- 3. house-speak: the held piece is drawn again for the desk ----------------------------------------------------------------------------------------------
def _hs():
    s = importlib.util.spec_from_file_location("hs_wd", ROOT / "scripts" / "house-speak.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def test_house_speak_recues_the_held_piece_to_the_desk_loop_at_the_landing(monkeypatch):
    hs = _hs()
    seen = {}
    prep = type("P", (), {"recue": lambda self, b: seen.update(b) or {"recued": True}})()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": {"key": LC, "fps": 24.0, "frames": 241}}})
    ok = hs._way_down_recue(prep, {"played": DOWN, "way_down": True, "key": DESK, "lands_at": 1004.4})
    assert ok and seen["loop_clock"]["key"] == DESK and seen["loop_clock"]["frame"] == 0 and abs(seen["loop_clock"]["at"] - 1004.4) < 1e-6


def test_house_speak_leaves_a_plain_answer_alone(monkeypatch):
    hs = _hs()
    prep = type("P", (), {"recue": lambda self, b: pytest.fail("no re-cue")})()
    assert hs._way_down_recue(prep, {"played": LC, "pose_loop": True, "lands_at": 1004.0}) is False


def test_audit_the_idle_bag_hole_reproduces_with_the_switch_off(monkeypatch):
    monkeypatch.setattr(C, "KNEES_RECOVERY_WAY_DOWN", False)
    got = set()
    for seed in range(200):
        ph = _ph(LC, same_hub=True)
        ph.seq.rng = random.Random(seed)
        ph.seq.wraps = 10
        got.add(ph.seq.next_key())
    assert got & set(PAUSES), got
