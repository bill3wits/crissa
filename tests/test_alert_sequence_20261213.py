"""Build 29 part R: the ready window's ALERT SEQUENCE (2026-12-13; lib/alert_sequence.py + the player's glue in scripts/house-conductor.py).

Model-free and port-free. The pure reader / plan / window maths are run as they are; the player's own glue (_ready_notice_alert, the
Playhead's _alert_* methods, _ready_end, _alert_plan) is LIFTED FROM ITS SOURCE and run on a stand-in playhead whose frames are tiny
pictures whose value says which frame they are, so a blend's two sources can be read back exactly."""
from __future__ import annotations

import ast
import json
import os
import random
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(os.environ.get("LIFT_TEST_ROOT") or Path(__file__).resolve().parents[1])
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "tests")]

import alert_sequence as al  # noqa: E402
import lift_notice as ln  # noqa: E402
import typed_up  # noqa: E402
import work_return_beat as wrb  # noqa: E402
from conductor import Graph, Sequencer  # noqa: E402

import test_lift_notice_20261212 as LT  # noqa: E402  (its stand-in world and the lifting helper)

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
SKIN = json.loads((ROOT / "config" / "crissa-default-skin.json").read_text(encoding="utf-8"))["library"]
SHIPPED = SKIN["alert_sequence"]
CFG = dict(SHIPPED, order=["A", "B", "C", "B", "A"])     # the maths of a three-stretch round with a change into and out of C stays pinned here
BASE = "883dccbdb"           # b29's tip before part R: the switch-off comparison reads the ready notice as it was there


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("HOUSE_ALERT_WINDOW", "HOUSE_ALERT_HOLD_S"):
        monkeypatch.delenv(k, raising=False)


# ---- the switch and the hold time ------------------------------------------------------------------------------------------
def test_dark_by_default_and_the_hold_time_is_10_s_capped_at_30():
    assert not al.alert_on()
    assert al.alert_on({"HOUSE_ALERT_WINDOW": "1"}) and not al.alert_on({"HOUSE_ALERT_WINDOW": "0"})
    assert al.hold_seconds() == 10.0
    assert al.hold_seconds({"HOUSE_ALERT_HOLD_S": "99"}) == 30.0
    assert al.hold_seconds({"HOUSE_ALERT_HOLD_S": "0"}) == 0.5
    assert al.hold_seconds({"HOUSE_ALERT_HOLD_S": "x"}) == 10.0


# ---- the reader --------------------------------------------------------------------------------------------------------------
def test_the_library_entry_reads_and_bad_entries_do_not():
    sq = al.parse(CFG)
    assert sq.order == ("A", "B", "C", "B", "A") and sq.fade == 2 and sq.land_clip == "v2-work-a"
    assert sq.stretches["A"] == ("v2-work-a", 24, 71) and sq.stretches["C"] == ("v2-work-b", 42, 89)
    assert al.parse(None) is None and al.parse({}) is None and al.parse({"stretches": {}, "order": []}) is None
    bad = json.loads(json.dumps(CFG))
    bad["order"] = ["A", "Z"]
    assert al.parse(bad) is None
    bad = json.loads(json.dumps(CFG))
    bad["stretches"]["A"]["last"] = 24                      # first == last
    assert al.parse(bad) is None
    bad = json.loads(json.dumps(CFG))
    bad["fade_frames"] = 9
    assert al.parse(bad) is None
    bad = json.loads(json.dumps(CFG))
    bad["stretches"]["A"]["first"] = "x"
    assert al.parse(bad) is None


def test_every_frame_the_plan_reads_must_exist():
    sq = al.parse(CFG)
    n = {"v2-work-a": 259, "v2-work-b": 200}
    assert al.fits(sq, n.get)
    assert not al.fits(sq, {"v2-work-a": 259}.get)                      # work-b not loaded
    assert not al.fits(sq, {"v2-work-a": 165, "v2-work-b": 200}.get)    # B's last 163 + 2 fade frames + 1 is not there
    assert al.fits(sq, {"v2-work-a": 167, "v2-work-b": 200}.get)


