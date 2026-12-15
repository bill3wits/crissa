"""(pp) UP ON "HEY.", ONE FULL LISTEN PASS, DOWN BY THE ANCHOR (build 26, 2026-12-05, lib/work_return_beat.py; 95's ruling as
refined by his words 14:1x, both in the module).

THE 13:59:27 REPLAY, from his logs (bridge.log 95328-95352; player.log after "vocative: heads up: v2-listen-screen (queued
for the seam)"): camped on v2-work-down since the session before ended (13:58:35); the wake 13:59:27.0 queued her listen
loop for the seam; her held notice "I'm not sure that was you. Say it again?" was on the air t0 1796497169.001 to its
sound end 1796497172.121 over v2-work-down frames 53-147 (so frame 0 of that pass was at 169.001 - 53/24); the drawn
line's tail would run to the service's line_end 1796497174.601; the bridge's session (its hear flag) stayed open until
session_end 13:59:52 (1796497192).
THE 13:57:35 "HEY." (bridge.log 95269-95274, player.log 78281-78289): the wake at 1796497055.08 on v2-work-a; "Hey." drawn
t0 1796497056.506 to 1796497057.386 over v2-work-a f102-122.

Model-free: the real lib/conductor Graph and Sequencer under the stand-in playhead of test_tool_work_down_20261129; the
player's own lines (R2's block and the beat's, the helpers _work_beat_*) LIFTED FROM ITS SOURCE and run here.
"""
from __future__ import annotations

import ast
import importlib.util
import random
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import tool_work_down  # noqa: E402
import typed_up  # noqa: E402
import work_return_beat  # noqa: E402
from conductor import Graph, Sequencer, wraps_before_fidget  # noqa: E402

_spec = importlib.util.spec_from_file_location("twd_harness_pp", ROOT / "tests" / "test_tool_work_down_20261129.py")
TW = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(TW)

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
FPS = 24
N = TW.N
WAKE = 1796497167.0
T0 = 1796497169.001            # her sound's start (the drawn piece's t0)
SOUND_END = 1796497172.121     # the piece's own end = her sound's end
TAIL_END = 1796497174.601      # the service's line_end: her drawn tail's last picture
SESSION_END = 1796497192.0     # 13:59:52


def _func(name: str) -> str | None:
    tree = ast.parse(COND)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(COND, node)
    return None


def _wake_lines() -> str:
    """The /v1/vocative handler's (pp) lines, as the player runs them (seq, ph, rec in scope)."""
    a = COND.index("                if work_return_beat.on() and not IS_BENCH:\n                    # (pp) UP ON HEY")
    b = COND.index('rec["heads_up"] = "up now (pp)"', a)
    b = COND.index("\n", b)
    return textwrap.dedent(COND[a:b])


def _render_lines() -> str:
    """The render block from R2's lines to just before the flag-fall line, as the player runs them (self = the playhead)."""
    a = COND.index("            # R2 (build 26, lib/typed_up)")
    a = COND.rindex("            was = self.seq.conversation\n", 0, a)
    b = COND.index("            if was and not self.seq.conversation:", a)
    b = COND.index("self.seq.wraps = max(", b)
    b = COND.index("\n", b)
    return textwrap.dedent(COND[a:b])


HEY_WAKE = 1796497055.08
HEY_T0 = 1796497056.506
HEY_END = 1796497057.386
PASS = N / FPS                 # 10.79 s, every desk loop


class Slot:
    """The drawn head's surface the floor reads: in_tail / tail_dissolving (fault nn)."""
    is_flashhead = True

    def __init__(self, tails):
        self.tails = tails       # [(sound_end, tail_end)]

    def in_tail(self, t):
        return any(a <= t < b for a, b in self.tails)

    def tail_dissolving(self, t):
        return False


