"""HEADS DOWN WHILE SHE WORKS A TOOL (2026-11-29, lib/tool_work_down.py; his words: "Especially if toolcall as we simply
should animate that to heads down working"). The player's half: a DOWN ask fades a desk library to its working film once
her mouth is off the air, UP lands her on the plate with the loop clock naming the landing, off = today. Model-free: the
real lib/conductor Graph and Sequencer under a stand-in playhead; the conductor's glue lifted from its source."""
from __future__ import annotations

import ast
import json
import os
import random
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import tool_work_down as T  # noqa: E402
from conductor import Graph, Sequencer  # noqa: E402

COND_PATH = ROOT / "scripts" / "house-conductor.py"
COND = COND_PATH.read_text(encoding="utf-8")
N = 259                                      # every v2 desk film: 10.8 s at 24 a second


def _row(role="loop", **kw):
    return dict({"file": "x.mp4", "role": role, "start": "down", "end": "down", "element": True, "scheduled": False}, **kw)


DESK = {                                     # the shape of crissa-desk-v2's record (inventory.json), films only
    "v2-listen-screen": _row(idle=True), "v2-listen-door": _row(),
    "v2-work-a": _row(), "v2-work-b": _row(), "v2-work-c": _row(), "v2-work-down": _row(),
    "v2-fl-head-tilt": _row("flourish", speech=True), "v2-fl-stretch": _row("flourish"),
}
POOLS = {"v2-listen": ["v2-listen-screen", "v2-listen-door", "v2-fl-head-tilt"],
         "v2-work": ["v2-work-a", "v2-work-b", "v2-work-c", "v2-fl-stretch", "v2-work-down"]}
WORKS = {"v2-work-a", "v2-work-b", "v2-work-c", "v2-work-down"}
ANCHORS = ("clip-v2-listen-screen",)          # flashhead.json `loops`: the drawn head's start stills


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
        return [0] * N if key in DESK else None


class PH:
    """The Playhead's surface the state uses: key, i, i_at, _cam, _arm_cam (the 0.5 s fade), lib, seq, mouth."""

    def __init__(self, seq, clock, key="v2-listen-screen"):
        self.seq, self.clock, self.lib, self.mouth = seq, clock, Lib(), Mouth()
        self.key, self.i, self.i_at, self._cam = "", 0, clock(), None
        self.play(key)

    def _arm_cam(self, to_key, *, kind):
        self._cam = {"kind": kind, "to": to_key, "t0": self.clock(), "dur": 0.5}

    def play(self, key):
        self.key, self.i, self.i_at = key, 0, self.clock()
        self.seq.entered(key, at=self.clock())

    def cam_done(self):                       # what _cam_paint does once the fade's time is up
        to, self._cam = self._cam["to"], None
        self.play(to)

    def seam(self):                           # what _advance does at a loop's wrap: an insert gets first refusal
        cued = self.seq.take_cue(self.clock())
        if cued:
            self.play(cued)


def _world(clips=None, pools=None, roles=None, listen="v2-listen-screen", conversation=True):
    g = Graph(dict(clips or DESK), dict(POOLS if pools is None else pools))
    g.roles = dict(roles or {})
    g.listen_loop = listen
    seq = Sequencer(g, rng=random.Random(3))
    seq.private = False
    seq.conversation = conversation
    clock = Clock()
    ph = PH(seq, clock)
    notes = []
    tw = T.ToolWork(clock=clock, rng=random.Random(5), note=lambda what, why: notes.append(why))
    return tw, ph, clock, notes


def _go_down(tw, ph, clock):
    tw.ask_down("tool call", "display")
    tw.tick(ph, anchors=ANCHORS)              # off the air from now ...
    clock.t += 0.31
    tw.tick(ph, anchors=ANCHORS)              # ... for the settle: the fade down is armed
    assert ph._cam and ph._cam["to"] in WORKS, tw.status()
    clock.t += 0.5
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    return ph.key


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_TOOL_WORK_SETTLE_S", "HOUSE_TOOL_WORK_MAX_S", "HOUSE_TOOL_WORK_PLAY_ON_S", "HOUSE_TOOL_WORK_PLATE"):
        monkeypatch.delenv(k, raising=False)