# ---- the shipped order (foreman 12-13: C dropped, its change back to B showed a faint double) -----------------------------------
def test_the_shipped_order_is_a_b_a_b_with_c_defined_but_unused():
    assert SHIPPED["order"] == ["A", "B", "A", "B"] and "C" in SHIPPED["stretches"] and "_order_note" in SHIPPED
    sq = al.parse(SHIPPED)
    assert sq is not None and al.fits(sq, {"v2-work-a": 259}.get)         # work-b is not read at all
    plan = al.build_plan(sq)
    assert len(plan) == 48 + 60 + 48 + 60 == 216 and {e.clip for e in plan} == {"v2-work-a"} and all(e.mix_clip in (None, "v2-work-a") for e in plan)
    assert tuple(plan[0])[:5] == ("v2-work-a", 164, "v2-work-a", 24, pytest.approx(1 / 3))      # the round comes round from B
    assert tuple(plan[48])[:5] == ("v2-work-a", 72, "v2-work-a", 104, pytest.approx(1 / 3))      # A -> B
    assert tuple(plan[108])[:5] == ("v2-work-a", 164, "v2-work-a", 24, pytest.approx(1 / 3))     # B -> A
    assert tuple(plan[109])[:5] == ("v2-work-a", 165, "v2-work-a", 25, pytest.approx(2 / 3)) and tuple(plan[110])[:5] == ("v2-work-a", 26, None, 0, 0.0)
    assert tuple(plan[156])[:5] == ("v2-work-a", 72, "v2-work-a", 104, pytest.approx(1 / 3))     # the second A -> B
    ok = [d for d, e in enumerate(plan) if al.landing_ok(e, "v2-work-a")]
    assert len(ok) == 216 - 8 and max(b - a for a, b in zip(ok, ok[1:] + [ok[0] + 216])) == 3    # a hand-back waits 2 frames at most


# ---- the frame maths: exact numbers --------------------------------------------------------------------------------------------
def test_the_plan_is_one_round_of_the_order_and_keeps_every_stretchs_length():
    plan = al.build_plan(al.parse(CFG))
    assert len(plan) == 48 + 60 + 48 + 60 + 48 == 264
    assert [sum(1 for e in plan if e.stretch == s and e.pos == 0) for s in "ABC"] == [2, 2, 1]


def test_the_first_stretch_starts_from_the_last_stretchs_run_on_frames():
    plan = al.build_plan(al.parse(CFG))
    # A (24-71), its predecessor is the last A of the order (71): frames 72 and 73 of the film mixed toward 24 and 25 (1/3, 2/3), then 26...
    assert tuple(plan[0]) == ("v2-work-a", 72, "v2-work-a", 24, pytest.approx(1 / 3), "A", 0)
    assert tuple(plan[1]) == ("v2-work-a", 73, "v2-work-a", 25, pytest.approx(2 / 3), "A", 1)
    assert tuple(plan[2]) == ("v2-work-a", 26, None, 0, 0.0, "A", 2)
    assert tuple(plan[47]) == ("v2-work-a", 71, None, 0, 0.0, "A", 47)


def test_each_change_blends_the_outgoing_stretch_played_on_with_the_incoming_stretchs_start():
    plan = al.build_plan(al.parse(CFG))
    # A -> B at plan 48: film frames 72, 73 (A played on) toward 104, 105; then 106
    assert [tuple(plan[48 + k])[:5] for k in range(3)] == [
        ("v2-work-a", 72, "v2-work-a", 104, pytest.approx(1 / 3)), ("v2-work-a", 73, "v2-work-a", 105, pytest.approx(2 / 3)),
        ("v2-work-a", 106, None, 0, 0.0)]
    # B -> C at plan 108: frames 164, 165 of work-a toward 42, 43 of work-b
    assert tuple(plan[108])[:5] == ("v2-work-a", 164, "v2-work-b", 42, pytest.approx(1 / 3))
    assert tuple(plan[109])[:5] == ("v2-work-a", 165, "v2-work-b", 43, pytest.approx(2 / 3))
    assert tuple(plan[110])[:5] == ("v2-work-b", 44, None, 0, 0.0) and tuple(plan[155])[:5] == ("v2-work-b", 89, None, 0, 0.0)
    # C -> B at plan 156: work-b 90, 91 toward work-a 104, 105
    assert tuple(plan[156])[:5] == ("v2-work-b", 90, "v2-work-a", 104, pytest.approx(1 / 3))
    # B -> A at plan 216: work-a 164, 165 toward 24, 25 (the round then comes round to plan 0)
    assert tuple(plan[216])[:5] == ("v2-work-a", 164, "v2-work-a", 24, pytest.approx(1 / 3)) and tuple(plan[263])[:5] == ("v2-work-a", 71, None, 0, 0.0)


