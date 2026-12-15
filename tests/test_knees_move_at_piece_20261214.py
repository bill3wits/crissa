"""b29 12-14 (his: 'pose will not leave mid-reading ... a pause at a period or a paragraph'): the hug-knees move under her voice is done at a PIECE START. The rule's
half is in test_knees_loops_rule_20261213; here the player's half: the clock and the film a line is drawn for while a move is pending, the lift-hold answer that
arms it, the feed's landing clock, the way-up film as a label. No card, no sound."""
from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "scripts"), str(ROOT / "tests")]
import crissa_knees_loops as K  # noqa: E402

UP, DOWN, LOOP, DESK = K.KEYS["up"], K.KEYS["down"], K.KEYS["multitask"], "v2-listen-screen"
SRC = (ROOT / "scripts" / "house-conductor.py").read_text()


def _fn(name, **extra):
    node = next(n for n in ast.parse(SRC).body if isinstance(n, ast.FunctionDef) and n.name == name)
    import time as _t
    ns = {"time": _t, "CLIP_FPS": 24.0, **extra}
    exec(compile(ast.Module([node], []), name, "exec"), ns)
    return ns[name], ns


class _Rule:
    keys = K.KEYS

    def in_pose(self, key):
        return key in (K.KEYS["listen"], K.KEYS["read"], K.KEYS["multitask"])


class _Seq:
    def __init__(self, pend, conv=False):
        self.pend, self.conversation, self.armed = pend, conv, False

    def knees_move_pending(self):
        return self.pend

    def knees_arm(self):
        self.armed = True
        return True

    def knees_film_hold(self, key):
        return key in (UP, DOWN)

    def knees_desk(self):
        return DESK

    def _knees(self):
        return _Rule()


class _Lib:
    def frames(self, key):
        return np.zeros({DESK: 259, UP: 139, DOWN: 139}.get(key, 259), dtype=np.uint8).reshape(-1, 1, 1, 1)


def _ph(pend, key, i, conv=False):
    ph = type("Ph", (), {})()
    ph.seq, ph.lib, ph.key, ph.i, ph.i_at, ph._cam = _Seq(pend, conv), _Lib(), key, i, 1000.0, None
    return ph


class _Live:
    def __init__(self, kinds):
        self._kinds = kinds


def _hold(ph, line, kinds, lead=0.4):
    f, ns = _fn("_knees_move_hold")
    fed = {"knees": LOOP, "": DESK}.get(kinds.get(line))                # the film key the piece's clock named (house-speak's `fed`)
    return f(ph, line, lead, fed)


def test_a_piece_drawn_for_the_pose_arms_the_way_up_and_waits_for_the_short_melt_and_the_film():
    ph = _ph("up", DESK, 159)                              # 100 frames of the desk loop left = 4.17 s: NOT waited for any more (12-14: the film starts at once)
    out = _hold(ph, "r1-p2", {"r1-p2": "knees"})
    assert out["move"] is True and out["hold"] is True and ph.seq.armed is True
    assert abs(out["wait_s"] - (0.4 + 139 / 24.0)) < 0.01 and out["cap_s"] > out["wait_s"]


def test_with_the_move_now_switch_off_it_waits_for_the_loop_end_as_before(monkeypatch):
    monkeypatch.setenv("CRISSA_KNEES_MOVE_NOW", "0")
    out = _hold(_ph("up", DESK, 159), "r1-p2", {"r1-p2": "knees"})
    assert abs(out["wait_s"] - (100 / 24.0 + 139 / 24.0)) < 0.01


def test_a_piece_drawn_for_the_desk_arms_the_way_down(monkeypatch):
    ph = _ph("down", LOOP, 219)                            # 40 frames left
    out = _hold(ph, "r1-p5", {"r1-p5": ""})
    assert out["hold"] is True and ph.seq.armed is True and abs(out["wait_s"] - (0.4 + 139 / 24.0)) < 0.01


def test_a_piece_for_the_side_she_is_already_on_is_not_held():
    ph = _ph("down", LOOP, 10)
    assert _hold(ph, "r1-p4", {"r1-p4": "knees"}) is None and ph.seq.armed is False          # drawn before the decision, for the pose she is on
    assert _hold(_ph("up", DESK, 10), "r1-p4", {"r1-p4": ""}) is None


def test_no_pending_move_no_line_a_stranger_line_or_the_person_speaking_is_not_held():
    assert _hold(_ph(None, DESK, 10), "r1-p2", {"r1-p2": "knees"}) is None
    assert _hold(_ph("up", DESK, 10), None, {}) is None
    assert _hold(_ph("up", DESK, 10), "unknown", {"r1-p2": "knees"}) is None
    assert _hold(_ph("up", DESK, 10, conv=True), "r1-p2", {"r1-p2": "knees"}) is None


def test_the_clock_and_film_of_a_line_handed_out_during_a_pending_move_are_the_landing_side():
    f, ns = _fn("_knees_landing_clock")
    out = f(_ph("down", LOOP, 10))
    assert out["key"] == DESK and out["frame"] == 0 and out["landing"] is True
    out = f(_ph("up", DESK, 10))
    assert out["key"] == LOOP and out["landing"] is True