# ---- the tool call moves a desk library to its working film ------------------------------------------------------------
def test_a_tool_call_fades_a_desk_library_to_a_working_film_after_the_settle():
    tw, ph, clock, _ = _world()
    tw.ask_down("tool call", "display")
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam is None                    # not before she has been off the air SETTLE_S
    clock.t += 0.31
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam["kind"] == "fade" and ph._cam["dur"] == 0.5 and ph._cam["to"] in WORKS
    film = ph._cam["to"]
    clock.t += 0.5
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key == film and tw.film == film and tw.holds(ph)
    assert ph.seq.now == film and ph.seq.queued() == []      # taken through insert + take_cue: no row left behind


def test_she_stays_on_it_through_the_seam_while_the_round_runs():
    tw, ph, clock, _ = _world()
    film = _go_down(tw, ph, clock)
    ph.seam()                                 # nothing queued: the conductor's _advance asks holds() next
    assert tw.holds(ph) and ph.key == film


def test_never_the_same_working_film_twice_running():
    tw, ph, clock, _ = _world()
    seen = []
    for _ in range(6):
        seen.append(_go_down(tw, ph, clock))
        tw.ask_up(ph, "answer", ANCHORS)
        clock.t += 0.5
        ph.cam_done()
        clock.t += 0.01
        tw.tick(ph, anchors=ANCHORS)
        assert tw.film is None and ph.key == "v2-listen-screen"
    assert all(a != b for a, b in zip(seen, seen[1:])), seen


def test_the_library_names_its_heads_down_film_first():
    tw, ph, clock, _ = _world(roles={"tool_heads_down": "v2-work-down", "tool_work": "v2-work-a"})
    assert _go_down(tw, ph, clock) == "v2-work-down"


def test_a_library_with_only_the_tool_work_role_wears_it():
    tw, ph, clock, _ = _world(pools={"v2-listen": POOLS["v2-listen"]}, roles={"tool_work": "v2-work-a"})
    assert _go_down(tw, ph, clock) == "v2-work-a"


def test_a_library_with_no_working_film_does_nothing():
    clips = {k: v for k, v in DESK.items() if k not in WORKS}
    tw, ph, clock, notes = _world(clips=clips, pools={"v2-listen": POOLS["v2-listen"]})
    tw.ask_down("tool call", "display")
    tw.tick(ph, anchors=ANCHORS)
    clock.t += 1.0
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam is None and ph.key == "v2-listen-screen" and not tw.want and tw.film is None
    assert ph.seq.queued() == [] and "no working film" in notes[-1]


def test_she_never_goes_down_while_her_mouth_is_on_the_air():
    tw, ph, clock, _ = _world()
    tw.ask_down("tool call", "display")
    ph.mouth.on = True                        # her lead-in on the air
    for _ in range(5):
        clock.t += 0.5
        tw.tick(ph, anchors=ANCHORS)
    assert ph._cam is None
    ph.mouth.on = False
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam is None                    # off the air only now: the settle counts from here
    clock.t += 0.31
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam and ph._cam["to"] in WORKS


def test_the_fade_down_waits_for_a_decoded_film_and_takes_only_a_warm_one():
    tw, ph, clock, _ = _world()
    warm = set()
    tw.ask_down("tool call", "display")
    for _ in range(3):
        clock.t += 0.5
        tw.tick(ph, anchors=ANCHORS, ready=lambda k: k in warm)
    assert ph._cam is None and tw.want                       # nothing decoded yet: the render thread never decodes one
    warm.add("v2-work-c")
    tw.tick(ph, anchors=ANCHORS, ready=lambda k: k in warm)
    assert ph._cam["to"] == "v2-work-c"


def test_a_line_the_player_is_about_to_say_counts_as_on_the_air():
    tw, ph, clock, _ = _world()
    tw.ask_down("tool call", "display")
    for _ in range(4):
        clock.t += 0.5
        tw.tick(ph, busy=True, anchors=ANCHORS)
    assert ph._cam is None


def test_a_flourish_on_the_glass_plays_to_its_end_first():
    tw, ph, clock, _ = _world()
    ph.play("v2-fl-head-tilt")
    tw.ask_down("tool call", "display")
    for _ in range(3):
        clock.t += 0.5
        tw.tick(ph, anchors=ANCHORS)
    assert ph._cam is None and ph.key == "v2-fl-head-tilt"