def test_no_fade_is_a_hard_chain_and_one_frame_is_a_half_blend():
    c0 = dict(CFG, fade_frames=0)
    p0 = al.build_plan(al.parse(c0))
    assert len(p0) == 264 and all(e.mix_clip is None for e in p0) and p0[48].idx == 104 and p0[108].clip == "v2-work-b"
    p1 = al.build_plan(al.parse(dict(CFG, fade_frames=1)))
    assert p1[48].w == pytest.approx(0.5) and p1[49].mix_clip is None and p1[49].idx == 105


def test_joining_is_at_the_frame_she_is_on_and_nowhere_else():
    plan = al.build_plan(al.parse(CFG))
    assert al.entry_index(plan, "v2-work-a", 30) == 6                      # inside A
    assert al.entry_index(plan, "v2-work-a", 110) == 54                    # inside B (the first of its two places)
    assert al.entry_index(plan, "v2-work-a", 10) is None and al.entry_index(plan, "v2-work-a", 72) is None   # 72 is only a blend
    assert al.entry_index(plan, "v2-work-b", 50) == 116 and al.entry_index(plan, "v2-work-c", 50) is None


def test_a_handing_back_is_only_at_a_plain_frame_of_her_own_clip():
    plan = al.build_plan(al.parse(CFG))
    ok = [d for d, e in enumerate(plan) if al.landing_ok(e, "v2-work-a")]
    assert 0 not in ok and 2 in ok and 110 not in ok and 156 not in ok and 157 not in ok and 159 in ok
    assert all(plan[d].mix_clip is None and plan[d].clip == "v2-work-a" for d in ok)
    # the wake inside C: the plain frame of work-a that looks most like the glass
    got = al.best_landing(plan, "v2-work-a", plan[120], lambda e: abs(e.idx - 140))
    assert plan[got].idx == 140 and plan[got].clip == "v2-work-a"
    assert al.best_landing(plan, "v2-work-a", None, lambda e: None) is None


# ---- the window --------------------------------------------------------------------------------------------------------------
def test_the_window_opens_renews_and_runs_out_by_the_clock():
    plan = al.build_plan(al.parse(CFG))
    w = al.Window(plan, 24.0)
    assert w.notice(100.0, 10) == "open" and w.until == 110.0
    assert w.notice(104.0, 10) == "renew" and w.until == 114.0           # a further notice renews the hold
    w.start(104.0, 6)
    assert w.active(113.9) and not w.active(114.0) and not w.due(113.0) and w.due(114.0)
    assert w.notice(200.0, 99) == "open" and w.until == 230.0            # the cap is 30 s
    w.end()
    assert not w.active(0.0) and not w.due(1e9)


def test_the_window_counts_film_frames_and_comes_round():
    plan = al.build_plan(al.parse(CFG))
    w = al.Window(plan, 24.0)
    w.notice(0.0, 30)
    w.start(10.0, 6)
    assert w.d_at(10.0) == 6 and w.d_at(11.0) == 30 and w.d_at(10.0 + 1 / 24) == 7
    assert w.d_at(10.0 + 258 / 24) == 0 and w.d_at(10.0 + 259 / 24) == 1   # round again after 264 frames
    assert w.entry(10.0).idx == plan[6].idx


# ---- the player's glue, lifted from its source ----------------------------------------------------------------------------------
LIB = {"v2-work-a": 259, "v2-work-b": 200}
OFF = {"v2-work-a": 0, "v2-work-b": 100}


class FakeLib:
    def frames(self, key):
        n = LIB.get(key)
        if n is None:
            return None
        a = np.zeros((n, 2, 2, 3), np.uint8)
        for i in range(n):
            a[i] = OFF[key] + i if OFF[key] + i < 256 else 255
        return a


def _methods(*names):
    tree = ast.parse(COND)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Playhead")
    out = {}
    for n in cls.body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            out[n.name] = textwrap.dedent(ast.get_source_segment(COND, n))
    assert set(out) == set(names), set(names) - set(out)
    return out


class Mouth:
    def __init__(self):
        self.on = False

    def painting(self):
        return self.on