class World:
    def __init__(self, monkeypatch, *, wake, lines, start_key, start_i, session=None, tails=(), his_speech=None):
        import conductor
        monkeypatch.setattr(conductor, "CONV_HOLD", True)
        monkeypatch.setenv("CRISSA_CORE_ROTATE", "1")
        g = Graph(dict(TW.DESK), dict(TW.POOLS))
        g.roles = {}
        g.listen_loop = "v2-listen-screen"
        seq = Sequencer(g, rng=random.Random(5))
        seq.private = False
        seq.conversation = False
        self.clock = TW.Clock((wake if wake is not None else lines[0][0] - 4.0) - 0.01)
        self.ph = TW.PH(seq, self.clock, key=start_key)
        self.ph.mouth.force = None
        self.ph.i = start_i
        self.seq = seq
        self.wake_t = wake
        self.lines = list(lines)
        self.session = session                  # (open, close) of the bridge's flag, or None
        self.actions = []
        self.his_speech = his_speech or (lambda t: False)
        self.up = typed_up.TypedUp(clock=self.clock)
        self.floor = work_return_beat.Floor(clock=self.clock, ear=lambda: self.his_speech(self.clock()))
        monkeypatch.setattr(tool_work_down, "STATE", tool_work_down.ToolWork(clock=self.clock))
        self.ns = {"time": type("T", (), {"time": staticmethod(self.clock)}), "typed_up": typed_up,
                   "_TYPED_UP": self.up, "work_return_beat": work_return_beat, "_WORK_BEAT": self.floor,
                   "tool_work_down": tool_work_down, "IS_BENCH": False, "_W2L_LIVE": Slot(list(tails)),
                   "CLIP_FPS": float(FPS), "house_in_conversation": self.conv,
                   "wraps_before_fidget": wraps_before_fidget,
                   "CONV_HOLD_ON_LOAD": False, "load_holds_conversation": lambda: False,   # (fold4) the conversation hold on a load is a global of the render block now; this test runs it off
                   "action": lambda kind, what, who="": self.actions.append(what)}
        for f in ("_work_beat_other_hold", "_work_rise", "_work_beat_lift", "_work_beat_tail"):
            src = _func(f)
            if src:
                exec(src, self.ns)
        self.render = compile(_render_lines(), "<player lines>", "exec")
        self.wake_code = compile(_wake_lines(), "<player wake lines>", "exec") if "UP ON HEY" in COND else None
        self.trace = []           # (t, key, i, flag)

    def conv(self):
        t = self.clock()
        return bool(self.session and self.session[0] <= t < self.session[1])

    def wake(self):
        """The player's /v1/vocative on a library with no close-up: the heads-up queued for the seam, then the (pp) lines."""
        seq, ph = self.seq, self.ph
        rec = seq.cue_vocative_from_work(self.clock())
        if rec.get("listen_now"):
            seq.insert(str(rec["listen_now"]), self.clock(), ttl=0, front=True, by="vocative")
            rec["heads_up"] = "queued for the seam"
            if self.wake_code is not None:
                exec(self.wake_code, dict(self.ns, seq=seq, ph=ph, rec=rec))

    def frame(self):
        t = self.clock()
        on_air = any(a <= t < b for a, b in self.lines)
        self.ph.mouth.on = on_air
        loc = dict(self.ns, self=self.ph, on_air=on_air)
        exec(self.render, loc)
        self.seq.hold_flourishes = on_air
        self.trace.append((t, self.ph.key, self.ph.i, self.seq.conversation))
        # the playhead's _advance, as the player runs it at a loop's wrap
        self.clock.t += 1.0 / FPS
        cam = self.ph._cam
        if cam and self.clock.t >= cam["t0"] + cam["dur"]:
            self.ph.cam_done()
            return
        self.ph.i += 1
        if self.ph.i >= N:
            self.ph.i = 0
            self.seq.wrapped()
            cued = self.seq.take_cue(self.clock())
            if cued:
                self.ph.play(cued)
                return
            if self.seq.due():
                nxt = self.seq.next_key()
                if nxt and nxt != self.ph.key:
                    self.ph.play(nxt)

    def run(self, until):
        if self.wake_t is not None and not getattr(self, "_woke", False):
            self._woke = True
            self.frame()
            self.wake()
        while self.clock() < until:
            self.frame()
        return self

    # -- readings -------------------------------------------------------------------------------------------------
    def key_at(self, t):
        best = None
        for row in self.trace:
            if row[0] <= t:
                best = row
        return best[1]

    def arrival(self):
        """The first frame on a listen loop: its time."""
        return next(r[0] for r in self.trace if r[1] not in TW.WORKS)

    def first_work_after(self, t):
        """The first frame at or after `t` on a work loop, with the frame before it: (t, key, i, prev_key, prev_i)."""
        prev = None
        for row in self.trace:
            if row[0] >= t and row[1] in TW.WORKS and prev is not None and prev[1] not in TW.WORKS:
                return row[0], row[1], row[2], prev[1], prev[2]
            prev = row
        return None


def hey(monkeypatch, **kw):
    """13:57:35: on v2-work-a with "Hey." over f102-122; no turn after it (the floor alone)."""
    return World(monkeypatch, wake=HEY_WAKE, lines=[(HEY_T0, HEY_END)], start_key="v2-work-a",
                 start_i=int(round(102 - (HEY_T0 - HEY_WAKE) * FPS)), **kw)


def notice(monkeypatch, **kw):
    """13:59:27: on v2-work-down, the held notice over f53-147."""
    return World(monkeypatch, wake=WAKE, lines=[(T0, SOUND_END)] + list(kw.pop("more", ())), start_key="v2-work-down",
                 start_i=int(round((WAKE - (T0 - 53 / FPS)) * FPS)), **kw)