# ---- the return lands on the plate and the loop clock names it -------------------------------------------------------------
def test_the_answer_fades_her_up_to_the_plate_and_the_clock_names_the_landing():
    tw, ph, clock, _ = _world()
    _go_down(tw, ph, clock)
    ph.i, ph.i_at = 60, clock()               # mid-film, heads down
    tw.ask_up(ph, "answer", ANCHORS)
    assert ph._cam == {"kind": "fade", "to": "v2-listen-screen", "t0": clock.t, "dur": 0.5}
    c = tw.clock_for(ph, ph.lib.frames, ANCHORS)
    assert c == {"key": "v2-listen-screen", "frame": 0, "at": round(clock.t + 0.5, 4), "fps": 24.0, "frames": N}
    clock.t += 0.5
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key == "v2-listen-screen" and ph.i == 0 and tw.land is None and tw.film is None
    assert tw.clock_for(ph, ph.lib.frames, ANCHORS) is None      # landed: the glass's own clock is the truth


def test_the_plate_is_the_loop_with_start_stills_not_the_loop_she_left():
    tw, ph, clock, _ = _world()
    ph.play("v2-listen-door")                 # the conversation's core turn had her on the door glance
    _go_down(tw, ph, clock)
    tw.ask_up(ph, "answer", ANCHORS)
    assert tw.land["key"] == "v2-listen-screen"


def test_a_dialled_plate_wins_and_with_no_record_she_returns_to_the_loop_she_left(monkeypatch):
    tw, ph, clock, _ = _world(listen=None)
    ph.play("v2-listen-door")
    _go_down(tw, ph, clock)
    tw.ask_up(ph, "answer", ())
    assert tw.land["key"] == "v2-listen-door"
    tw, ph, clock, _ = _world(listen=None)
    monkeypatch.setenv("HOUSE_TOOL_WORK_PLATE", "v2-listen-screen")
    ph.play("v2-listen-door")
    _go_down(tw, ph, clock)
    tw.ask_up(ph, "answer", ())
    assert tw.land["key"] == "v2-listen-screen"


def test_near_the_films_end_she_plays_on_to_the_plate_at_the_seam():
    tw, ph, clock, _ = _world()
    _go_down(tw, ph, clock)
    ph.i, ph.i_at = N - 12, clock()           # half a second before the film's own plate
    tw.ask_up(ph, "answer", ANCHORS)
    assert ph._cam is None and tw.land["how"] == "seam"
    assert tw.clock_for(ph, ph.lib.frames, ANCHORS)["at"] == round(clock.t + 12 / 24.0, 4)
    assert not tw.holds(ph)                   # the seam is free to take the plate
    clock.t += 0.5
    ph.seam()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key == "v2-listen-screen" and tw.land is None


def test_asked_up_during_the_fade_down_it_finishes_then_fades_up():
    tw, ph, clock, _ = _world()
    tw.ask_down("tool call", "display")
    tw.tick(ph, anchors=ANCHORS)
    clock.t += 0.31
    tw.tick(ph, anchors=ANCHORS)
    t_down = ph._cam["t0"]
    clock.t += 0.2
    c = tw.clock_for(ph, ph.lib.frames, ANCHORS)              # the answer's first line reads the clock mid-fade
    assert tw.land["how"] == "after_down" and c["at"] == round(t_down + 1.0, 4) and c["key"] == "v2-listen-screen"
    clock.t += 0.3
    ph.cam_done()                                             # down lands on the working film ...
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam["to"] == "v2-listen-screen"                # ... and the fade up starts at once
    clock.t += 0.5
    ph.cam_done()
    tw.tick(ph, anchors=ANCHORS)
    assert ph.key == "v2-listen-screen" and tw.film is None


def test_a_lines_clock_read_while_she_is_down_brings_her_up_first():
    tw, ph, clock, _ = _world()
    _go_down(tw, ph, clock)
    ph.i = 100
    c = tw.clock_for(ph, ph.lib.frames, ANCHORS)
    assert c["key"] == "v2-listen-screen" and c["frame"] == 0 and ph._cam["to"] == "v2-listen-screen"


def test_her_mouth_on_the_air_over_the_working_film_brings_her_up():
    tw, ph, clock, _ = _world()
    _go_down(tw, ph, clock)
    ph.i = 100
    ph.mouth.on = True                        # a line with no clock (tiles): she never speaks from the working film
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam["to"] == "v2-listen-screen" and tw.land["why"] == "on air"