class World:
    """A stand-in playhead + the real Graph / Sequencer + the lifted glue."""

    def __init__(self, monkeypatch, key="v2-work-a", i=30, conversation=False, say=0):
        monkeypatch.setenv("CRISSA_CORE_ROTATE", "1")
        monkeypatch.setenv("HOUSE_ALERT_WINDOW", "1")
        self.seq, self.ph, self.clock = LT._seq(monkeypatch, key)
        self.seq.graph.clips = dict(self.seq.graph.clips)
        self.log, self.rises = [], []
        self.say = say
        self.lib = FakeLib()
        self.ph.lib = self.lib
        self.ph.mouth = Mouth()
        self.ph.key, self.ph.i, self.ph.i_at, self.ph._clip_accum = key, i, time.time(), 0.0
        self.ph._cam = self.ph._rise = self.ph._alert = self.ph._pending_play = None
        self.ph._rise_run = None
        self.ns = {"alert_sequence": al, "lift_notice": ln, "work_return_beat": wrb, "typed_up": typed_up, "time": time, "IS_BENCH": False,
                   "np": np, "cv2": __import__("cv2"), "json": json, "CLIP_FPS": 24.0, "ROOT": ROOT, "POSE_DIR": Path("/nonexistent-pose-dir"),
                   "say_pending": lambda: self.say, "house_in_conversation": lambda: conversation,
                   "_TYPED_UP": typed_up.TypedUp(), "_READY": ln.ReadyGate(), "WORK_GLANCE_KEY": "work-multitask",
                   "USER_TALK_KEY": "x", "USER_TALK_ENTER": "y", "STATE": {"seq": self.seq, "playhead": self.ph},
                   "_work_beat_other_hold": lambda ph, h: False,
                   "_work_rise": lambda ph, lk, who, early=False, plan=None: (self.rises.append((who, lk)) or True),
                   "action": lambda k, w, who="": self.log.append((k, w)),
                   "_ALERT_PLAN": {"at": -1e9, "got": None, "why": ""}}
        self.ns["_thumb_at"] = lambda key, arr, k: ln.thumb(arr[int(k) % len(arr)]) if False else float(arr[int(k) % len(arr)].mean())
        for fn in ("_alert_plan", "_ready_notice_alert", "_ready_end", "_ready_notice"):
            exec(LT._func(COND, fn), self.ns)
        # the plan reads library.json from POSE_DIR, else the default skin's block when the listen loops agree: give it this skin
        self.ns["POSE_DIR"] = self._pose_dir(monkeypatch)
        for name, src in _methods("_alert_yield", "_alert_end", "_alert_drive", "_alert_drive_inner", "_alert_pic", "_alert_show", "_alert_land").items():
            exec(src, self.ns)
            setattr(type(self.ph), name, self.ns[name])
        # lift_notice.thumb / pix on tiny frames is not what the like test needs: use the picture's value
        class _LN:
            thumb = staticmethod(lambda f: float(np.asarray(f).mean()))
            pix = staticmethod(lambda a, b: abs(a - b))

            def __getattr__(self, n):
                return getattr(ln, n)
        self.ns["lift_notice"] = _LN()

    def _pose_dir(self, monkeypatch):
        d = Path(os.environ.get("TMPDIR", "/tmp")) / ("alert-pose-%d" % os.getpid())
        d.mkdir(exist_ok=True)
        (d / "library.json").write_text(json.dumps({"listen_loop": SKIN["listen_loop"], "alert_sequence": CFG}))
        return d

    def notice(self):
        return self.ns["_ready_notice"](self.ph)

    def pass_(self, now):
        return self.ph._alert_drive(now)


