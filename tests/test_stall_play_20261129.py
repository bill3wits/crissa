"""THE STALL AND THE HEADS-DOWN ROUND'S SCRIPTED MOVES (2026-11-29, build 23's wait bridge, lib/tool_work_down.Stall and
HOUSE_TOOL_WORK_ROLES; his words: "wrap the needed stall sequence into 23 ... get a few kinds to randomize"; "Use those only
if flashHead can't paint her ... Just buy time until she can paint"). The player's half: /v1/stall plays ONE plate-to-plate
clip of the library's `stall` pool for a wait between 1.2 and 9 s (one stall inside it; the ceiling was 4.5 s until 11-29), the loop clock names her landing on the plate, he
speaks = back on the plate within the 0.5 s fade; look_up / back_to_work clips for the heads-down round; off = today.
Model-free: the real lib/conductor Graph and Sequencer under a stand-in playhead; the conductor's glue lifted from source."""
from __future__ import annotations

import ast
import json
import os
import random
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import conductor as C  # noqa: E402
import tool_work_down as T  # noqa: E402
from conductor import Graph, Sequencer  # noqa: E402

COND_PATH = ROOT / "scripts" / "house-conductor.py"
COND = COND_PATH.read_text(encoding="utf-8")
BASE = "7f90be45a"                           # the shared base of build 23's wait-bridge branches
N = 259                                      # every v2 desk film: 10.8 s at 24 a second
SN = 80                                      # a stall: 3.33 s
LU = 60                                      # a look_up: 2.5 s
BW = 48                                      # a back_to_work: 2.0 s
FADE = 0.5


def _row(role="loop", **kw):
    return dict({"file": "x.mp4", "role": role, "start": "down", "end": "down", "element": True, "scheduled": False}, **kw)


STALLS = ("v2-stall-keys", "v2-stall-glance", "v2-stall-smile")
DESK = {
    "v2-listen-screen": _row(idle=True), "v2-listen-door": _row(),
    "v2-work-a": _row(), "v2-work-b": _row(), "v2-work-c": _row(), "v2-work-down": _row(),
    "v2-fl-head-tilt": _row("flourish", speech=True), "v2-fl-stretch": _row("flourish"),
    "v2-stall-keys": _row("flourish", speech=False), "v2-stall-glance": _row("flourish", speech=False),
    "v2-stall-smile": _row("flourish", speech=False),
    "v2-look-up": _row("flourish", speech=False), "v2-back-to-work": _row("flourish", speech=False),
}
LENS = dict({k: SN for k in STALLS}, **{"v2-look-up": LU, "v2-back-to-work": BW})
POOLS = {"v2-listen": ["v2-listen-screen", "v2-listen-door", "v2-fl-head-tilt"],
         "v2-work": ["v2-work-a", "v2-work-b", "v2-work-c", "v2-fl-stretch", "v2-work-down"]}
WORKS = {"v2-work-a", "v2-work-b", "v2-work-c", "v2-work-down"}
ANCHORS = ("clip-v2-listen-screen",)
ROLES = {"stall": list(STALLS)}
PLATE = "v2-listen-screen"


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class Mouth:
    def __init__(self):
        self.on = False

    def painting(self):
        return self.on


class Lib:
    def frames(self, key):
        return [0] * LENS.get(key, N) if key in DESK else None


class PH:
    """The Playhead's surface: key, i, i_at, _cam, _arm_cam (the 0.5 s fade), lib, seq, mouth."""

    def __init__(self, seq, clock, key=PLATE):
        self.seq, self.clock, self.lib, self.mouth = seq, clock, Lib(), Mouth()
        self.key, self.i, self.i_at, self._cam = "", 0, clock(), None
        self.play(key)

    def _arm_cam(self, to_key, *, kind):
        self._cam = {"kind": kind, "to": to_key, "t0": self.clock(), "dur": FADE}

    def play(self, key):
        self.key, self.i, self.i_at = key, 0, self.clock()
        self.seq.entered(key, at=self.clock())

    def cam_done(self):                       # _cam_paint once the fade's time is up
        to, self._cam = self._cam["to"], None
        self.play(to)

    def clip_end(self):                       # _advance at a clip's end: an insert gets first refusal
        cued = self.seq.take_cue(self.clock())
        if cued:
            self.play(cued)


