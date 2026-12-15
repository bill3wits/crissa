"""Build 29 part I-4: the lift starts at the NOTICE, and the READY window (2026-12-12; lib/lift_notice.py).

Model-free: the real lib/conductor Graph and Sequencer under the stand-in playhead of test_tool_work_down_20261129; the player's own glue
(_ready_notice, _ready_end, _lift_flourish) LIFTED FROM ITS SOURCE and run here; the ear's send-only notice lifted from its source."""
from __future__ import annotations

import ast
import importlib.util
import os
import random
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("LIFT_TEST_ROOT") or Path(__file__).resolve().parents[1])
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "tests")]

import lift_notice as ln  # noqa: E402
import typed_up  # noqa: E402
import work_return_beat as wrb  # noqa: E402
from conductor import Graph, Sequencer  # noqa: E402

_spec = importlib.util.spec_from_file_location("twd_harness", Path(__file__).resolve().parent / "test_tool_work_down_20261129.py")
TW = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(TW)

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
EAR = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8") \
    if (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").exists() else (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")


def _func(src, name):
    for node in ast.parse(src).body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(src, node)
    raise AssertionError("no %s" % name)


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_FACE_FIRST_PRIORITY_FILE", str(tmp_path / "prefs.json"))
    for k in ("HOUSE_WORK_RETURN_RISE", "HOUSE_LIFT_AT_NOTICE", "HOUSE_LIFT_READY", "HOUSE_LIFT_READY_S"):
        monkeypatch.delenv(k, raising=False)
    wrb._PREFS_CACHE.clear()


# ---- the switches ----------------------------------------------------------------------------------------------------
def test_default_on_under_smooth_and_off_under_fast(tmp_path):
    assert ln.notice_on() and ln.ready_on() and ln.ready_seconds() == 5.0
    (tmp_path / "prefs.json").write_text('{"lift": "fast"}')
    assert not ln.notice_on() and not ln.ready_on()           # Fast: today, byte for byte


def test_kill_switches_and_the_seconds(monkeypatch):
    monkeypatch.setenv("HOUSE_LIFT_READY", "0")
    assert ln.notice_on() and not ln.ready_on()
    monkeypatch.setenv("HOUSE_LIFT_AT_NOTICE", "0")
    assert not ln.notice_on() and not ln.ready_on()
    monkeypatch.setenv("HOUSE_LIFT_READY_S", "9")
    assert ln.ready_seconds() == 9.0
    monkeypatch.setenv("HOUSE_LIFT_READY_S", "999")
    assert ln.ready_seconds() == 30.0
    monkeypatch.setenv("HOUSE_LIFT_READY_S", "x")
    assert ln.ready_seconds() == 5.0


def test_no_new_uppercase_conductor_global_for_the_switches():
    for name in ("HOUSE_LIFT_AT_NOTICE", "HOUSE_LIFT_READY", "HOUSE_LIFT_READY_S"):
        assert name not in COND                              # read in lib/lift_notice only: the tile key reads every uppercase conductor global


# ---- the gate: after a gap, never extended, re-armed only by quiet -------------------------------------------------------------
def test_gate_opens_after_a_gap_and_further_lines_do_not_extend_it():
    t = [1000.0]
    g = ln.ReadyGate(clock=lambda: t[0])
    assert g.notice(False, 5.0)["open"] and g.active()
    t[0] += 3
    assert not g.notice(False, 5.0)["open"] and g.until == 1005.0      # a second line: no extension
    t[0] += 2.5
    assert not g.active()                                              # 5 s from the first line: over


def test_continuous_speech_opens_one_window_not_a_chain():
    t = [0.0]
    g = ln.ReadyGate(clock=lambda: t[0])
    opened = 0
    for _ in range(400):                                               # a television: a line every 6 s for 40 minutes
        t[0] += 6
        opened += bool(g.notice(False, 5.0)["open"])
    assert opened == 1
    t[0] += 31                                                         # then 31 s of quiet: the next line opens a window
    assert g.notice(False, 5.0)["open"]


def test_her_own_voice_neither_opens_nor_counts():
    t = [0.0]
    g = ln.ReadyGate(clock=lambda: t[0])
    t[0] = 50
    assert not g.notice(True, 5.0)["open"] and g.last is None
    assert g.notice(False, 5.0)["open"]


def test_end_closes_the_window():
    g = ln.ReadyGate(clock=lambda: 10.0)
    g.notice(False, 5.0)
    assert g.active()
    g.end()
    assert not g.active()


# ---- flourish_plan: only clean ways -------------------------------------------------------------------------------------------
import numpy as np  # noqa: E402


def _head(n, pitch):
    fr = []
    for k in range(n):
        fr.append({"pose": [pitch(k), 0.0, 0.0], "nose": [100.0, 100.0], "s": 100.0})
    return fr


def test_the_seam_near_means_nothing_to_do():
    head = _head(259, lambda k: -4.0)
    p = ln.flourish_plan(head, lambda k: np.zeros((90, 160), "float32"), 230, 24.0, np.zeros((90, 160), "float32"))
    assert p["how"] == "seam"


def test_a_like_picture_is_a_fade_and_an_unlike_one_is_not():
    head = _head(259, lambda k: -4.0)
    tgt = np.zeros((90, 160), "float32")
    like = lambda k: np.full((90, 160), 2.0, "float32")        # noqa: E731
    unlike = lambda k: np.full((90, 160), 40.0 if k == 20 else 0.0, "float32")     # noqa: E731 (frame 20 holds an arm up)
    assert ln.flourish_plan(head, like, 20, 24.0, tgt)["how"] == "fade"
    assert ln.flourish_plan(head, like, 20, 24.0, tgt, allow_fade=False)["how"] == "rise"
    assert ln.flourish_plan(head, unlike, 20, 24.0, tgt) is None          # an arm in the air: no jump, no fade: she plays on to her seam


def test_a_rise_needs_a_like_picture_in_the_closing_stretch_never_a_pose_match_alone():
    head = _head(259, lambda k: -4.0 if k < 120 else (-4.0 + (k - 120) * 0.0))
    tgt = np.zeros((90, 160), "float32")

    def thumbs(k):                                             # frame 20 looks like nothing in the closing stretch
        return np.full((90, 160), 40.0 if k == 20 else 0.0, "float32")
    assert ln.flourish_plan(head, thumbs, 20, 24.0, tgt, allow_fade=False) is None


def test_a_head_far_from_every_closing_frame_is_refused():
    head = _head(259, lambda k: -25.0 if k < 200 else -4.0)
    z = lambda k: np.zeros((90, 160), "float32")                # noqa: E731
    assert ln.flourish_plan(head, z, 20, 24.0, np.zeros((90, 160), "float32"), allow_fade=False, gap_bar=3.0) is None


# ---- the Sequencer: the window holds flourishes; off = today -------------------------------------------------------------------
def _seq(monkeypatch, key="v2-work-a"):
    monkeypatch.setenv("CRISSA_CORE_ROTATE", "1")
    g = Graph(dict(TW.DESK), dict(TW.POOLS))
    g.roles = {"tool_work": "v2-work-a"}
    g.listen_loop = "v2-listen-screen"
    seq = Sequencer(g, rng=random.Random(3))
    seq.private, seq.conversation = False, False
    clock = TW.Clock()
    ph = TW.PH(seq, clock, key=key)
    return seq, ph, clock


def test_the_window_holds_a_queued_flourish_and_the_roll_and_the_core_turn(monkeypatch):
    seq, ph, _ = _seq(monkeypatch)
    seq.ready_until, seq.ready_key = time.time() + 5, "v2-work-a"
    assert seq.ready_active() and seq.conversation_holds("v2-fl-head-tilt") and not seq.conversation_holds("v2-work-b")
    assert seq._roll() is None and seq.core_turn() is None
    seq.ready_until = time.time() - 1                           # over: today's rules, nothing left behind
    assert not seq.ready_active() and not seq.conversation_holds("v2-fl-head-tilt")


def test_without_a_window_the_sequencer_is_what_it_was(monkeypatch):
    seq, ph, _ = _seq(monkeypatch)
    assert seq.ready_until == 0.0 and not seq.ready_active()
    seq.wraps = 99
    random.seed(7)
    a = [seq.core_turn() for _ in range(5)]
    seq2, _, _ = _seq(monkeypatch)
    seq2.wraps = 99
    random.seed(7)
    assert a == [seq2.core_turn() for _ in range(5)]


# ---- the player's ready notice ---------------------------------------------------------------------------------------------------
class Env:
    def __init__(self, monkeypatch, key="v2-work-down", conversation=False, say=0):
        self.seq, self.ph, self.clock = _seq(monkeypatch, key)
        self.log, self.rises, self.flourish = [], [], []
        self.say = say
        gate = ln.ReadyGate(clock=lambda: time.time())
        self.ns = {"lift_notice": ln, "work_return_beat": wrb, "typed_up": typed_up, "time": time, "IS_BENCH": False,
                   "say_pending": lambda: self.say, "house_in_conversation": lambda: conversation,
                   "_TYPED_UP": typed_up.TypedUp(), "_READY": gate, "WORK_GLANCE_KEY": "work-multitask",
                   "USER_TALK_KEY": "x", "USER_TALK_ENTER": "y", "STATE": {"seq": self.seq},
                   "_work_beat_other_hold": lambda ph, h: False,
                   "_work_rise": lambda ph, lk, who, early=False, plan=None: (self.rises.append((who, lk)) or True),
                   "_lift_flourish": lambda ph, who, target=None, allow_fade=True: (self.flourish.append((who, target)) or {"did": "rise", "why": "stub"}),
                   "action": lambda k, w, who="": self.log.append((k, w))}
        exec(_func(COND, "_ready_notice"), self.ns)
        exec(_func(COND, "_ready_end"), self.ns)

    def notice(self):
        return self.ns["_ready_notice"](self.ph)


def test_from_heads_down_she_goes_to_her_multitasking_loop_by_the_rise_and_flourishes_are_held(monkeypatch):
    e = Env(monkeypatch)
    out = e.notice()
    assert out["open"] and out["target"] == "v2-work-a" and "rise" in out["how"]
    assert e.rises == [("ready", "v2-work-a")] and e.seq.ready_active() and e.seq.ready_key == "v2-work-a"
    assert e.seq.conversation_holds("v2-fl-stretch")
    assert e.seq.queued() == []                                 # opens no turn, queues no cue of its own


def test_on_a_head_up_work_loop_the_multitasking_loop_waits_for_the_seam(monkeypatch):
    e = Env(monkeypatch, key="v2-work-b")
    assert e.notice()["open"] and e.seq.queued() == ["v2-work-a"] and e.rises == []


def test_already_on_the_multitasking_loop_the_window_only_holds_flourishes(monkeypatch):
    e = Env(monkeypatch, key="v2-work-a")
    out = e.notice()
    assert out["open"] and e.seq.queued() == [] and e.rises == [] and e.seq.ready_active()


def test_on_a_flourish_the_lifts_own_flourish_road_is_taken_with_the_multitasking_loop_as_target(monkeypatch):
    e = Env(monkeypatch, key="v2-fl-head-tilt")
    assert e.notice()["open"] and e.flourish == [("ready", "v2-work-a")]


def test_nothing_while_she_speaks_or_a_conversation_is_open_or_second_line_in_quiet(monkeypatch):
    assert not Env(monkeypatch, say=1).notice()["open"]
    assert not Env(monkeypatch, conversation=True).notice()["open"]
    e = Env(monkeypatch)
    assert e.notice()["open"]
    assert not e.notice()["open"]                               # not quiet yet


def test_a_wake_a_turn_or_her_voice_ends_the_window_and_the_normal_road_goes_on(monkeypatch):
    e = Env(monkeypatch, key="v2-work-a")
    e.notice()
    e.ns["_ready_end"]("wake")
    assert not e.seq.ready_active() and e.seq.ready_key is None
    assert not e.seq.conversation_holds("v2-fl-head-tilt")
    e.seq.conversation = True                                   # the wake's own road (the floor) takes her to the listen set exactly as before
    assert e.seq.core_turn() in (None, "v2-listen-screen", "v2-listen-door")


def test_a_false_wake_road_is_todays_no_stuck_state(monkeypatch):
    """Nothing comes inside the window: it lapses by the clock, the Sequencer is as it was (flourishes allowed, the work set turns)."""
    e = Env(monkeypatch, key="v2-work-a")
    e.notice()
    e.seq.ready_until = time.time() - 0.01
    assert not e.seq.ready_active() and not e.seq.conversation_holds("v2-fl-head-tilt")
    e.seq.wraps = 99
    got = {e.seq.core_turn() for _ in range(30)}
    assert got <= {None, "v2-work-b", "v2-work-c", "v2-work-down", "v2-fl-stretch"}       # the work set: she is back to her work


def test_fast_and_the_kill_switch_do_nothing(monkeypatch, tmp_path):
    (tmp_path / "prefs.json").write_text('{"lift": "fast"}')
    e = Env(monkeypatch)
    assert e.notice() == {"ok": True, "open": False, "why": "off"} and not e.seq.ready_active() and e.rises == []
    (tmp_path / "prefs.json").write_text('{"lift": "smooth"}')
    monkeypatch.setenv("HOUSE_LIFT_READY", "0")
    assert e.notice()["why"] == "off" and not e.seq.ready_active()


# ---- the player's flourish road ------------------------------------------------------------------------------------------------
def test_the_wake_the_typed_ask_and_the_voice_all_reach_the_flourish_road_and_the_window_ends_on_each():
    assert "_lift_flourish(ph, \"wake\")" in COND and "_ready_end(\"wake\")" in COND
    assert '_lift_flourish(ph, "typed-up")' in COND and '("typed ask")' in COND
    assert "_ready_end(\"her voice\")" in COND
    assert "_ln.notice_on() and _lift_flourish(ph, who)" in COND                 # speak / announce, via _work_rise_early


# ---- the ear's notice: send-only ---------------------------------------------------------------------------------------------------
def test_the_ears_notice_is_send_only_off_its_own_thread_and_swallows_every_error():
    ns = {"threading": threading, "CONDUCTOR_READY": "http://x/v1/ready"}
    exec(_func(EAR, "ready_notice"), ns)
    seen, done = [], threading.Event()

    def post(url, payload, timeout=None):
        seen.append((url, payload, timeout))
        done.set()
        raise OSError("player down")
    me = threading.get_ident()
    ns["ready_notice"](post=post)
    assert done.wait(2) and seen == [("http://x/v1/ready", {"by": "ear"}, 1.0)]       # no text, no name, a 1 s limit; the error vanished


def test_the_ears_call_sits_after_the_heard_log_guarded_and_changes_no_gate():
    a = EAR.index('"event": "heard"')
    b = EAR.index("ready_notice()", a)
    assert b - a < 900
    guard = EAR[b - 330:b]
    for part in ('gate["paused"]', 'not gate["crissa_hears"]', "not sess_open", 'not gate.get("unpause")', 'not wake_match(text).get("hit")', "READY_NOTICE"):
        assert part in guard
    assert 'if gate["crissa_hears"] or sess_open:' in EAR[b:b + 400]                       # the next line is the ear's own, untouched


# ---- the real pictures (his library; skipped where it is not installed) ---------------------------------------------------------------
LIB = Path(os.path.expanduser("~/crissa-1.0.23/libraries/crissa-desk-v2"))


@pytest.mark.skipif(not (LIB / "clip-v2-work-a.mp4").exists(), reason="his library is not on this machine")
def test_her_multitasking_loop_sits_at_the_anchor_by_the_head_track_and_the_pictures():
    import cv2
    def loop(stem):
        cap, out = cv2.VideoCapture(str(LIB / ("clip-%s.mp4" % stem))), []
        while True:
            ok, f = cap.read()
            if not ok:
                return out
            out.append(ln.thumb(f))
    a, listen = loop("v2-work-a"), loop("v2-listen-screen")
    head_a, head_l = wrb.load_track(LIB, "clip-v2-work-a"), wrb.load_track(LIB, "clip-v2-listen-screen")
    assert len(a) == 259
    seam = wrb._dist(wrb._vec(head_a[-1]), wrb._vec(head_l[0]))
    assert seam < 1.0                                                                    # its last frame IS the anchor pose
    assert ln.pix(a[-1], listen[0]) < 1.0
    assert max(ln.pix(f, listen[0]) for f in a) <= ln.PIX_FADE_BAR                       # any frame fades to the listen loop like today's wake lifts
    down = loop("v2-work-down")
    assert sorted(ln.pix(f, listen[0]) for f in down)[len(down) // 2] > ln.PIX_FADE_BAR  # the bowed clip never would


# ---- _lift_flourish run from the player's source ----------------------------------------------------------------------------------
class _ArrLib:
    def __init__(self, same=True):
        self.same = same
        self.rows = {}

    def frames(self, key):
        n = 259
        return [np.full((72, 128, 3), 200 if (not self.same and k == 20) else 10, "uint8") for k in range(n)]


def _flourish_env(monkeypatch, same, key="v2-fl-head-tilt", hold=False):
    seq, ph, clock = _seq(monkeypatch, key)
    ph.lib, ph.i = _ArrLib(same), 20
    log, rises = [], []
    ns = {"lift_notice": ln, "work_return_beat": wrb, "typed_up": typed_up, "time": time, "IS_BENCH": False, "CLIP_FPS": 24.0, "POSE_DIR": Path("/x"),
          "Path": Path, "_work_beat_other_hold": lambda p, h: hold, "_THUMBS": {},
          "_work_rise": lambda p, lk, who, early=False, plan=None: (rises.append((who, lk, plan and plan["j"])) or True),
          "action": lambda k, w, who="": log.append(w), "print": lambda *a, **k: None}
    monkeypatch.setattr(wrb, "load_track", lambda d, s: [{"pose": [-4.0, 0, 0], "nose": [1, 1], "s": 4.0}] * 259)
    exec(_func(COND, "_thumb_at"), ns)
    exec(_func(COND, "_lift_flourish"), ns)
    return ns, ph, seq, rises, log


def test_on_a_flourish_whose_picture_is_like_the_listen_loops_the_wake_fades_up_now(monkeypatch):
    ns, ph, seq, rises, log = _flourish_env(monkeypatch, same=True)
    out = ns["_lift_flourish"](ph, "wake")
    assert out["did"] == "fade" and ph._cam and ph._cam["kind"] == "fade" and ph._cam["to"] in ("v2-listen-screen", "v2-listen-door")


def test_on_a_flourish_with_an_arm_up_she_plays_on_and_nothing_is_cut(monkeypatch):
    ns, ph, seq, rises, log = _flourish_env(monkeypatch, same=False)
    out = ns["_lift_flourish"](ph, "wake")
    assert out["did"] is None and ph._cam is None and rises == [] and "plays on" in out["why"]


def test_another_move_fast_and_the_kill_switch_leave_the_flourish_alone(monkeypatch, tmp_path):
    ns, ph, seq, rises, log = _flourish_env(monkeypatch, same=True, hold=True)
    assert ns["_lift_flourish"](ph, "wake")["did"] is None and ph._cam is None
    ns, ph, seq, rises, log = _flourish_env(monkeypatch, same=True)
    (tmp_path / "prefs.json").write_text('{"lift": "fast"}')
    assert ns["_lift_flourish"](ph, "wake")["did"] is None and ph._cam is None
    (tmp_path / "prefs.json").write_text('{"lift": "smooth"}')
    monkeypatch.setenv("HOUSE_LIFT_AT_NOTICE", "0")
    assert ns["_lift_flourish"](ph, "wake")["did"] is None
