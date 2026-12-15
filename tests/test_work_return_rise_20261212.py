"""THE LIFT'S FILMED RISE (build 29, HOUSE_WORK_RETURN_RISE; lib/work_return_beat.rise_plan + the player's lines in scripts/house-conductor.py).

Today a lift from a bowed heads-down frame is a 0.5 s cross-fade from ONE frozen frame to the listen loop's frame 0: two faces for about
0.3 s. The rise jumps to the frame of the clip's own filmed rise (its last stretch) whose head pose is nearest and plays film to the seam.
Set RISE_TEST_ROOT to run the same tests against another tree's lib/ and scripts/house-conductor.py (the layer proof does)."""
from __future__ import annotations

import ast
import json
import os
import statistics
import sys
import time
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(os.environ.get("RISE_TEST_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "lib"))

import work_return_beat as wrb  # noqa: E402
from camera_switch import fade_frame  # noqa: E402

SRC = (ROOT / "scripts" / "house-conductor.py").read_text()
REAL = json.loads((Path(__file__).resolve().parent / "fixtures" / "v2-work-down-head-poses-20261212.json").read_text())["frames"]


def _fr(pitch, x=650.0, y=350.0, s=197.0, yaw=0.0, roll=0.0):
    return {"pose": [pitch, yaw, roll], "nose": [x, y], "s": s}


def _synth(n=100, low=-20.0):
    """Upright, a bow down to `low`, held, then a rise of 24 frames back to -4 (the anchor)."""
    out = []
    for k in range(n):
        if k < 10:
            p = -4.0
        elif k < 20:
            p = -4.0 + (low + 4.0) * (k - 10) / 10.0
        elif k < n - 24:
            p = low
        else:
            p = low + (-4.0 - low) * (k - (n - 24)) / 23.0
        out.append(_fr(p, y=350.0 + (p + 4.0) * -1.0))
    return out


# ---- the pure choice ------------------------------------------------------------------------------------------------------
def test_synthetic_bowed_frame_jumps_to_the_matching_frame_on_the_rise():
    tr = _synth()
    p = wrb.rise_plan(tr, 25, 24)
    assert p and p["jump"] and p["j"] >= wrb.ramp_start(tr) and p["j"] >= 25
    assert abs(tr[p["j"]]["pose"][0] - tr[25]["pose"][0]) < 3.0 and p["gap"] < 8.0
    assert wrb.rise_jump(tr, 25, 24) == p["j"]


def test_frame_already_on_the_rise_waits_for_the_seam():
    tr = _synth()
    i = len(tr) - 20
    p = wrb.rise_plan(tr, i, 24, like_gap=0.0)
    assert p == {"j": i, "gap": 0.0, "seam_s": 19 / 24.0, "jump": False}
    assert wrb.rise_jump(tr, i, 24, like_gap=0.0) == i


@pytest.mark.parametrize("bad", ["none", "short", "holei", "holeend", "holestretch", "wrongn", "oob", "nofps"])
def test_none_when_the_track_cannot_be_trusted(bad):
    tr = _synth()
    i, n_frames, fps = 25, None, 24
    if bad == "none":
        tr = None
    elif bad == "short":
        tr = tr[:5]
    elif bad == "holei":
        tr[25] = {"pose": [None, 0, 0], "nose": [1, 1], "s": 1}
    elif bad == "holeend":
        tr[-1] = {}
    elif bad == "holestretch":
        tr[-10] = {"nose": [1, 1]}
    elif bad == "wrongn":
        n_frames = len(tr) + 1
    elif bad == "oob":
        i = 999
    elif bad == "nofps":
        fps = 0
    assert wrb.rise_plan(tr, i, fps, n_frames=n_frames) is None
    assert wrb.rise_jump(tr, i, fps, n_frames=n_frames) is None


def test_none_when_best_match_is_over_the_bar():
    tr = _synth()
    tr[25] = _fr(-20.0, x=900.0)                  # nose far from anywhere on the rise
    assert wrb.rise_plan(tr, 25, 24) is None
    assert wrb.rise_plan(tr, 25, 24, gap_bar=999.0, gain=1.0) is not None


def test_none_when_no_frame_is_within_the_seam_cap():
    tr = _synth(n=120)
    assert wrb.rise_plan(tr, 25, 24, max_s=0.0) is None
    p = wrb.rise_plan(tr, 25, 24, max_s=2.0)
    assert p and p["seam_s"] <= 2.0


def test_none_when_the_frame_is_already_near_the_final_pose():
    tr = _synth()
    assert wrb.rise_plan(tr, 3, 24) is None                       # upright at the start: a fade shows no double face
    assert wrb.rise_plan(tr, 3, 24, like_gap=-1.0) is not None


def test_real_v2_work_down_track():
    assert len(REAL) == 259
    plans = {i: wrb.rise_plan(REAL, i, 24, n_frames=259) for i in range(36, 226)}
    assert all(p is not None for p in plans.values())
    gaps = [p["gap"] for p in plans.values()]
    assert statistics.median(gaps) < 3.0 and max(gaps) < 5.5       # the foreman's offline figures: median 2.2, worst 5.1
    r0 = wrb.ramp_start(REAL)
    assert r0 == 202
    for i, p in plans.items():
        assert p["j"] >= i and p["j"] >= r0 and p["seam_s"] <= 2.0
    assert plans[100]["jump"] and plans[100]["j"] > 200
    assert plans[225]["jump"] is False and plans[225]["j"] == 225
    p117 = plans[117]                                              # the 12-05 case: bowed -16 on frame 117
    assert p117["jump"] and p117["gap"] < 5.5


def test_dials_read_from_the_environment():
    e = {"HOUSE_WORK_RETURN_RISE": "1", "HOUSE_WORK_RETURN_RISE_GAP": "5", "HOUSE_WORK_RETURN_RISE_MAX_S": "1.5",
         "HOUSE_WORK_RETURN_RISE_BLEND": "4"}
    assert wrb.rise_on(e) and wrb.rise_gap(e) == 5.0 and wrb.rise_max_s(e) == 1.5 and wrb.rise_blend(e) == 4
    assert not wrb.rise_on({}) and wrb.rise_gap({}) == 8.0 and wrb.rise_max_s({}) == 2.0 and wrb.rise_blend({}) == 3
    assert wrb.rise_gap({"HOUSE_WORK_RETURN_RISE_GAP": "junk"}) == 8.0
    assert not wrb.rise_on({"HOUSE_WORK_RETURN_RISE": "0"})


def test_load_track_reads_frames_and_remembers(tmp_path):
    (tmp_path / "clip-x.head.json").write_text(json.dumps({"frames": [_fr(-4.0)]}))
    assert wrb.load_track(tmp_path, "clip-x") == [_fr(-4.0)]
    assert wrb.load_track(tmp_path, "clip-nope") is None


# ---- the player's lines, lifted from the source -----------------------------------------------------------------------------
def _lift(names, cls=None):
    tree = ast.parse(SRC)
    if cls:
        body = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body
    else:
        body = tree.body
    fns = [n for n in body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {f.name for f in fns} == set(names)
    log = []
    ns = {"np": np, "time": time, "Path": Path, "work_return_beat": wrb, "fade_frame": fade_frame, "CLIP_FPS": 24.0,
          "POSE_DIR": Path("/nonexistent"), "action": lambda *a: log.append(a), "_WORK_BEAT": wrb.Floor(), "LOG": log,
          "tool_work_down": types.SimpleNamespace(STATE=types.SimpleNamespace(film=None, land=None, held=False, want=False))}
    ns.update({"IS_BENCH": False, "_TYPED_UP": types.SimpleNamespace(active=lambda: False, ask=lambda: None),
               "BOW_GUARD": True, "BOW_LIMIT_DEG": -15.0, "W2L_WHY": {}, "W2L_MODE": "flashhead",
               "house_in_conversation": lambda: False, "STATE": {}})
    ns["typed_up"] = types.SimpleNamespace(on=lambda: True, listen_loop=lambda g, h, c: "v2-listen-screen", camped=lambda g, h, k: k == "v2-work-down")
    exec(compile(ast.Module(body=fns, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


class _Seq:
    def __init__(self):
        self.q, self.graph, self.here, self.cues = [], types.SimpleNamespace(core_now=None), "desk", 0

    def queued(self):
        return list(self.q)

    def insert(self, key, now, ttl=0, front=True, by=""):
        self.q.insert(0, key)
        return {"taken": True}

    def take_cue(self, now):
        self.cues += 1
        return self.q.pop(0) if self.q else None


class _Ph:
    def __init__(self, i=100, track=REAL):
        self.key, self.i, self.i_at, self._clip_accum, self.seq = "v2-work-down", i, 0.0, 0.0, _Seq()
        self._cam = self._rise = self._rise_run = None
        self.armed = []
        self.frames = np.arange(259 * 4 * 4 * 3, dtype=np.uint8).reshape(259, 4, 4, 3)
        self.lib = types.SimpleNamespace(rows={"v2-work-down": {"file": "clip-v2-work-down.mp4"}}, frames=lambda k: self.frames)
        self._track = track

    def _arm_cam(self, to, kind):
        self.armed.append((to, kind))


def _setup(tmp_path, monkeypatch, on, i=100, track=REAL):
    monkeypatch.setenv("HOUSE_WORK_RETURN_RISE", "1" if on else "0")
    ns = _lift(["_work_rise", "_work_rise_early", "_work_beat_lift", "_typed_up_fade", "_work_beat_other_hold", "_typed_up_ask"])
    cls = _lift(["_begin_rise", "_rise_pic"], "Playhead")
    ph = _Ph(i, track)
    (tmp_path / "clip-v2-work-down.head.json").write_text(json.dumps({"frames": track}))
    ns["POSE_DIR"] = tmp_path
    for nm in ("_begin_rise", "_rise_pic"):
        setattr(ph, nm, types.MethodType(cls[nm], ph))
    cls["_begin_rise"].__globals__.update(work_return_beat=wrb, time=time)
    return ns, ph


@pytest.mark.parametrize("fn", ["_work_beat_lift", "_typed_up_fade"])
def test_switch_off_is_todays_fade(tmp_path, monkeypatch, fn):
    ns, ph = _setup(tmp_path, monkeypatch, on=False)
    ns[fn](ph)
    assert ph.armed == [("v2-listen-screen", "fade")] and ph._rise is None and ph.i == 100 and ph.seq.cues == 1


@pytest.mark.parametrize("fn", ["_work_beat_lift", "_typed_up_fade"])
def test_switch_on_jumps_and_queues_for_the_seam(tmp_path, monkeypatch, fn, capsys):
    ns, ph = _setup(tmp_path, monkeypatch, on=True)
    ns[fn](ph)
    assert ph.armed == [] and ph.seq.cues == 0 and ph.seq.q == ["v2-listen-screen"]      # no fade, no take_cue: the seam takes it
    assert ph._rise is not None and ph.i > 200 and ph._rise["j"] == ph.i
    out = capsys.readouterr().out
    assert "[work-beat] filmed rise: v2-work-down f100 -> f%d (gap " % ph.i in out and "), seam in " in out
    assert ns["_work_beat_other_hold"](ph, False) is True                                # a move in progress is seen
    assert ns["_WORK_BEAT"].rising_until > time.time()


@pytest.mark.parametrize("fn", ["_work_beat_lift", "_typed_up_fade"])
def test_switch_on_but_no_plan_is_todays_fade(tmp_path, monkeypatch, fn):
    ns, ph = _setup(tmp_path, monkeypatch, on=True, track=[{}] * 259)
    ns[fn](ph)
    assert ph.armed == [("v2-listen-screen", "fade")] and ph._rise is None and ph.i == 100 and ph.seq.cues == 1


def test_blend_is_film_after_n_frames_and_a_pure_function_of_the_frame(tmp_path, monkeypatch):
    ns, ph = _setup(tmp_path, monkeypatch, on=True)
    ns["_work_beat_lift"](ph)
    j = ph.i
    src = ph._rise["src"]
    assert (src == ph.frames[100]).all()
    for k in range(3):
        ph.i = j + k
        raw = ph.frames[ph.i]
        a = ph._rise_pic(raw)
        b = ph._rise_pic(raw)
        assert (a == b).all() and not (a == raw).all() and ph._base_ki is None
    ph.i = j + 3
    raw = ph.frames[ph.i]
    assert ph._rise_pic(raw) is raw and ph._rise is None                                  # past the blend: film itself


def test_blend_clears_when_the_clip_changes(tmp_path, monkeypatch):
    ns, ph = _setup(tmp_path, monkeypatch, on=True)
    ns["_work_beat_lift"](ph)
    ph.key = "v2-listen-screen"
    raw = ph.frames[0]
    assert ph._rise_pic(raw) is raw and ph._rise is None


# ---- the floor through the rise ------------------------------------------------------------------------------------------------
def _floor_line_ends_on_work(rising):
    monkey = os.environ.get("HOUSE_WORK_RETURN_FLOOR")
    os.environ["HOUSE_WORK_RETURN_FLOOR"] = "1"
    try:
        f = wrb.Floor(clock=lambda: 100.0, ear=lambda: False)
        f.frame(100.0, her_air=True, tail=False, camped=True, pos_s=4.0, pass_s=10.8)       # her voice over a work loop
        if rising:
            f.set_rising(103.0)
        held = f.frame(100.5, her_air=False, tail=False, camped=True, pos_s=4.5, pass_s=10.8)
        return f, held
    finally:
        if monkey is None:
            os.environ.pop("HOUSE_WORK_RETURN_FLOOR", None)
        else:
            os.environ["HOUSE_WORK_RETURN_FLOOR"] = monkey


def test_floor_does_not_end_when_her_line_ends_on_the_rise():
    f, held = _floor_line_ends_on_work(rising=False)
    assert held is False and f.last.startswith("ended: her line ended on work")            # today
    f, held = _floor_line_ends_on_work(rising=True)
    assert held is True and f.armed                                                        # the look-up is held until the seam, then one full pass


def test_floor_one_full_pass_after_the_seam():
    os.environ["HOUSE_WORK_RETURN_FLOOR"] = "1"
    try:
        f = wrb.Floor(clock=lambda: 0.0, ear=lambda: False)
        f.frame(0.0, her_air=True, tail=False, camped=True, pos_s=0.0, pass_s=10.8)
        f.set_rising(5.0)
        assert f.frame(1.0, her_air=False, tail=False, camped=True, pos_s=0.0, pass_s=10.8) is True
        assert f.frame(2.0, her_air=False, tail=False, camped=False, pos_s=0.0, pass_s=10.8) is True     # arrived on listen frame 0
        assert f.frame(8.0, her_air=False, tail=False, camped=False, pos_s=6.0, pass_s=10.8) is True
        assert f.frame(13.0, her_air=False, tail=False, camped=False, pos_s=10.8, pass_s=10.8) is False
        assert f.last.startswith("ended: one full pass")
    finally:
        os.environ.pop("HOUSE_WORK_RETURN_FLOOR", None)


# ---- the tile key ---------------------------------------------------------------------------------------------------------------
def test_no_new_uppercase_global_joins_the_tile_key():
    """patch_dials_print() hashes every uppercase plain module global of the conductor (_patch_dial_names): the rise adds none."""
    for node in ast.parse(SRC).body:
        names = [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)] + \
                ([node.target.id] if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) else [])
        assert not [n for n in names if "RISE" in n.upper()], names
    assert "HOUSE_WORK_RETURN_RISE" not in "".join(l for l in SRC.splitlines() if l.split("=")[0].strip().isupper())


# ---- the gain rule (foreman read-back 12-12): a jump must close most of the way ------------------------------------------------
def _shallow(n=100):
    """No filmed rise: a small sway, the final pose a few units away; the best match closes almost nothing."""
    return [_fr(-4.0 - (6.0 if 20 <= k < 60 else 0.0), y=350.0 + (k % 3)) for k in range(n)]


def test_gain_rule_shallow_loop_is_the_fade():
    tr = _shallow()
    for i in range(20, 60):
        assert wrb.rise_plan(tr, i, 24, like_gap=0.5) is None
    assert wrb.rise_gain({}) == 0.5 and wrb.rise_gain({"HOUSE_WORK_RETURN_RISE_GAIN": "0"}) == 0.05
    assert wrb.rise_gain({"HOUSE_WORK_RETURN_RISE_GAIN": "9"}) == 1.0


def test_gain_rule_waiting_for_the_seam_only_when_far():
    tr = _synth()
    assert wrb.rise_plan(tr, len(tr) - 20, 24, like_gap=0.0)["jump"] is False       # far from the final pose: kept
    sh = _shallow()
    for i in range(80, 100):
        assert wrb.rise_plan(sh, i, 24, like_gap=0.5) is None                       # shallow, last second: the fade, never a wait


def test_gain_rule_real_down_loop_still_all_rise():
    assert all(wrb.rise_plan(REAL, i, 24, n_frames=259) is not None for i in range(36, 226))


# ---- part I-2: the up bar, the earliest signals ----------------------------------------------------------------------------------
def test_up_bar_pure():
    on, off = True, False
    assert wrb.rise_up_deg({}) == -10.0 and wrb.rise_up_deg({"HOUSE_WORK_RETURN_RISE_UP_DEG": "-12.5"}) == -12.5
    assert wrb.up_bar_refuses(-10.1, on) and wrb.up_bar_refuses(-20.0, on)
    assert not wrb.up_bar_refuses(-10.0, on) and not wrb.up_bar_refuses(-3.0, on)          # at the bar and above: painted
    assert not wrb.up_bar_refuses(-20.0, off) and not wrb.up_bar_refuses(None, on)           # not during a rise / no tilt on record
    run = {"key": "v2-work-down", "until": 10.0}
    assert wrb.rise_active(run, "v2-work-down", 9.9) and not wrb.rise_active(run, "v2-work-down", 10.0)
    assert not wrb.rise_active(run, "v2-listen-screen", 1.0) and not wrb.rise_active(None, "x", 1.0)


def _refused(ph, i, guard=True):
    ns = _lift(["_bow_refused"], "Playhead")
    ns["_bow_refused"].__globals__.update(BOW_GUARD=guard, BOW_LIMIT_DEG=-15.0, W2L_WHY={}, work_return_beat=wrb, time=time)
    ph.i, ph.skip = i, None
    ph.lib.tilt = lambda k: [float(p["pose"][0]) for p in ph._track]
    return types.MethodType(ns["_bow_refused"], ph)()


def test_up_bar_in_bow_refused(tmp_path, monkeypatch):
    ns, ph = _setup(tmp_path, monkeypatch, on=True)
    ph.lib.tilt = lambda k: [-20.0] * 218 + [-12.0, -10.0, -9.0] + [-5.0] * 38
    ns["_work_beat_lift"](ph)                                    # a rise is under way on v2-work-down
    ph.lib.tilt = lambda k: [-20.0] * 218 + [-12.0, -10.0, -9.0] + [-5.0] * 38
    fn = _lift(["_bow_refused"], "Playhead")["_bow_refused"]
    fn.__globals__.update(BOW_GUARD=False, BOW_LIMIT_DEG=-15.0, W2L_WHY={}, work_return_beat=wrb, time=time)
    f = types.MethodType(fn, ph)
    got = []
    for i in (217, 218, 219, 220):
        ph.i = i
        got.append(f())
    assert got == [True, True, False, False]                     # -20, -12 refused; -10 (at the bar) and -9 painted, even with the bow guard off
    ph._rise_run = None                                          # no rise: unchanged (guard off = never refused)
    ph.i = 217
    assert f() is False
    ph._rise_run = {"key": "other", "until": time.time() + 9}    # a rise on another clip: unchanged
    assert f() is False


def test_early_signal_begins_the_rise_once(tmp_path, monkeypatch, capsys):
    ns, ph = _setup(tmp_path, monkeypatch, on=True)
    assert ns["_work_rise_early"](ph, "speak") is True
    j = ph.i
    assert j > 200 and ph.seq.q == ["v2-listen-screen"] and ph._rise_run["key"] == "v2-work-down" and ph.armed == []
    assert capsys.readouterr().out.count("filmed rise") == 1
    ph.i = j + 5
    assert ns["_work_rise_early"](ph, "announce") is False       # a second signal while rising: no second jump, no second queue row
    assert ph.i == j + 5 and ph.seq.q == ["v2-listen-screen"] and capsys.readouterr().out.count("filmed rise") == 0
    assert ns["_work_beat_other_hold"](ph, False) is True        # take_lift stands aside
    ph._rise_run["until"] = time.time() - 1
    ph._rise = None                                              # (the blend ends when its frames are painted)
    assert ns["_work_beat_other_hold"](ph, False) is False


def test_early_signal_changes_nothing_when_it_should_not(tmp_path, monkeypatch):
    ns, ph = _setup(tmp_path, monkeypatch, on=False)
    assert ns["_work_rise_early"](ph, "speak") is False and ph.seq.q == [] and ph.i == 100 and ph._rise_run is None
    ns, ph = _setup(tmp_path, monkeypatch, on=True, track=[{}] * 259)          # no plan: nothing queued here, today's road later
    assert ns["_work_rise_early"](ph, "speak") is False and ph.seq.q == [] and ph.i == 100
    ns, ph = _setup(tmp_path, monkeypatch, on=True)
    ns["typed_up"].camped = lambda g, h, k: False                              # she is already up
    assert ns["_work_rise_early"](ph, "speak") is False and ph.seq.q == []


def test_fade_roads_stand_aside_for_a_rise_begun_earlier(tmp_path, monkeypatch):
    for fn in ("_work_beat_lift", "_typed_up_fade"):
        ns, ph = _setup(tmp_path, monkeypatch, on=True)
        assert ns["_work_rise_early"](ph, "announce")
        j = ph.i
        ns[fn](ph)
        assert ph.armed == [] and ph.seq.cues == 0 and ph.seq.q == ["v2-listen-screen"] and ph.i == j


def test_ask_road_begins_the_rise(tmp_path, monkeypatch):
    ns, ph = _setup(tmp_path, monkeypatch, on=True)
    ns["_work_rise"].__globals__.update()
    out = ns["_typed_up_ask"](ph)
    assert out["held"] and out["queued"] and out.get("rise") is True and ph.i > 200 and ph.seq.q == ["v2-listen-screen"]
    ns, ph = _setup(tmp_path, monkeypatch, on=False)
    out = ns["_typed_up_ask"](ph)
    assert out["queued"] and "rise" not in out and ph.i == 100                  # off = today: queued for the seam only


def test_floor_through_an_early_rise_and_her_line(tmp_path, monkeypatch):
    os.environ["HOUSE_WORK_RETURN_FLOOR"] = "1"
    try:
        ns, ph = _setup(tmp_path, monkeypatch, on=True)
        f = ns["_WORK_BEAT"]
        f.clock = lambda: 0.0
        f.ear = lambda: False
        ns["_work_rise_early"](ph, "speak")
        assert not f.take_lift(camped=True, other_hold=ns["_work_beat_other_hold"](ph, False))      # no second lift
        t = time.time()
        f.frame(t, her_air=True, tail=False, camped=True, pos_s=9.0, pass_s=10.8)
        assert f.frame(t + 0.5, her_air=False, tail=False, camped=True, pos_s=9.5, pass_s=10.8) is True   # her short line ended on the rise
    finally:
        os.environ.pop("HOUSE_WORK_RETURN_FLOOR", None)


def test_announce_begins_the_rise_and_cancel_does_not(tmp_path, monkeypatch):
    ns, ph = _setup(tmp_path, monkeypatch, on=True)
    monkeypatch.setenv("HOUSE_FLASHHEAD_ANNOUNCE", "1")
    ann = _lift(["_flashhead_announce"])["_flashhead_announce"]
    live = types.SimpleNamespace(announce=lambda *a, **k: {"ok": True})
    g = ann.__globals__
    g.update(W2L_MODE="flashhead", _w2l_live=lambda: live, _w2l_device=lambda: "flashhead", os=os, STATE={"playhead": ph},
             _work_rise_early=ns["_work_rise_early"], work_return_beat=types.SimpleNamespace(on=lambda: True))
    assert ann({"line": "x", "state": "cancelled"})[0] == 200 and ph._rise_run is None
    assert ann({"line": "x", "t0": 1.0})[0] == 200 and ph._rise_run is not None