def test_switch_off_the_ready_notice_is_the_one_of_before_part_R(monkeypatch):
    """The recorded trace: every start of LT.Env's tests through the CURRENT _ready_notice with the switch off equals the notice of BASE."""
    try:
        old = subprocess.run(["git", "-C", str(ROOT), "show", "%s:scripts/house-conductor.py" % BASE], capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, OSError):
        pytest.skip("no git history here")
    traces = []
    for src in (old, COND):
        trace = []
        for key, kw in (("v2-work-down", {}), ("v2-work-b", {}), ("v2-work-a", {}), ("v2-fl-head-tilt", {}), ("v2-work-down", {"say": 1}),
                        ("v2-work-down", {"conversation": True})):
            e = LT.Env(monkeypatch, key=key, **kw)
            e.ns["_alert_plan"] = lambda lib: None
            e.ns.pop("_ready_notice_alert", None)
            exec(LT._func(src, "_ready_notice"), e.ns)
            exec(LT._func(src, "_ready_end"), e.ns)
            trace.append(("n1", e.notice(), e.rises, e.flourish, e.seq.ready_until > 0, e.seq.ready_key, e.seq.queued()))
            trace.append(("n2", e.notice()))
            e.ns["_ready_end"]("wake")
            trace.append(("end", e.seq.ready_until, e.seq.ready_key))
        traces.append(json.dumps(trace, default=lambda o: "T", sort_keys=True))
    # the 'until' stamps differ by the clock only: compare the shape
    import re
    strip = lambda t: re.sub(r'"(until|gap_s)": [0-9.eE+-]+', '"\\1": 0', t)
    assert strip(traces[0]) == strip(traces[1])


def test_switch_off_the_alert_glue_does_nothing_at_all(monkeypatch):
    w = World(monkeypatch)
    monkeypatch.setenv("HOUSE_ALERT_WINDOW", "0")
    assert w.ns["_ready_notice_alert"](w.ph, False) is None
    w.seq.ready_until, w.seq.ready_key = time.time() + 9, "v2-work-a"
    assert w.pass_(time.time()) is None and w.ph._alert is None and w.ph.i == 30


def test_a_notice_on_her_working_loop_opens_a_ten_second_window_and_a_further_one_renews_it(monkeypatch):
    w = World(monkeypatch)
    t = time.time()
    out = w.notice()
    assert out["open"] and out["alert"] and out["seconds"] == 10.0 and w.seq.ready_key == "v2-work-a"
    u1 = w.seq.ready_until
    assert 9.5 < u1 - t < 10.5
    time.sleep(0.05)
    out2 = w.notice()
    assert out2["open"] and out2.get("renewed") and w.seq.ready_until > u1             # quiet-time rule is not applied to the window


def test_the_notice_does_nothing_when_she_is_already_up_or_speaking(monkeypatch):
    for key in ("v2-listen-screen", "v2-fl-head-tilt", "v2-fl-stretch"):
        w = World(monkeypatch, key=key)
        out = w.notice()
        assert not out["open"] and not w.seq.ready_active() and w.rises == [], key
    assert not World(monkeypatch, say=1).notice()["open"]
    assert not World(monkeypatch, conversation=True).notice()["open"]


def test_from_heads_down_the_filmed_rise_is_taken_and_the_window_opens(monkeypatch):
    w = World(monkeypatch, key="v2-work-down", i=5)
    out = w.notice()
    assert out["open"] and "rise" in out["how"] and w.rises == [("ready", "v2-work-a")] and w.seq.ready_key == "v2-work-a"


def test_the_sequence_waits_for_a_frame_inside_a_stretch_then_plays_from_exactly_that_frame(monkeypatch):
    w = World(monkeypatch, i=10)                                  # frame 10 is before every stretch
    w.notice()
    t = time.time()
    assert w.pass_(t) is None and w.ph._alert is None             # the film plays on by itself
    w.ph.i = 30
    assert w.pass_(t) is None and w.ph._alert is not None and w.ph.i == 30       # a plain frame: the normal paint shows it
    assert w.pass_(t + 1.01) is None and w.ph.i == 54              # one second = 24 film frames later
    assert w.ph._alert["w"].d_at(t + 1.01) == 30


def test_a_blend_frame_is_handed_to_the_paint_as_two_real_frames_mixed_by_the_weight(monkeypatch):
    w = World(monkeypatch, i=60)
    w.notice()
    t = time.time()
    w.pass_(t)                                                    # on plan entry 36 (A frame 60)
    pic = w.pass_(t + (12 + 0.25) / 24)                                    # 48 -> the first change, A -> B: film 72 mixed toward 104 at 1/3
    assert pic is not None and w.ph.i == 72
    assert int(pic[0, 0, 0]) == round(72 * (2 / 3) + 104 * (1 / 3))
    pic2 = w.pass_(t + (13 + 0.25) / 24)
    assert int(pic2[0, 0, 0]) == round(73 * (1 / 3) + 105 * (2 / 3))
    assert w.pass_(t + (14 + 0.25) / 24) is None and w.ph.i == 106