def _world(roles=None, listen=PLATE, conversation=True, key=PLATE):
    g = Graph(dict(DESK), dict(POOLS))
    g.roles = dict(ROLES if roles is None else roles)
    g.listen_loop = listen
    seq = Sequencer(g, rng=random.Random(3))
    seq.private = False
    seq.conversation = conversation
    clock = Clock()
    ph = PH(seq, clock, key)
    notes = []
    st = T.Stall(clock=clock, rng=random.Random(7), note=lambda what, why: notes.append(why))
    return st, ph, clock, notes


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_TOOL_WORK_SETTLE_S",
              "HOUSE_TOOL_WORK_MAX_S", "HOUSE_TOOL_WORK_PLAY_ON_S", "HOUSE_TOOL_WORK_PLATE", "HOUSE_TOOL_WORK_ROLES",
              "HOUSE_STALL_PLAY", "HOUSE_TOOL_WORK_DOWN"):
        monkeypatch.delenv(k, raising=False)


def _play_through(st, ph, clock):
    """The fade in, the stall to its end, the seam takes the plate, the tick lands her."""
    clock.t += FADE
    ph.cam_done()
    st.tick(ph)
    clock.t += SN / 24.0
    ph.clip_end()
    st.tick(ph)


# ---- P1: one stall, from the plate, by the fade ----------------------------------------------------------------------
def test_a_wait_in_range_plays_one_stall_by_the_fade_and_queues_the_plate():
    st, ph, clock, _ = _world()
    ph.i, ph.i_at = 40, clock()
    out = st.ask(ph, 2.5, "r1-p2", ANCHORS)
    assert out["ok"] is True and out["played"] in STALLS, out
    assert ph._cam == {"kind": "fade", "to": out["played"], "t0": clock.t, "dur": FADE}
    assert out["lands_at"] == round(clock.t + FADE + SN / 24.0, 3) and out["why"]
    assert ph.seq.queued() == [PLATE]            # the plate is taken at the stall's end
    assert set(out) == {"ok", "played", "lands_at", "why"}


def test_at_its_end_the_seam_takes_the_plate_frame_0_and_she_has_landed():
    st, ph, clock, notes = _world()
    out = st.ask(ph, 3.0, "", ANCHORS)
    _play_through(st, ph, clock)
    assert ph.key == PLATE and ph.i == 0 and st.key is None and "landed" in notes[-1]
    assert ph.seq.queued() == [] and out["played"] not in ph.seq.wait_pass