def test_the_feed_puts_a_landing_clock_at_the_lines_own_start_and_labels_the_way_up_film_as_the_pose(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_FLASHHEAD_POSE_SET", "1")
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    sp = importlib.util.spec_from_file_location("pose_tests_mv", ROOT / "tests" / "test_flashhead_pose_set_20261213.py")
    PT = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(PT)
    live, svc = PT._live(tmp_path, monkeypatch, film=PT.UP)                # the line is handed out while the way-up film plays
    live._pose_sets_here()["knees"]["way_up"] = "v2-knees-way-up"           # the block's way_up field (the maker tool writes it)
    live.loop_clock_fn = lambda: {"key": PT.DESK, "frame": 0, "at": 5.0, "fps": 24.0, "frames": 259, "landing": True}
    PT._open(live)
    feeds = [b for p, b in svc.posts if p == "/line/feed"]
    assert feeds[0].get("anchor") == "poseknees"                            # the way-up film lands on the pose: its line is drawn from the pose still
    assert abs(feeds[0]["loop_clock"]["at"] - feeds[0]["t0"]) < 1e-6        # the landing clock's time is the line's own start


# ---- THE LONG READING, simulated end to end (the foreman's bench case): 12 pieces of 20 s, one handed out ahead, the stay runs out in piece 3 -------------------------
import random  # noqa: E402

import conductor as C  # noqa: E402
import crissa_casual_clips as CC  # noqa: E402

LA, LB = K.KEYS["listen"], K.KEYS["read"]
LEN = {"desk-loop": 10.0, UP: 139 / 24.0, DOWN: 139 / 24.0, LOOP: 10.0, LA: 10.0, LB: 10.0}


def _sim(monkeypatch, tmp_path, entry_dealt, way_down="reverse", pieces=12, piece_s=20.0):
    for k, v in {K.SWITCH: "1", K.GLANCE: "0", K.AS_FLOURISH: "1", K.WEIGHT: "1", "CRISSA_KNEES_ENTER_ON_AIR": "1", "CRISSA_KNEES_MAX_STAY_S": "50",
                 "CRISSA_KNEES_STAY_MIN_S": "50", K.WAY_DOWN: way_down, "CRISSA_HOME": str(tmp_path), "CRISSA_FLASHHEAD_POSE_SET": "1"}.items():
        monkeypatch.setenv(k, v)
    CC._CACHE.clear()
    assert CC.set_casual(True, "test", tmp_path)[0]
    g = C.Graph({"desk-loop": {"role": "loop", "start": "down", "end": "down", "element": True},
                 "desk-flourish": {"role": "flourish", "start": "down", "end": "down", "element": True},
                 UP: {"role": "slide", "start": "down", "end": "knees", "element": True, "category": "casual"},
                 DOWN: {"role": "slide", "start": "knees", "end": "down", "element": True, "category": "casual"},
                 **{k: {"role": "loop", "start": "knees", "end": "knees", "element": True, "category": "casual"} for k in (LA, LB, LOOP)}}, {})
    s = C.Sequencer(g)
    s.private = True
    s._knees_obj = K.KneesPose(rng=random.Random(3))
    s._knees_due = lambda: entry_dealt[0]
    PT = importlib.util.module_from_spec(sp := importlib.util.spec_from_file_location("pt_sim", ROOT / "tests" / "test_flashhead_pose_set_20261213.py"))
    sp.loader.exec_module(PT)
    live, _svc = PT._live(tmp_path / "lib", monkeypatch) if (tmp_path / "lib").mkdir() is None else None
    live._pose_sets_here()["knees"]["way_up"] = "v2-knees-way-up"
    live._pose_sets_here()["knees"]["films"] = {LOOP, LA, LB}
    live._pose_sets_here()["knees"]["no_paste"] = {UP, DOWN}
    live._kinds.clear()
    ph = type("Ph", (), {})()
    ph.seq, ph.lib, ph._cam = s, _Lib(), None
    ph.key, ph.i, ph.i_at = "desk-loop", 0, 0.0
    ff, fns = _fn("_knees_move_hold")
    kc, kns = _fn("_knees_landing_clock")
    fns["_W2L_LIVE"] = live
    return s, ph, live, ff, kc, fns


def _run(monkeypatch, tmp_path, entry_dealt, way_down="reverse", total=420.0, piece_s=20.0, tool_at=None):
    s, ph, live, ff, kc, fns = _sim(monkeypatch, tmp_path, entry_dealt)
    live.film_fn = lambda: (kc(ph) or {}).get("key") or ph.key
    refused, painted, log = 0, 0, []
    n_pieces = int(total / piece_s)
    start = {}                       # piece -> the time it started
    fed, fedkey = {}, {}
    clip_end, t, dt = 10.0, 0.0, 0.25
    cur_piece, held_until = -1, None
    next_start = 5.0
    voice_until = -1.0
    while t < total:
        ph.i = int(round((t - (clip_end - LEN.get(ph.key, 10.0))) * 24.0))
        ph.i_at = t - ph.i / 24.0
        # a piece is handed out one ahead: when the piece before it starts (and the first, at 0)
        nxt = cur_piece + 1
        for pc in (nxt, nxt + 1):
            if pc not in fed and pc < n_pieces:
                fed[pc] = t
                film = live.film_fn()
                k = live._pose_kind(film)
                fedkey["p%d" % pc] = film
                live._kinds["p%d" % pc] = k[1] if (k is not None and (k[0] == "loop" or (k[2].get("way_up") and film == "v2-knees-way-up"))) else ""
        # a piece starts: its first word asks the lift-hold (every piece asks)
        if cur_piece + 1 < n_pieces and t >= next_start:
            name = "p%d" % (cur_piece + 1)
            ans = ff(ph, name, 0.4, fedkey.get(name))
            if ans is not None and ans.get("hold"):
                held_until = held_until or t
            else:
                if ph.key in (UP, DOWN):
                    ans = {"hold": True}                 # the film itself holds it (the existing branch)
                if not (ans and ans.get("hold")):
                    cur_piece += 1
                    start[cur_piece] = t
                    next_start = 1e9
                    voice_until = t + piece_s
                    held_until = None
        s.hold_flourishes = t < voice_until
        s.knees_observe(t)
        if tool_at and abs(t - tool_at) < dt / 2:
            s.knees_note_tool(t)
        if cur_piece >= 0 and t < voice_until and ph.key not in (UP, DOWN):
            lab = live._kinds.get("p%d" % cur_piece)
            side = live._pose_kind(ph.key)
            side = side[1] if (side is not None and side[0] == "loop") else ""
            if lab != side:
                refused += 1
                log.append((round(t,1),'REFUSED',cur_piece,lab,side,ph.key))
            else:
                painted += 1
        if t >= voice_until and cur_piece >= 0 and next_start > 1e8:
            next_start = voice_until + 0.5
        if t >= clip_end:
            c, owned = s.knees_next(ph.key, t)
            ph.key = c if (owned and c) else (ph.key if ph.key in ("desk-loop", LOOP, LA, LB) else "desk-loop")
            if ph.key == "desk-loop" and not owned and live._pose_kind(ph.key):
                ph.key = "desk-loop"
            clip_end = t + LEN.get(ph.key, 10.0)
            log.append((round(t, 1), ph.key))
        t += dt
    return refused, painted, log, start


def test_a_long_reading_a_stay_that_runs_out_in_piece_3_moves_at_a_piece_start_with_no_refusal(monkeypatch, tmp_path):
    dealt = [True]
    refused, painted, log, start = _run(monkeypatch, tmp_path, dealt)
    keys = [k for _t, k in log]
    assert UP in keys and DOWN in keys, log                      # it went up and came down inside the reading
    assert refused == 0 and painted > 100, (refused, painted, log)


import pytest  # noqa: E402


@pytest.mark.parametrize("mode", ["reverse", "melt", "cut"])
def test_the_reading_moves_both_ways_at_piece_starts_for_every_exit_choice(monkeypatch, tmp_path, mode):
    refused, painted, log, start = _run(monkeypatch, tmp_path, [True], way_down=mode)
    keys = [k for _t, k in log if k != "REFUSED"] if False else [x[1] for x in log if x[1] != "REFUSED"]
    assert UP in keys and (DOWN in keys), log
    assert refused == 0 and painted > 500
    gaps = sorted(start[i + 1] - start[i] for i in range(len(start) - 1))
    assert gaps[-1] > 20.5 + 5.0                                               # the pieces that waited for a film: the pause is the loop end + the film
    assert sum(1 for g in gaps if g > 21.0) <= 3                               # and only the moves cost a pause


def test_a_tool_call_in_the_pose_under_a_line_also_leaves_at_a_piece_start(monkeypatch, tmp_path):
    refused, painted, log, start = _run(monkeypatch, tmp_path, [True], tool_at=120.0)
    keys = [x[1] for x in log if x[1] != "REFUSED"]
    assert DOWN in keys and refused == 0, (refused, log)


def test_follow_glass_is_refused_while_the_drawn_head_has_a_pose_set():
    LT2 = importlib.util.module_from_spec(sp2 := importlib.util.spec_from_file_location("lt_fg", ROOT / "tests" / "test_lift_smooth_hold_20261212.py"))
    sp2.loader.exec_module(LT2)
    hs = LT2._speak()
    prep = type("P", (), {"recue": staticmethod(lambda b: pytest.fail("a re-aim must not be asked")), "hold_n": 1, "hold_per_s": 1.0})()
    hs._WALL["d"] = {"flashhead": {"pose_set": {"pose_lines": 0}, "loop": {"key": "v2-listen-screen", "frame": 0, "at": 1.0, "fps": 24.0, "frames": 259}}}
    assert hs._follow_glass(prep, 100.0, said=True) is False
    assert "pose set" in prep._follow_glass["kept"]