def test_no_answer_in_max_s_lets_go(monkeypatch):
    monkeypatch.setenv("HOUSE_TOOL_WORK_MAX_S", "5")
    tw, ph, clock, _ = _world()
    _go_down(tw, ph, clock)
    ph.i = 100
    clock.t += 5.0
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam["to"] == "v2-listen-screen" and "no answer" in tw.land["why"]


# ---- a cut-in during the working film returns her cleanly ----------------------------------------------------------------
def test_a_cut_in_during_the_working_film_lands_her_on_the_plate_and_she_stays_up():
    tw, ph, clock, _ = _world()
    _go_down(tw, ph, clock)
    ph.i = 140
    tw.ask_up(ph, "he speaks", ANCHORS)       # "Crissa, stop": the bridge hears him, or the wake route asks
    assert ph._cam["to"] == "v2-listen-screen"
    clock.t += 0.5
    ph.cam_done()
    for _ in range(4):                        # the ask is answered: she does not go down again on her own
        clock.t += 0.5
        tw.tick(ph, anchors=ANCHORS)
    assert ph.key == "v2-listen-screen" and ph._cam is None and not tw.want and tw.film is None and tw.land is None
    assert ph.seq.queued() == []


def test_anything_else_that_moves_her_and_she_stands_aside():
    tw, ph, clock, notes = _world()
    _go_down(tw, ph, clock)
    ph.play("v2-listen-door")                 # a queued cue at the seam, the Composer, a wake's own move
    tw.tick(ph, anchors=ANCHORS)
    assert tw.film is None and tw.land is None and "stood aside" in notes[-1]


def test_up_before_she_went_down_cancels_the_ask():
    tw, ph, clock, _ = _world()
    tw.ask_down("tool call", "display")
    tw.ask_up(ph, "answer", ANCHORS)
    clock.t += 1.0
    tw.tick(ph, anchors=ANCHORS)
    assert ph._cam is None and not tw.want and tw.film is None


# ---- the switch off = today ----------------------------------------------------------------------------------------------
def test_the_switch_reads_off_unless_set():
    assert T.on({}) is False and T.on({"HOUSE_TOOL_WORK_DOWN": "0"}) is False and T.on({"HOUSE_TOOL_WORK_DOWN": "1"}) is True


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


def _clock_ns(ph, tw=None, pose=Path("/nowhere")):
    return {"os": os, "json": json, "STATE": {"playhead": ph}, "POSE_DIR": pose, "_TOOL_WORK_ANCHORS": {"mtime": None, "loops": ()},
            "tool_work_down": types.SimpleNamespace(STATE=tw)}