def _floor_on(monkeypatch):
    monkeypatch.setenv("HOUSE_WORK_RETURN_FLOOR", "1")


def test_today_hey_is_said_bowed_on_v2_work_a_and_the_notice_on_v2_work_down(monkeypatch):
    """Switch off (today): the heads-up waits for the work loop's seam; both lines are drawn over the bowed film."""
    w = hey(monkeypatch).run(HEY_END + 1)
    assert {w.key_at(t) for t in (HEY_T0 + 0.05, HEY_END - 0.05)} == {"v2-work-a"}
    w2 = notice(monkeypatch).run(SOUND_END + 1)
    assert {w2.key_at(t) for t in (T0 + 0.1, SOUND_END - 0.05, SOUND_END + 0.05)} == {"v2-work-down"}


def test_on_the_wake_brings_her_up_before_hey_is_heard(monkeypatch):
    _floor_on(monkeypatch)
    w = hey(monkeypatch).run(HEY_END + 1)
    assert w.arrival() <= HEY_WAKE + 0.6 < HEY_T0                 # the 0.5 s fade from the wake, 1.4 s before "Hey."
    assert all(w.key_at(t) not in TW.WORKS for t in (HEY_T0 + 0.05, HEY_END - 0.05, HEY_END + 0.5))
    assert any("fade up on air" in a for a in w.actions)


def test_on_hey_holds_one_full_pass_then_down_at_the_anchor(monkeypatch):
    _floor_on(monkeypatch)
    w = hey(monkeypatch).run(HEY_WAKE + 30)
    up = w.arrival()
    assert all(w.key_at(up + dt) not in TW.WORKS for dt in (1, 5, 10.5))
    t, key, i, prev_key, prev_i = w.first_work_after(up)
    assert i == 0 and prev_i == N - 1                               # the listen loop ran out to its anchor
    assert abs(t - (up + PASS)) < 0.1                               # exactly one full pass after her arrival


def test_on_the_held_notice_gets_the_same_floor(monkeypatch):
    _floor_on(monkeypatch)
    w = notice(monkeypatch).run(WAKE + 30)
    up = w.arrival()
    assert w.key_at(T0 + 0.1) not in TW.WORKS and w.key_at(SOUND_END + 0.05) not in TW.WORKS
    t, key, i, prev_key, prev_i = w.first_work_after(up)
    assert abs(t - (up + PASS)) < 0.1 and i == 0 and prev_i == N - 1


def test_with_her_drawn_tail_the_tail_and_the_floor_overlap(monkeypatch):
    """(nn) on: the notice's tail (to 13:59:34.60) ends inside the floor (to arrival + 10.79): down at that same seam."""
    _floor_on(monkeypatch)
    w = notice(monkeypatch, tails=[(SOUND_END, TAIL_END)]).run(WAKE + 30)
    up = w.arrival()
    assert TAIL_END < up + PASS
    t, key, i, prev_key, prev_i = w.first_work_after(up)
    assert abs(t - (up + PASS)) < 0.1 and i == 0


def test_a_tail_past_the_floor_keeps_her_up_to_the_seam_after_it(monkeypatch):
    _floor_on(monkeypatch)
    long_tail = (SOUND_END, WAKE + 12.0)                             # past arrival + 10.79
    w = notice(monkeypatch, tails=[long_tail]).run(WAKE + 40)
    up = w.arrival()
    t, key, i, prev_key, prev_i = w.first_work_after(up)
    assert abs(t - (up + 2 * PASS)) < 0.1 and i == 0


def test_a_closing_line_when_she_was_up_long_ago_goes_down_at_the_next_seam_never_in_the_line(monkeypatch):
    """"You're welcome." (1.28 s) while she has been on her listen loop for passes: the floor is met; down at the next
    anchor after her line (and its tail), never inside it."""
    _floor_on(monkeypatch)
    t0 = WAKE + 4.0
    w = World(monkeypatch, wake=None, lines=[(t0, t0 + 1.28)], start_key="v2-listen-screen", start_i=200,
              tails=[(t0 + 1.28, t0 + 1.28 + 3.20)])
    w.floor.up_since = None
    w.run(t0 + 25)
    t, key, i, prev_key, prev_i = w.first_work_after(t0)
    assert t >= t0 + 1.28 + 3.20 and i == 0 and prev_i == N - 1