def test_never_the_same_stall_twice_running(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_GAP_S", "0")
    st, ph, clock, _ = _world()
    seen = []
    for _ in range(8):
        out = st.ask(ph, 2.0, "", ANCHORS)
        assert out["played"], out
        seen.append(out["played"])
        _play_through(st, ph, clock)
    assert all(a != b for a, b in zip(seen, seen[1:])), seen
    assert len(set(seen)) >= 2


@pytest.mark.parametrize("need, word", [(0.8, "under"), (1.19, "under"), (9.1, "over"), (30, "over"), ("x", "number")])
def test_a_wait_out_of_range_plays_nothing(need, word):
    st, ph, clock, _ = _world()
    out = st.ask(ph, need, "", ANCHORS)
    assert out["played"] is None and out["lands_at"] is None and word in out["why"]
    assert ph._cam is None and ph.seq.queued() == []


def test_the_range_ends_are_in_and_the_dials_move_them(monkeypatch):
    st, ph, clock, _ = _world()
    assert st.ask(ph, 1.2, "", ANCHORS)["played"]
    st, ph, clock, _ = _world()
    assert st.ask(ph, 9.0, "", ANCHORS)["played"]
    monkeypatch.setenv("HOUSE_STALL_MAX_S", "6")
    st, ph, clock, _ = _world()
    assert st.ask(ph, 5.5, "", ANCHORS)["played"]
    st, ph, clock, _ = _world()
    assert st.ask(ph, 6.5, "", ANCHORS)["played"] is None


def test_not_on_her_plate_loop_plays_nothing():
    st, ph, clock, _ = _world(key="v2-listen-door")
    out = st.ask(ph, 2.0, "", ANCHORS)
    assert out["played"] is None and "plate" in out["why"] and ph._cam is None


def test_on_the_air_plays_nothing():
    st, ph, clock, _ = _world()
    ph.mouth.on = True
    assert st.ask(ph, 2.0, "", ANCHORS)["why"] == "she is on the air"
    ph.mouth.on = False
    assert st.ask(ph, 2.0, "", ANCHORS, busy=True)["played"] is None


def test_in_another_flourish_or_a_move_plays_nothing():
    st, ph, clock, _ = _world(key="v2-fl-head-tilt")
    assert "not a loop" in st.ask(ph, 2.0, "", ANCHORS)["why"]
    st, ph, clock, _ = _world()
    ph._arm_cam("v2-listen-door", kind="fade")
    assert "move" in st.ask(ph, 2.0, "", ANCHORS)["why"]


def test_heads_down_at_her_work_plays_nothing():
    st, ph, clock, _ = _world()
    tw = T.ToolWork(clock=clock, rng=random.Random(1))
    tw.ask_down("tool call", "display")
    out = st.ask(ph, 2.0, "", ANCHORS, tool=tw)
    assert out["played"] is None and "heads down" in out["why"]


def test_a_library_with_no_stall_clip_plays_nothing():
    st, ph, clock, _ = _world(roles={})
    out = st.ask(ph, 2.0, "", ANCHORS)
    assert out["played"] is None and "no stall clip" in out["why"] and ph.seq.queued() == []


def test_the_last_stall_must_have_ended_eight_seconds_ago():
    st, ph, clock, _ = _world()
    st.ask(ph, 2.0, "", ANCHORS)
    assert "already playing" in st.ask(ph, 2.0, "", ANCHORS)["why"]
    _play_through(st, ph, clock)
    clock.t += 7.0
    assert "ago" in st.ask(ph, 2.0, "", ANCHORS)["why"]
    clock.t += 1.01
    assert st.ask(ph, 2.0, "", ANCHORS)["played"]


def test_a_stall_passes_the_conversation_hold_and_the_speech_tail_hold(monkeypatch):
    """Both block a `speech: false` flourish today (take_cue leaves it queued): the stall is let through while in flight."""
    monkeypatch.setattr(C, "CONV_HOLD", True)
    st, ph, clock, _ = _world(conversation=True)
    ph.seq.hold_flourishes = True                # her last line ended under SPEECH_TAIL_HOLD_S: still counted on air
    held = ph.seq.insert("v2-stall-keys", clock(), ttl=0, front=True, by="test")
    assert held["taken"] and ph.seq.take_cue(clock()) is None          # today: held
    ph.seq._q = []
    out = st.ask(ph, 2.0, "", ANCHORS)
    assert out["played"] in STALLS and ph._cam["to"] == out["played"]
    clock.t += FADE
    ph.cam_done()
    assert ph.seq.rest_while_speaking(ph.key) is None                 # the tail hold does not cut it to her rest
    st.tick(ph)
    assert ph.key == out["played"] and st.key == out["played"]


# ---- P2: the loop clock names the landing --------------------------------------------------------------------------------
def test_the_clock_names_the_plate_frame_0_at_the_landing_and_reading_it_ends_nothing():
    st, ph, clock, _ = _world()
    out = st.ask(ph, 2.0, "", ANCHORS)
    c = st.clock_for(ph, ph.lib.frames)
    assert c == {"key": PLATE, "frame": 0, "at": round(st.lands_at, 4), "fps": 24.0, "frames": N}
    assert abs(st.lands_at - out["lands_at"]) < 0.001
    clock.t += FADE
    ph.cam_done()
    assert st.clock_for(ph, ph.lib.frames) == c and ph.key == out["played"] and st.key   # still in flight
    clock.t += SN / 24.0
    ph.clip_end()
    assert st.clock_for(ph, ph.lib.frames) is None                    # landed: the glass's own clock is the truth


def _lift(names: set, ns: dict, src: str = COND) -> dict:
    # (12-14) the player's loop clock gained a knees case in cf0f0107a: `_flashhead_loop_clock` calls `_knees_landing_clock` (a melt / the reversed way down
    # names the desk loop). This harness lifts functions by name, so the helper was missing from the namespace, the call raised NameError and the clock's
    # own try/except answered {} (the red from cf0f0107a on). The helper is lifted with it now (current source only); with no knees rule on the fake
    # sequencer it answers None and the clock is the old one, byte for byte (test_the_desk_loop_clock_is_unchanged_without_the_pose).
    want = set(names)
    if "_flashhead_loop_clock" in want and src is COND:
        want = want | {"_knees_landing_clock"}
    tree = ast.parse(src)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
    assert {n.name for n in nodes} == want
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "house-conductor.py", "exec"), ns)  # noqa: S102
    return ns