def test_stretch_c_shows_work_bs_frames_while_her_own_clip_stays_put(monkeypatch):
    w = World(monkeypatch, i=150)                                 # inside B, then C
    w.notice()
    t = time.time()
    w.seq.ready_until = t + 60
    w.pass_(t)
    w.ph._alert["w"].until = t + 60
    seen = set()
    for k in range(0, 264):
        p = w.pass_(t + (k + 0.25) / 24)
        e = w.ph._alert["w"].entry(t + (k + 0.25) / 24)
        if e.clip == "v2-work-b" and e.mix_clip is None:
            assert p is not None and int(p[0, 0, 0]) == OFF["v2-work-b"] + e.idx and w.ph.key == "v2-work-a"
            seen.add(e.idx)
        elif e.mix_clip is None:
            assert p is None and w.ph.i == e.idx
    assert seen == set(range(44, 90))


def test_the_hold_runs_out_and_she_is_handed_back_at_a_plain_frame_with_the_film_going_on(monkeypatch):
    w = World(monkeypatch, i=30)
    w.notice()
    t = time.time()
    w.pass_(t)
    w.seq.ready_until = t + 4.0                                   # shorten the hold for the trace
    w.ph._alert["w"].until = t + 4.0
    k = 0
    while w.ph._alert is not None and k < 400:
        k += 1
        w.pass_(t + (k + 0.25) / 24)
    assert w.ph._alert is None and k < 4 * 24 + 60 + 8            # handed back at the next plain frame of her own clip after the hold
    assert w.ph.key == "v2-work-a" and w.ph._rise is None
    assert any("hold ran out" in x[1] for x in w.log)
    assert not w.seq.ready_active(t + 5)                          # the Sequencer's holds are off: flourishes and the work mix as before


def test_a_hold_that_runs_out_inside_stretch_c_plays_on_to_the_next_plain_frame_of_her_own_film(monkeypatch):
    w = World(monkeypatch, i=150)
    w.notice()
    t = time.time()
    w.pass_(t)
    plan = w.ph._alert["w"].plan
    d0 = w.ph._alert["w"].d_at(t)
    w.seq.ready_until = t + (155 - d0 + 0.5) / 24                  # runs out on plan 155 = the last frame of C
    w.ph._alert["w"].until = w.seq.ready_until
    seen = []
    for k in range(0, 90):
        w.pass_(t + (k + 0.25) / 24)
        if w.ph._alert is None:
            break
        seen.append(w.ph._alert["w"].d_at(t + (k + 0.25) / 24))
    assert w.ph._alert is None and w.ph._rise is None             # no blend onto the film: a plain hand-back
    assert plan[seen[-1] + 1].clip == "v2-work-a" and plan[seen[-1] + 1].mix_clip is None and seen[-1] + 1 == 158
    assert w.ph.i == plan[158].idx == 106
    # the longest wait for a plain frame of her own film in one round
    ok = {d for d, e in enumerate(plan) if al.landing_ok(e, "v2-work-a")}
    runs, cur = [], 0
    for d in range(2 * len(plan)):
        if (d % len(plan)) in ok:
            runs.append(cur); cur = 0
        else:
            cur += 1
    assert max(runs) == 50 and max(runs) / 24 < 2.1


def test_a_renewal_keeps_the_sequence_going_past_the_first_hold(monkeypatch):
    w = World(monkeypatch, i=30)
    w.notice()
    t = time.time()
    w.pass_(t)
    w.seq.ready_until = t + 4.0
    w.ph._alert["w"].until = t + 4.0
    w.pass_(t + 3.01)
    w.seq.ready_until = t + 13.0                            # a further notice at 3 s
    for k in range(int(3 * 24), int(12 * 24)):
        w.pass_(t + (k + 0.25) / 24)
    assert w.ph._alert is not None                                # still playing at 12 s


def test_a_wake_inside_the_window_hands_her_back_on_the_next_pass_on_a_plain_frame(monkeypatch):
    w = World(monkeypatch, i=30)
    w.notice()
    t = time.time()
    w.pass_(t)
    w.pass_(t + (10 + 0.25) / 24)
    w.ns["_ready_end"]("wake")
    assert w.seq.ready_until == 0.0 and not w.seq.ready_active()
    assert w.pass_(t + (11 + 0.25) / 24) is None and w.ph._alert is None and w.ph.i == 41 and w.ph.key == "v2-work-a"
    assert any("alert sequence ends (wake)" in x[1] for x in w.log)


