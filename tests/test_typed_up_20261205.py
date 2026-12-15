"""R2, SHE COMES UP FOR A TYPED REPLY (build 26, 2026-12-05, lib/typed_up.py; 95's ruling, his words in the module).

What his player log showed 12-05 07:4x: a typed 'hi' with Listening paused, she camped on v2-work-down: "mouth on
v2-work-down while she spoke: 151 passes, painted 104", and the picture snapped back down at the piece's end.

Model-free: the real lib/conductor Graph and Sequencer under the stand-in playhead of test_tool_work_down_20261129; the
player's own R2 glue (_typed_up_ask, _typed_up_fade and the render block's lines) LIFTED FROM ITS SOURCE and run here.
"""
from __future__ import annotations

import ast
import importlib.util
import random
import sys
import textwrap
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import typed_up  # noqa: E402
import work_return_beat  # noqa: E402
from conductor import Graph, Sequencer  # noqa: E402

_spec = importlib.util.spec_from_file_location("twd_harness", ROOT / "tests" / "test_tool_work_down_20261129.py")
TW = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(TW)

COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")
FPS = 24


def _func(name: str) -> str:
    tree = ast.parse(COND)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(COND, node)
    raise AssertionError("no %s in the player" % name)


def _render_lines() -> str:
    """The render block's R2 lines, as the player runs them (self = the playhead)."""
    a = COND.index("            # R2 (build 26, lib/typed_up)")
    b = COND.index("                self.seq.conversation = True", a)
    b = COND.index("\n", b)
    return textwrap.dedent(COND[a:b])


class World:
    def __init__(self, monkeypatch, conversation_open=False):
        monkeypatch.setenv("CRISSA_CORE_ROTATE", "1")
        g = Graph(dict(TW.DESK), dict(TW.POOLS))
        g.roles = {}
        g.listen_loop = "v2-listen-screen"
        seq = Sequencer(g, rng=random.Random(3))
        seq.private = False
        seq.conversation = False
        self.clock = TW.Clock()
        self.ph = TW.PH(seq, self.clock, key="v2-work-down")      # camped heads-down, Listening paused
        self.seq = seq
        self.actions = []
        self.up = typed_up.TypedUp(clock=self.clock)
        self.ns = {"time": type("T", (), {"time": staticmethod(self.clock)}), "typed_up": typed_up,
                   "_TYPED_UP": self.up, "house_in_conversation": lambda: conversation_open,
                   "action": lambda kind, what, who="": self.actions.append(what)}
        exec(_func("_typed_up_ask"), self.ns)
        self.ns["work_return_beat"] = work_return_beat       # (build 29) the lift's filmed rise: off by default = today's fade
        exec(_func("_work_rise"), self.ns)
        exec(_func("_typed_up_fade"), self.ns)
        exec(_func("_typed_up_drop"), self.ns)
        self.render = compile(_render_lines(), "<player R2 lines>", "exec")
        self.on_work_on_air = 0                # passes painted while her voice is on the air over a work loop
        self.fading = 0

    def ask(self):
        return self.ns["_typed_up_ask"](self.ph)

    def frame(self, on_air: bool):
        self.ph.seq.conversation = self.ns["house_in_conversation"]()      # the player's own line just above
        loc = dict(self.ns, self=self.ph, on_air=on_air)
        exec(self.render, loc)
        cam = self.ph._cam
        if on_air and self.ph.key in TW.WORKS:
            if cam and cam.get("to") not in TW.WORKS:
                self.fading += 1               # the 0.5 s dissolve up is under way
            else:
                self.on_work_on_air += 1
        self.clock.t += 1.0 / FPS
        if cam and self.clock.t >= cam["t0"] + cam["dur"]:
            self.ph.cam_done()

    def run(self, secs: float, on_air: bool):
        for _ in range(int(round(secs * FPS))):
            self.frame(on_air)


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    for k in ("HOUSE_TYPED_UP", "HOUSE_TYPED_UP_GRACE_S"):
        monkeypatch.delenv(k, raising=False)


def test_his_log_the_seam_comes_first_she_is_up_before_her_first_word_and_no_pass_lands_on_work_down(monkeypatch):
    w = World(monkeypatch)
    out = w.ask()
    assert out["held"] and out["up"] in ("v2-listen-screen", "v2-listen-door") and out["queued"]
    w.run(1.0, on_air=False)                  # her brain thinks ...
    w.ph.seam()                               # ... her loop reaches its anchor: the listen loop is taken there
    assert w.ph.key not in TW.WORKS and w.ph.i == 0
    w.run(151 / FPS, on_air=True)             # the line of his log
    assert w.on_work_on_air == 0 and w.fading == 0


def test_her_voice_beats_the_seam_a_fade_up_and_still_no_pass_over_work_down(monkeypatch):
    w = World(monkeypatch)
    w.ask()
    w.run(151 / FPS, on_air=True)             # the seam never came before her voice
    assert w.on_work_on_air == 0              # one dissolve (0.5 s) up, then her listen loop
    assert w.fading <= int(0.5 * FPS) + 1 and w.ph.key not in TW.WORKS
    assert any("fade up on air" in a for a in w.actions)