def _clock_ns(ph, st, pose=Path("/nowhere")):
    return {"os": os, "json": json, "STATE": {"playhead": ph}, "POSE_DIR": pose, "_TOOL_WORK_ANCHORS": {"mtime": None, "loops": ()},
            "tool_work_down": types.SimpleNamespace(STATE=None, STALL=st)}


def test_on_the_players_loop_clock_names_the_stalls_landing(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    monkeypatch.setenv("HOUSE_STALL_PLAY", "1")
    st, ph, clock, _ = _world()
    out = st.ask(ph, 2.0, "", ANCHORS)
    clock.t += FADE
    ph.cam_done()
    ph.i, ph.i_at = 30, clock()                  # the stall on the glass
    got = _lift({"_flashhead_loop_clock"}, _clock_ns(ph, st))["_flashhead_loop_clock"]()
    assert got == {"loop": {"key": PLATE, "frame": 0, "at": round(st.lands_at, 4), "fps": 24.0, "frames": N}}
    assert st.key == out["played"]               # no loop_start_skipped: the line starts on the plate; the stall goes on


def test_off_the_players_loop_clock_is_the_glass(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    st, ph, clock, _ = _world()
    st.ask(ph, 2.0, "", ANCHORS)
    clock.t += FADE
    ph.cam_done()
    ph.i, ph.i_at = 30, 1234.5
    got = _lift({"_flashhead_loop_clock"}, _clock_ns(ph, st))["_flashhead_loop_clock"]()
    assert got == {"loop": {"key": ph.key, "frame": 30, "at": 1234.5, "fps": 24.0, "frames": SN}}


# ---- P3: he speaks, she is back on the plate within the 0.5 s fade -----------------------------------------------------
def test_he_speaks_during_the_stall_and_she_fades_to_the_plate_at_once():
    st, ph, clock, _ = _world()
    st.ask(ph, 3.0, "", ANCHORS)
    clock.t += FADE
    ph.cam_done()
    ph.i = 20
    clock.t += 20 / 24.0
    out = st.end(ph, "he speaks")
    assert ph._cam == {"kind": "fade", "to": PLATE, "t0": clock.t, "dur": FADE}
    assert out["lands_at"] == round(clock.t + FADE, 3)
    assert st.clock_for(ph, ph.lib.frames)["at"] == round(clock.t + FADE, 4)
    clock.t += FADE
    ph.cam_done()
    st.tick(ph)
    assert ph.key == PLATE and ph.i == 0 and st.key is None and ph.seq.queued() == []


def test_he_speaks_during_the_fade_in_and_the_same_dissolve_lands_on_the_plate():
    st, ph, clock, _ = _world()
    st.ask(ph, 3.0, "", ANCHORS)
    t0 = ph._cam["t0"]
    clock.t += 0.2
    st.end(ph, "he speaks")
    assert ph._cam["to"] == PLATE and ph._cam["t0"] == t0 and st.lands_at == t0 + FADE
    assert ph.seq.queued() == []
    clock.t += 0.3
    ph.cam_done()
    st.tick(ph)
    assert ph.key == PLATE and st.key is None


def test_her_mouth_on_the_air_over_a_stall_brings_her_to_the_plate():
    st, ph, clock, _ = _world()
    st.ask(ph, 3.0, "", ANCHORS)
    clock.t += FADE
    ph.cam_done()
    ph.mouth.on = True
    st.tick(ph)
    assert ph._cam["to"] == PLATE and "on air" in st.how
    st.tick(ph)                                   # the fade runs: not re-armed every pass
    assert ph._cam["t0"] == clock.t


def test_anything_else_that_moves_her_and_the_stall_stands_aside():
    st, ph, clock, notes = _world()
    st.ask(ph, 3.0, "", ANCHORS)
    clock.t += FADE
    ph.cam_done()
    ph.play("v2-listen-door")
    st.tick(ph)
    assert st.key is None and "stood aside" in notes[-1] and ph.seq.queued() == []


def test_end_with_no_stall_moves_nothing():
    st, ph, clock, _ = _world()
    out = st.end(ph, "he speaks")
    assert out["playing"] is None and ph._cam is None


# ---- P4: the heads-down round's look_up and back_to_work ---------------------------------------------------------------
SCRIPTED = dict(ROLES, look_up="v2-look-up", back_to_work="v2-back-to-work")


def _tw_world(roles=SCRIPTED):
    _, ph, clock, _ = _world(roles=roles)
    tw = T.ToolWork(clock=clock, rng=random.Random(5))
    return tw, ph, clock


def _ask_down(tw, ph, clock):
    tw.ask_down("tool call", "display")
    tw.tick(ph, anchors=ANCHORS)
    clock.t += 0.31
    tw.tick(ph, anchors=ANCHORS)


def test_roles_on_the_down_plays_back_to_work_then_the_working_film(monkeypatch):
    monkeypatch.setenv("HOUSE_TOOL_WORK_ROLES", "1")
    monkeypatch.setattr(C, "CONV_HOLD", True)
    tw, ph, clock = _tw_world()
    ph.seq.hold_flourishes = True                # inside the speech tail hold
    _ask_down(tw, ph, clock)
    assert ph._cam["to"] == "v2-back-to-work" and tw.via == "v2-back-to-work" and tw.film in WORKS
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key == "v2-back-to-work" and tw.film is not None    # not "stood aside"
    clock.t += BW / 24.0
    ph.clip_end()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key == tw.film and tw.holds(ph) and ph.seq.queued() == []


def test_roles_on_the_up_plays_look_up_and_lands_on_the_plate_at_its_end(monkeypatch):
    monkeypatch.setenv("HOUSE_TOOL_WORK_ROLES", "1")
    tw, ph, clock = _tw_world(roles=dict(ROLES, look_up="v2-look-up"))
    _ask_down(tw, ph, clock)
    film = ph._cam["to"]
    assert film in WORKS                          # no back_to_work named: today's fade down
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    ph.i = 100
    tw.ask_up(ph, "answer", ANCHORS)
    assert ph._cam["to"] == "v2-look-up" and tw.land["how"] == "look_up"
    at = clock.t + FADE + LU / 24.0
    assert tw.clock_for(ph, ph.lib.frames, ANCHORS) == {"key": PLATE, "frame": 0, "at": round(at, 4), "fps": 24.0, "frames": N}
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key == "v2-look-up" and tw.land is not None
    clock.t += LU / 24.0
    ph.clip_end()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key == PLATE and ph.i == 0 and tw.land is None and tw.film is None and ph.seq.queued() == []
    assert not ph.seq.wait_pass


def test_roles_on_an_up_asked_on_the_way_down_finishes_then_looks_up(monkeypatch):
    monkeypatch.setenv("HOUSE_TOOL_WORK_ROLES", "1")
    tw, ph, clock = _tw_world()
    _ask_down(tw, ph, clock)
    clock.t += 0.2
    tw.ask_up(ph, "answer", ANCHORS)              # mid-fade into back_to_work
    assert tw.land["how"] == "after_down" and tw.land["look_up"] == "v2-look-up"
    assert ph.seq.queued() == []                  # the working film queued behind back_to_work is dropped
    clock.t += 0.3
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam["to"] == "v2-look-up"


def test_roles_off_the_named_roles_change_nothing():
    tw, ph, clock = _tw_world()
    _ask_down(tw, ph, clock)
    assert ph._cam["to"] in WORKS and tw.via is None
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    ph.i = 100
    tw.ask_up(ph, "answer", ANCHORS)
    assert ph._cam["to"] == PLATE and tw.land["how"] == "fade"


def test_roles_on_with_none_named_is_todays_round(monkeypatch):
    monkeypatch.setenv("HOUSE_TOOL_WORK_ROLES", "1")
    tw, ph, clock = _tw_world(roles=ROLES)
    _ask_down(tw, ph, clock)
    assert ph._cam["to"] in WORKS and tw.via is None
    clock.t += FADE
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    ph.i = 100
    tw.ask_up(ph, "answer", ANCHORS)
    assert ph._cam["to"] == PLATE and tw.land["how"] == "fade"


# ---- the switches off = today -------------------------------------------------------------------------------------------
def test_the_switches_read_off_unless_set():
    assert T.stall_on({}) is False and T.stall_on({"HOUSE_STALL_PLAY": "0"}) is False
    assert T.stall_on({"HOUSE_STALL_PLAY": "1"}) is True
    assert T.roles_on({}) is False and T.roles_on({"HOUSE_TOOL_WORK_ROLES": "1"}) is True


def test_the_sequencer_lets_nothing_through_while_no_wait_clip_is_in_flight(monkeypatch):
    monkeypatch.setattr(C, "CONV_HOLD", True)
    st, ph, clock, _ = _world(conversation=True)
    seq = ph.seq
    assert seq.wait_pass == set()
    assert seq.conversation_holds("v2-stall-keys") is True             # a flourish in a conversation: held, as today
    seq.hold_flourishes = True
    assert seq.speech_ok("v2-stall-keys") is False                     # `speech: false`: held on the air, as today


def test_off_every_stall_hook_in_the_player_is_behind_the_switch():
    assert "STALL_PLAY = tool_work_down.stall_on()" in COND
    assert COND.count("tool_work_down.STALL.") == 3            # the tick, the clock, the end helper
    assert COND.count("st = tool_work_down.STALL\n") == 1     # the route's state
    assert ('        if head == "/v1/stall":\n' in COND and
            '            if not STALL_PLAY:\n                return self._json(404, {"ok": False, "error": "not found"})' in COND)
    assert COND.count('if head == "/v1/stall":') == 1
    assert "                if STALL_PLAY:\n                    try:\n                        tool_work_down.STALL.tick(" in COND
    assert '            if STALL_PLAY:\n                _stall_end("wake")' in COND
    assert '    if os.environ.get("HOUSE_STALL_PLAY", "0").strip().lower() in ("1", "true", "yes", "on"):\n' in COND
    assert "    if not STALL_PLAY:\n        return None\n    ph = STATE.get(\"playhead\")" in COND        # _stall_end
    assert "if tool_work_down.roles_on() else []" in COND                                        # the warm of the roles


def test_the_end_helper_is_lifted_and_answers_off():
    ns = _lift({"_stall_end"}, {"STALL_PLAY": False, "STATE": {}})
    assert ns["_stall_end"]("wake") is None


def _END(path):
    """(12-14) The guard protects what THIS stall job added, so its span ends at the job's last commit (84e3e8fee), as test_stall_plan's does (STALL_LAST);
    a diff to the whole tree counted every later build-29 edit of a player line (39 lines replaced by 25 unrelated commits: part H, V, the pose set, the cold first
    paint ...) and was red from the first of them. What it must still say is that nothing the job added was dropped: test_the_stall_jobs_added_lines_are_still_there
    below, which reads the tree as it is. A checkout without the commit skips."""
    return ["84e3e8fee"] if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", "84e3e8fee"], capture_output=True).returncode == 0 else ["HEAD"]


@pytest.mark.parametrize("path", ["scripts/house-conductor.py", "lib/conductor.py"])
def test_off_the_player_diff_only_adds_lines(path):
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--numstat", BASE] + _END(path) + ["--", path], capture_output=True, text=True)
    if r.returncode != 0:
        pytest.skip("the base commit is not in this checkout")
    if not r.stdout.strip():
        pytest.fail("no change against the base in %s" % path)
    added, removed, _ = r.stdout.split("\t", 2)
    assert int(removed) == 0 and int(added) > 0, r.stdout


@pytest.mark.parametrize("path", ["scripts/house-conductor.py", "lib/conductor.py"])
def test_the_stall_jobs_added_lines_are_still_there(path):
    """(12-14, the law: a later change may not drop an earlier fix) every substantive line this job added to the player (BASE to its last commit) is still in
    the file today, as a stripped line; a line may only be reworded on purpose, with its own test, and named here."""
    end = _END(path)[0]
    r = subprocess.run(["git", "-C", str(ROOT), "diff", BASE, end, "--", path], capture_output=True, text=True)
    if r.returncode != 0 or end == "HEAD":
        pytest.skip("the base or the job's last commit is not in this checkout")
    added = [l[1:].strip() for l in r.stdout.split("\n") if l.startswith("+") and not l.startswith("+++") and len(l.strip()) > 8]
    here = {x.strip() for x in (ROOT / path).read_text(encoding="utf-8").split("\n")}
    missing = [a for a in added if a not in here]
    assert not missing, missing[:5]