def test_a_wake_during_a_blend_or_stretch_c_blends_two_frames_onto_the_most_alike_plain_frame(monkeypatch):
    w = World(monkeypatch, i=30)
    w.notice()
    t = time.time()
    w.pass_(t)
    k0 = 120 - 6                                                  # started on plan 6: 114 frames on is plan 120 = work-b frame 54
    pic = w.pass_(t + (k0 + 0.25) / 24)
    assert pic is not None and int(pic[0, 0, 0]) == 100 + 54
    w.ns["_ready_end"]("wake")
    w.pass_(t + (k0 + 1 + 0.25) / 24)
    rz = w.ph._rise
    assert w.ph._alert is None and rz is not None and rz["n"] == 2 and rz["key"] == "v2-work-a"
    assert int(rz["src"][0, 0, 0]) == 100 + 55                    # the blend starts from the picture that was on the glass
    assert 24 <= w.ph.i <= 71 or 104 <= w.ph.i <= 163             # onto one of her own plain frames
    assert abs(w.ph.i - 155) <= 52 and w.ph.i in (list(range(24, 72)) + list(range(104, 164)))


def test_her_voice_or_a_camera_fade_or_a_new_clip_ends_the_sequence_and_no_mouth_is_ever_painted_on_it(monkeypatch):
    w = World(monkeypatch, i=30)
    w.notice()
    t = time.time()
    w.pass_(t)
    w.ph.mouth.on = True                                          # her voice began: landed at once, no picture of the sequence under a mouth
    assert w.pass_(t + (1 + 0.25) / 24) is None and w.ph._alert is None
    w.ph.mouth.on = False
    w2 = World(monkeypatch, i=30)
    w2.notice()
    w2.pass_(t)
    w2.ph.key = "v2-listen-screen"                                # somebody moved her: dropped without touching the film
    assert w2.pass_(t + (1 + 0.25) / 24) is None and w2.ph._alert is None and w2.ph.key == "v2-listen-screen"
    w3 = World(monkeypatch, i=30)
    w3.notice()
    w3.pass_(t)
    w3.pass_(t + (3 + 0.25) / 24)
    w3.ph._cam = {"src": np.zeros((2, 2, 3), np.uint8), "to": "x"}
    assert w3.ph._alert_yield(t) is None and w3.ph._alert is None


def test_a_camera_fade_over_a_blend_starts_from_the_picture_that_was_on_the_glass(monkeypatch):
    w = World(monkeypatch, i=60)
    w.notice()
    t = time.time()
    w.pass_(t)
    pic = w.pass_(t + (12 + 0.25) / 24)
    assert pic is not None
    w.ph._cam = {"src": np.zeros((2, 2, 3), np.uint8), "to": "x"}
    w.ph._alert_yield(t)
    assert int(w.ph._cam["src"][0, 0, 0]) == int(pic[0, 0, 0])


def test_a_library_without_a_sequence_or_with_a_clip_missing_gets_today(monkeypatch):
    w = World(monkeypatch)
    LIB_SAVE = dict(LIB)
    try:
        del LIB["v2-work-b"]
        w.ns["_ALERT_PLAN"].update({"at": -1e9, "got": None})
        assert w.ns["_ready_notice_alert"](w.ph, False) is None             # the old road takes it
    finally:
        LIB.clear()
        LIB.update(LIB_SAVE)


# ---- the ship set and the files ----------------------------------------------------------------------------------------------
def test_the_module_ships_and_the_skin_carries_the_entry():
    pk = json.loads((ROOT / "config" / "crissa-packages.json").read_text(encoding="utf-8"))
    assert "alert_sequence.py" in json.dumps(pk)
    assert (ROOT / "lib" / "alert_sequence.py").exists() and al.parse(CFG) is not None


def test_the_switch_is_read_by_a_function_never_as_a_conductor_global():
    import re
    assert not re.search(r"^[A-Z][A-Z0-9_]*ALERT[A-Z0-9_]*\s*[:=]", COND, re.M)       # the tile key reads every uppercase conductor global