def _base_source() -> str | None:
    r = subprocess.run(["git", "-C", str(ROOT), "show", "1c37f193a:scripts/house-conductor.py"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def test_off_the_loop_clock_is_todays_byte_for_byte(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    monkeypatch.delenv("HOUSE_TOOL_WORK_DOWN", raising=False)
    tw, ph, clock, _ = _world()
    _go_down(tw, ph, clock)                    # even with a working film on the glass and a state that would say otherwise
    ph.i, ph.i_at = 77, 1234.5
    now = _lift({"_flashhead_loop_clock", "_tool_work_anchors"}, _clock_ns(ph, tw))["_flashhead_loop_clock"]()
    assert now == {"loop": {"key": ph.key, "frame": 77, "at": 1234.5, "fps": 24.0, "frames": N}}
    base = _base_source()
    if base is not None:                      # the build's base commit is in this checkout: the same answer as before
        was = _lift({"_flashhead_loop_clock"}, _clock_ns(ph, tw), base)["_flashhead_loop_clock"]()
        assert now == was
    assert tw.film is not None and tw.land is None             # and reading it moved nothing


def test_on_the_loop_clock_names_the_landing_and_brings_her_up(monkeypatch, tmp_path):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    (tmp_path / "flashhead.json").write_text(json.dumps({"loops": list(ANCHORS)}))
    tw, ph, clock, _ = _world()
    ph.play("v2-listen-door")
    _go_down(tw, ph, clock)
    ph.i = 90
    tw.clock = time.time                      # the lifted clock reads real time through the state
    got = _lift({"_flashhead_loop_clock", "_tool_work_anchors"}, _clock_ns(ph, tw, tmp_path))["_flashhead_loop_clock"]()
    assert got["loop"]["key"] == "v2-listen-screen" and got["loop"]["frame"] == 0 and got["loop"]["frames"] == N
    assert ph._cam["to"] == "v2-listen-screen"


def test_on_a_broken_state_the_clock_falls_back_to_the_glass(monkeypatch):
    monkeypatch.setenv("HOUSE_FLASHHEAD_LOOP_ANCHORS", "1")
    monkeypatch.setenv("HOUSE_TOOL_WORK_DOWN", "1")
    tw, ph, clock, _ = _world()
    ph.i, ph.i_at = 5, 99.0
    got = _lift({"_flashhead_loop_clock", "_tool_work_anchors"}, _clock_ns(ph, None))["_flashhead_loop_clock"]()
    assert got == {"loop": {"key": "v2-listen-screen", "frame": 5, "at": 99.0, "fps": 24.0, "frames": N}}


def test_off_every_hook_in_the_player_is_behind_the_switch():
    """The player's code with the switch off: the route answers as an unknown page, the render pass, the seam, the wake
    and the announce run exactly today's lines (each new line sits under `if TOOL_WORK_DOWN`)."""
    assert "TOOL_WORK_DOWN = tool_work_down.on()" in COND
    assert COND.count("tool_work_down.STATE.") == 4            # tick, holds, the route's state, the clock
    assert '                threading.Thread(target=_tool_work_warm, args=(ph,), name="tool-work-warm", daemon=True).start()' in COND
    # (12-14) c906a2528 gated the tick on "not from the hug-knees pose" (the move to the desk first). The desk path is the old one: with no knees rule on the
    # sequencer the default lambda answers False, so the condition is TOOL_WORK_DOWN alone, byte for byte in effect.
    import re
    assert re.search(r'                if TOOL_WORK_DOWN( and not getattr\(self\.seq, "knees_in_pose", lambda _k: False\)\(self\.key\))?:[^\n]*\n'
                     r'                    try:\n                        tool_work_down\.STATE\.tick\(', COND)
    assert "            if TOOL_WORK_DOWN and tool_work_down.STATE.holds(self):\n                return" in COND
    assert ('        if head == "/v1/tool-work":\n' in COND and
            '            if not TOOL_WORK_DOWN:\n                return self._json(404, {"ok": False, "error": "not found"})' in COND)
    assert '            if TOOL_WORK_DOWN:\n                _tool_work_up("wake")' in COND
    assert '            if TOOL_WORK_DOWN and str(body.get("state") or "scheduled") == "scheduled":\n                _tool_work_up("announce")' in COND
    assert COND.count('if head == "/v1/tool-work":') == 1
    assert "    if not TOOL_WORK_DOWN:\n        return None\n    ph = STATE.get(\"playhead\")" in COND     # _tool_work_up


_JOB_END = "7f90be45a"          # (12-14) the job's own player commit: the guard reads the job's span, not every later build-29 edit of a player line


def test_off_the_player_diff_only_adds_lines():
    """Nothing of today's player was rewritten by this job: against the build's base every change up to the job's commit is an added line."""
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--numstat", "1c37f193a", _JOB_END, "--", "scripts/house-conductor.py"],
                       capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        pytest.skip("the base commit is not in this checkout")
    added, removed, _ = r.stdout.split("\t", 2)
    assert int(removed) == 0 and int(added) > 50, r.stdout


def test_the_jobs_added_lines_are_still_there():
    """(the law: a later change may not drop an earlier fix) every substantive line the job added is still in the player today (stripped)."""
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "1c37f193a", _JOB_END, "--", "scripts/house-conductor.py"], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        pytest.skip("the base commit is not in this checkout")
    added = [l[1:].strip() for l in r.stdout.split("\n") if l.startswith("+") and not l.startswith("+++") and len(l.strip()) > 8]
    here = {x.strip() for x in (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8").split("\n")}
    reworded = {
        'if op in ("down", "up"):',        # b986e1291 (build 26, the hold op) widened the tuple to ("down", "up", "hold", "release"), with its own tests
        'ready=lambda k: k in getattr(self.lib, "_frames", {}))',  # build 31 (12-29, HOUSE_POSE_FOLLOWS_GLOBE) added home= and warm= kwargs to the same tick() call
    }
    missing = [a for a in added if a not in here and a not in reworded]
    assert not missing, missing[:5]


def test_the_route_and_the_wake_up_are_lifted_and_answer_off():
    ns = _lift({"_tool_work_up"}, {"TOOL_WORK_DOWN": False, "STATE": {}})
    assert ns["_tool_work_up"]("wake") is None