def test_she_stays_up_for_the_grace_then_goes_down_at_the_seam_through_the_anchor(monkeypatch):
    w = World(monkeypatch)
    w.ask()
    w.ph.seam()
    w.run(2.0, on_air=True)
    w.run(3.9, on_air=False)                  # inside the 4 s grace: still up, the listen set
    assert w.seq.conversation is True and w.ph.key not in TW.WORKS
    w.run(0.3, on_air=False)                  # the grace is over: the flag falls
    assert w.seq.conversation is False and not w.up.active()
    k = w.seq.core_turn()                     # at her loop's turn: the work set (the service's own way down)
    assert k in TW.WORKS
    w.ph.play(k)
    assert w.ph.i == 0                        # every hub clip starts on the anchor frame


def test_a_new_ask_inside_the_grace_keeps_her_up(monkeypatch):
    w = World(monkeypatch)
    w.ask()
    w.ph.seam()
    w.run(1.0, on_air=True)
    w.run(3.0, on_air=False)
    w.ask()                                   # he types again
    w.run(3.0, on_air=False)
    assert w.seq.conversation is True


def test_the_grace_dial_is_capped_at_10_s(monkeypatch):
    monkeypatch.setenv("HOUSE_TYPED_UP_GRACE_S", "60")
    assert typed_up.grace_s() == 10.0
    monkeypatch.setenv("HOUSE_TYPED_UP_GRACE_S", "2")
    assert typed_up.grace_s() == 2.0


def test_off_and_an_open_conversation_change_nothing(monkeypatch):
    monkeypatch.setenv("HOUSE_TYPED_UP", "0")
    w = World(monkeypatch)
    assert w.ask()["held"] is False and w.seq.queued() == []
    monkeypatch.delenv("HOUSE_TYPED_UP")
    w2 = World(monkeypatch, conversation_open=True)
    assert w2.ask()["held"] is False and w2.seq.queued() == []


def test_a_text_only_ask_never_brings_her_up():
    """The player calls _typed_up_ask only for a voiced ask (speak is not False)."""
    body = COND.split('text = str(body.get("text") or "").strip()[:2000]', 1)[1]
    body = body[:body.index("if bridge_turn_url() and ask_to_bridge_by(")]
    assert 'if body.get("speak") is not False:\n                _typed_up_ask(ph)' in body


def test_switch_off_reproduces_his_log_151_passes_over_work_down(monkeypatch):
    """The fault as his log printed it: with R2 off the whole line is painted over v2-work-down."""
    monkeypatch.setenv("HOUSE_TYPED_UP", "0")
    w = World(monkeypatch)
    w.ask()
    w.run(151 / FPS, on_air=True)
    assert w.ph.key == "v2-work-down" and w.on_work_on_air == 151


def test_with_a_camp_set_she_is_not_pulled_down_in_the_grace_and_returns_to_her_camp_after(monkeypatch):
    """As his kit runs (config/crissa-mouth.json HOUSE_FLOURISH_CONVERSATION_HOLD=1; the player's R2 lines sit under it)."""
    import conductor
    monkeypatch.setattr(conductor, "CONV_HOLD", True)
    w = World(monkeypatch)
    w.seq.camp = "v2-work-down"                # Listening paused: camped on v2-work-down
    w.ask()
    w.ph.seam()
    assert w.ph.key not in TW.WORKS
    w.run(2.0, on_air=True)
    w.run(3.0, on_air=False)
    assert w.seq.next_key(now=w.clock()) in (None, w.ph.key)     # in the grace: no roll, no camp pull
    w.run(1.5, on_air=False)
    assert w.seq.conversation is False
    assert w.seq.next_key(now=w.clock()) == "v2-work-down"        # at the seam: back to her camp


def test_a_refused_ask_drops_the_hold_at_once_and_takes_back_the_look_up(monkeypatch):
    """95, 12-05: look / busy / a caller outside the list / not connected: no voice will come, so no 45 s hold."""
    w = World(monkeypatch)
    w.ask()
    assert w.seq.queued() and w.up.active()
    w.ns["_typed_up_drop"](w.ph, "refused by her road (200)")
    assert not w.up.active() and w.seq.queued() == []
    w.run(1.0, on_air=False)
    assert w.seq.conversation is False and w.ph.key == "v2-work-down"


def test_a_drop_after_her_voice_came_changes_nothing(monkeypatch):
    w = World(monkeypatch)
    w.ask()
    w.ph.seam()
    w.run(0.5, on_air=True)
    w.ns["_typed_up_drop"](w.ph, "late")
    assert w.up.active()


def test_the_ask_route_drops_the_hold_on_every_refusal():
    body = COND.split('text = str(body.get("text") or "").strip()[:2000]', 1)[1]
    body = body[:body.index("rec = connect_ask(text, who, by, speak=False)")]
    assert body.count("_typed_up_drop(ph,") == 2