def test_a_next_line_inside_the_floor_keeps_her_up_no_move(monkeypatch):
    _floor_on(monkeypatch)
    w = hey(monkeypatch).run(HEY_WAKE + 0.01)
    up_guess = HEY_WAKE + 0.5
    nxt = (up_guess + 9.0, up_guess + 13.0)                          # runs past the first seam
    w.lines.append(nxt)
    w.run(HEY_WAKE + 40)
    up = w.arrival()
    assert all(w.key_at(t) not in TW.WORKS for t in (up + PASS + 0.2, nxt[1] - 0.1))
    t, key, i, prev_key, prev_i = w.first_work_after(up)
    assert abs(t - (up + 2 * PASS)) < 0.1 and i == 0


def test_his_speech_inside_the_floor_keeps_her_up_no_move(monkeypatch):
    _floor_on(monkeypatch)
    speaking = (HEY_WAKE + 9.0, HEY_WAKE + 13.0)
    w = hey(monkeypatch, his_speech=lambda t: speaking[0] <= t < speaking[1]).run(HEY_WAKE + 40)
    up = w.arrival()
    assert w.key_at(up + PASS + 0.3) not in TW.WORKS
    t, key, i, prev_key, prev_i = w.first_work_after(up)
    assert abs(t - (up + 2 * PASS)) < 0.1 and i == 0


def test_a_new_turn_keeps_her_up_until_it_closes_then_the_anchor(monkeypatch):
    """As 13:59 ran: the bridge's session stayed open to 13:59:52."""
    _floor_on(monkeypatch)
    w = notice(monkeypatch, session=(WAKE, SESSION_END)).run(SESSION_END + 13)
    up = w.arrival()
    assert all(w.key_at(t) not in TW.WORKS for t in (SOUND_END + 0.05, up + PASS + 0.5, SESSION_END - 0.1))
    t, key, i, prev_key, prev_i = w.first_work_after(up)
    assert t >= SESSION_END and i == 0 and prev_i == N - 1


def test_her_own_last_sound_on_the_ear_does_not_count_as_his_speech(monkeypatch):
    _floor_on(monkeypatch)
    w = notice(monkeypatch, his_speech=lambda t: SOUND_END <= t < SOUND_END + 0.3).run(WAKE + 30)
    t, key, i, prev_key, prev_i = w.first_work_after(w.arrival())
    assert abs(t - (w.arrival() + PASS)) < 0.1


def test_switch_off_is_today(monkeypatch):
    w = notice(monkeypatch).run(WAKE + 30)
    assert not w.actions and w.floor.status()["armed"] is False
    assert all(r[1] == "v2-work-down" for r in w.trace if r[0] <= SOUND_END + 0.05)


def test_lift_off_the_floor_counts_from_the_seam_she_came_up_at(monkeypatch):
    """HOUSE_WORK_RETURN_FLOOR_LIFT=0: the heads-up still waits for the work loop's seam (today), then one full pass."""
    _floor_on(monkeypatch)
    monkeypatch.setenv("HOUSE_WORK_RETURN_FLOOR_LIFT", "0")
    w = hey(monkeypatch).run(HEY_WAKE + 40)
    assert w.key_at(HEY_T0 + 0.05) == "v2-work-a"
    up = w.arrival()
    t, key, i, prev_key, prev_i = w.first_work_after(up)
    assert abs(t - (up + PASS)) < 0.1 and i == 0


def test_a_tool_round_owns_the_move_no_lift(monkeypatch):
    _floor_on(monkeypatch)
    w = notice(monkeypatch)
    tool_work_down.STATE.film = "v2-work-down"
    w.run(SOUND_END + 0.2)
    assert not any("fade up on air" in a for a in w.actions)


def test_the_player_reads_the_switch_in_its_render_block_its_wake_and_off_the_bench():
    assert "if work_return_beat.on() and not IS_BENCH:" in _render_lines()
    assert _render_lines().startswith("was = self.seq.conversation")
    assert "_WORK_BEAT.arm()" in _wake_lines()
    assert not work_return_beat.on({}) and work_return_beat.on({"HOUSE_WORK_RETURN_FLOOR": "1"})


def test_the_ear_url_resolves_from_the_ports_table_with_the_env_absent(monkeypatch):
    # the foreman's return 12-05: on his Wall the ear watch worked only because CRISSA_PORT_STT is in the
    # player's env; with it (and the override) ABSENT the module's own fallback must still find the ear
    for k in ("CRISSA_PORT_STT", "HOUSE_WORK_RETURN_FLOOR_EAR_URL"):
        monkeypatch.delenv(k, raising=False)
    for u in (work_return_beat.ear_url(), work_return_beat.ear_url({})):
        assert u.startswith("http://") and u.endswith("/health"), u


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_WORK_RETURN_FLOOR", "HOUSE_WORK_RETURN_FLOOR_LIFT", "HOUSE_TYPED_UP", "HOUSE_TYPED_UP_GRACE_S"):
        monkeypatch.delenv(k, raising=False)
