"""12-14 15:53 (his: 'We just got there too fast. She has some delays for tool calls ... She is supposed to chain them together.'): a reply's FIRST piece (a
document job's lead-in, a tool-working callout) was spoken on a card the job's own brain rounds had loaded; the valve returned 'the reply's first piece keeps its
own guards', no pause clip was asked, the pictures ran out 3.4 s in and tiles painted the rest. HOUSE_RELIEF_VALVE_FIRST_PIECE (default 1; 0 = today): on a
MEASURED load (the service's recent chunk rates over the quiet rate) the valve decides for the first piece too. Scripted on house-speak's real wait (the World of
test_relief_valve_20261205): no port, no card, nothing aloud."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "tests")]
import test_relief_valve_20261205 as T  # noqa: E402
from test_relief_valve_20261205 import fresh  # noqa: E402,F401  (the autouse fixture)

hs = T.hs
WALL_KEYS = ("HOUSE_RELIEF_VALVE", "HOUSE_SPEAK_STALL", "HOUSE_STALL", "HOUSE_FLASHHEAD_SIZED", "HOUSE_FLASHHEAD_FIRST_PIECE")


@pytest.fixture(autouse=True)
def wall_settings(fresh, monkeypatch):
    """EVERY test here runs under his Wall's shipped settings (config/crissa-wall-defaults.json: the trigger, the breath clips, the 40 % share, the stall
    land ...), not the code defaults: the first live drill went to the tiles on the trigger road that a code-defaults test never took."""
    env = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())["env"]
    for k, v in env.items():
        if k.startswith(WALL_KEYS):
            monkeypatch.setenv(k, str(v))
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_BUYS_MIN_S", raising=False)
    monkeypatch.delenv("HOUSE_RELIEF_VALVE_FIRST_PIECE", raising=False)


LEAD_IN = "Okay, I'll pull the offering memo and fill the packet from it, one moment while I read it through."      # 97 chars: a job's lead-in
LOADED = (1.67,) * 4


def _world(monkeypatch, recent=LOADED, quiet=0.95, rho=1.67, first=True, switch=None):
    if switch is not None:
        monkeypatch.setenv("HOUSE_RELIEF_VALVE_FIRST_PIECE", switch)
    w = T.World(monkeypatch, rho=rho, quiet=quiet, recent=recent)
    hs._PIECE_TEXT["text"] = LEAD_IN
    if first:
        monkeypatch.setattr(hs, "inreply_why", lambda *a, **k: (False, "no earlier piece of this reply within 1.0 s"))
    return w


def test_a_loaded_card_first_piece_asks_a_pause_clip_and_the_line_lands_after_it(monkeypatch):
    w = _world(monkeypatch)
    w.wait()
    v = hs._LINE["relief_valve"]
    assert v["act"] in ("hold", "clip") and v.get("first_piece") is True and "keeps its own guards" not in str(v.get("why"))
    assert len(w.asks()) == 1                                                      # a stall is asked ...
    assert [c for c in w.calls if c[0] == "stall" and c[1] == "land"]              # ... and left by the land onto the piece's own frame
    assert w.t > w.t0 + 0.5                                                        # the line was released after the pause, not at once


def test_the_pause_is_capped_as_for_a_later_piece(monkeypatch):
    monkeypatch.setenv("HOUSE_RELIEF_VALVE_MAX_S", "2.5")
    w = _world(monkeypatch)
    w.wait()
    hold = hs._LINE["relief_valve"].get("hold_s")
    assert hold is not None and hold <= 2.5 + 1e-6


def test_a_quiet_card_is_todays_path_no_stall(monkeypatch):
    w = _world(monkeypatch, recent=(0.95,) * 4, rho=0.95)
    w.wait()
    assert w.asks() == [] and hs._LINE["relief_valve"].get("first_piece") is None
    assert "keeps its own guards" in str(hs._LINE["relief_valve"].get("why"))


def test_the_switch_off_is_today_even_on_a_loaded_card(monkeypatch):
    w = _world(monkeypatch, switch="0")
    w.wait()
    assert w.asks() == [] and "keeps its own guards" in str(hs._LINE["relief_valve"].get("why"))


def test_a_later_piece_is_untouched_by_the_switch(monkeypatch):
    on = _world(monkeypatch, first=False, switch="1")
    on.wait()
    a = hs._LINE["relief_valve"]
    hs._LINE.clear()
    off = _world(monkeypatch, first=False, switch="0")
    off.wait()
    b = hs._LINE["relief_valve"]
    assert {k: a.get(k) for k in ("act", "at", "how", "hold_s")} == {k: b.get(k) for k in ("act", "at", "how", "hold_s")}


def test_the_pose_answers_no_clip_and_the_line_is_still_released(monkeypatch):
    """In the hug-knees pose the player's own stall decides (the pose loop is the pause): it plays no clip. The valve asks, is told no, and her sound is released."""
    w = _world(monkeypatch)
    real = w.stall

    def pose(body):
        if (body.get("op") or "ask") == "ask":
            w.calls.append(("stall", "ask", json.loads(json.dumps(body)), round(w.t, 3), None))
            return {"ok": True, "played": None, "why": "the pose loop is the pause"}
        return real(body)
    monkeypatch.setattr(hs, "_stall_post", pose)
    out = w.wait()
    assert out >= 0.0 and hs._LINE["drawn_wait_why"]


def test_a_guests_turn_and_the_users_are_the_same_road(monkeypatch):
    """house-speak has no notion of who asked: the valve reads the card only (a typed or voiced turn, a guest or the User, run the same code)."""
    src = (ROOT / "scripts" / "house-speak.py").read_text()
    a = src.index("def _valve_plan(")
    body = src[a:src.index("def _valve_tiles(")]
    assert "guest" not in body.lower() and "is_user" not in body


def test_a_one_piece_callout_gets_the_same_fight(monkeypatch):
    w = _world(monkeypatch)
    hs._PIECE_TEXT["text"] = "One moment, pulling that up for you now."                # a tool-working callout is a one-piece reply
    w.wait()
    v = hs._LINE["relief_valve"]
    assert v.get("first_piece") is True


# ---- THE REPLAY: his 15:53:55 line, through the REAL service functions (no mocked loaded flag) ---------------------------------------------------------------
# The load BEGINS with the line: the line before it was drawn on a quiet card (0.95 s chunks) and ended 10 s earlier; this line's own first chunk took
# 1.90 s, then 1.87, 1.86. The service's valve state for the line (Hub.line_state) is what house-speak reads, polled as the real wait loop polls it.
import base64  # noqa: E402

import numpy as np  # noqa: E402

FS = T.FS
PREV_LINE, THIS_LINE = "r81487-1-p1", "r81487-2-p1"


class _Svc:
    """The service's Hub on a fake clock, a stub drawer that stores each chunk at the cost given, and a prep whose _get is the hub's own /line/state."""

    def __init__(self, monkeypatch, first_cost):
        monkeypatch.setattr(FS, "say", lambda *a, **k: None)
        monkeypatch.setattr(FS, "encode_jpeg", lambda p, q: b"x", raising=False)
        self.clock = T.Clock(1000.0)
        self.hub = FS.Hub(25.0, 28, 448, None, dict(FS.DEFAULTS, queued_ahead=True, relief_valve=True, sized_hold=True, sized_hold_quiet=True,
                                                    first_piece_hold=True, warm_start=False, fast_vae=False), clock=self.clock)   # (12-22) stock quiet times
        self.hub.ready = True
        self.costs = [first_cost, 1.87, 1.86]
        self.drawn_this = 0
        self.t0 = None

    def feed(self, line, seconds, est_s=None):
        a = np.full(int(24000 * seconds), 3000, "<i2")
        body = {"line": line, "unscheduled": True, "sr": 24000, "rows": [[0.0, base64.b64encode(a.tobytes()).decode("ascii")]]}
        if est_s:
            body["est_s"] = est_s
        self.hub.feed(body)

    def draw_one(self, line, cost):
        job = self.hub.next_job()
        assert job is not None and job.get("line") == line, job
        self.clock.t += cost
        self.hub.store(line, job["ci"], [b"x"] * 28, cost, sound=job.get("sound"))

    def prep(self):
        hub = self.hub
        ns = types_ns(self, hub)
        return ns


def types_ns(svc, hub):
    import types
    ns = types.SimpleNamespace(line=THIS_LINE, refused="", retry=lambda: False, declined="", full_chunks=None, recue=lambda body: {"ok": True, "recuable": True})
    ns._get = lambda path: hub.line_state(THIS_LINE)
    posts = svc.posts = []

    def post(path, body):
        posts.append((path, dict(body)))
        if path == "/line/valve" and "ahead_s" in body:
            hub.valve({"line": THIS_LINE, "ahead_s": body["ahead_s"]})
        return {"ok": True}
    ns._post = post
    ns.shown_s = lambda: hs._Prepared.shown_s(ns)
    return ns


def _replay(monkeypatch, first_cost):
    monkeypatch.setattr(hs, "inreply_why", lambda *a, **k: (False, "no earlier piece of this reply within 1.0 s"))
    svc = _Svc(monkeypatch, first_cost)
    # the line before: three quiet chunks, then ten seconds of silence
    svc.feed(PREV_LINE, 6.0)
    for _ in range(3):
        svc.draw_one(PREV_LINE, 0.95)
    svc.clock.t += 10.0
    # this line: 97 characters, 5.6 s, its first chunk
    svc.feed(THIS_LINE, 5.6, est_s=5.6)
    hs._PIECE_TEXT["text"] = LEAD_IN
    hs._FH_NAME["name"] = THIS_LINE
    prep = svc.prep()
    svc.prep_obj = prep
    return svc, prep


def _world_around(svc, prep, monkeypatch):
    """house-speak's real wait loop over the service's real state, on the service's fake clock; the player's stall answers like the World's."""
    w = T.World(monkeypatch)                      # only for its stall stub and clock helpers
    w.prep = prep
    hs._PIECE_TEXT["text"] = LEAD_IN              # (World set its long paragraph)
    hs._FH_NAME["name"] = THIS_LINE
    w.t = svc.clock.t
    w.t0 = svc.clock.t
    w.tick = lambda dt: (setattr(svc.clock, "t", svc.clock.t + dt), setattr(w, "t", svc.clock.t), w._landed())
    return w


def test_replay_his_line_the_load_begins_with_the_first_chunk_a_pause_is_asked_before_the_voice(monkeypatch):
    svc, prep = _replay(monkeypatch, 1.90)
    # before its first chunk exists the valve decides nothing and caches nothing
    prep.shown_s()
    assert hs._valve_plan(prep, 0.0, lambda: svc.clock.t).get("defer") is True and getattr(prep, "_valve", None) is None
    svc.draw_one(THIS_LINE, 1.90)                                 # its OWN first chunk: 1.90 s on a quiet 0.95 card
    got = prep.shown_s()
    st = svc.hub.line_state(THIS_LINE)
    assert st["valve"]["recent_rho"][:3] and not FS.Hub.__dict__.get("x")       # the service's own recent read, as it returns it
    v = hs._valve_plan(prep, got, lambda: svc.clock.t)
    assert v.get("first_piece") is True and v["act"] in ("hold", "clip", "loop") and v.get("own_first_rho") and v["own_first_rho"] > 1.5
    assert "own guards" not in str(v.get("why"))


def test_replay_the_same_line_with_a_quiet_first_chunk_is_todays_path(monkeypatch):
    svc, prep = _replay(monkeypatch, 0.95)
    svc.draw_one(THIS_LINE, 0.95)
    got = prep.shown_s()
    v = hs._valve_plan(prep, got, lambda: svc.clock.t)
    assert v["act"] == "none" and "keeps its own guards" in str(v.get("why")) and v.get("first_piece") is None
    assert not [p for p in svc.posts if p[0] == "/line/valve"]


def test_replay_the_pause_and_the_first_piece_hold_do_not_add_up(monkeypatch):
    """The valve's pause counts the ready cap from the line's OPEN, not from the clip's landing: with the valve's fill on, _fill_base is the open."""
    svc, prep = _replay(monkeypatch, 1.90)
    svc.draw_one(THIS_LINE, 1.90)
    got = prep.shown_s()
    v = hs._valve_plan(prep, got, lambda: svc.clock.t)
    prep._fill = {"landed_at": svc.clock.t + 3.0, "valve": v}
    assert hs._fill_base(prep, svc.clock.t) == svc.clock.t
    prep._fill = {"landed_at": svc.clock.t + 3.0, "valve": {"act": "hold"}}           # a later piece's fill: unchanged
    assert hs._fill_base(prep, svc.clock.t) == svc.clock.t + 3.0


def _run_wait(monkeypatch, first_cost):
    """house-speak's REAL wait loop on the service's REAL state: the drawer finishes a chunk each `cost` seconds; the player's stall is the World's stub."""
    svc, prep = _replay(monkeypatch, first_cost)
    w = _world_around(svc, prep, monkeypatch)
    costs = [first_cost, first_cost if first_cost < 1.0 else 1.87, first_cost if first_cost < 1.0 else 1.86, 1.0]
    state = {"next_at": svc.clock.t + costs[0] - 0.6, "i": 0}      # the drawer began 0.6 s before house-speak's wait did (the sound was made while it waited)

    def tick(dt):
        svc.clock.t += dt
        w.t = svc.clock.t
        w._landed()
        while state["i"] < len(costs) and svc.clock.t >= state["next_at"]:
            job = svc.hub.next_job()
            if job is None or job.get("line") != THIS_LINE:
                break
            svc.hub.store(THIS_LINE, job["ci"], [b"x"] * 28, costs[state["i"]], sound=job.get("sound"))
            state["i"] += 1
            state["next_at"] += costs[min(state["i"], len(costs) - 1)]
    started = svc.clock.t
    out = hs._wait_drawn(prep, cap_s=1.4, chunk_s=1.12, busy=lambda: 0, clock=lambda: svc.clock.t, sleep=tick)
    return svc, w, out, svc.clock.t - started


def test_replay_through_the_wait_loop_a_pause_is_asked_before_the_voice_and_the_line_lands_after_it(monkeypatch):
    svc, w, waited, total = _run_wait(monkeypatch, 1.90)
    assert len(w.asks()) == 1, w.calls                                           # the pause clip
    assert [c for c in w.calls if c[0] == "stall" and c[1] == "land"]            # the line lands after it
    assert hs._LINE["relief_valve"].get("first_piece") is True
    v = hs._LINE["relief_valve"]
    assert v["hold_s"] <= 0.40 * 5.94 + 1e-6 and v["hold_s"] <= 16.0               # sized to the need, capped by the share dial and MAX_S as a later piece is
    assert waited > 1.9                                                          # the voice waited for the first chunk AND the pause


def test_replay_through_the_wait_loop_a_quiet_first_chunk_asks_nothing(monkeypatch):
    svc, w, waited, total = _run_wait(monkeypatch, 0.95)
    assert w.asks() == [] and "keeps its own guards" in str(hs._LINE["relief_valve"].get("why"))


def test_his_drill_row_under_his_wall_settings_is_a_clip_not_tiles(monkeypatch):
    """The 18:49:05 drill, r92145-0-p1: rho 1.62 over the quiet 0.86 (light decoder), bank 1.12, a 5.70 s piece, the trigger's flag UP, slow, 4 armings. The
    first live answer was act tiles / rule share ('the breath cycle would take 55 %'). Now: ONE pause (a breath, round-up), never over 0.40 x 5.70, then the line."""
    import types
    monkeypatch.setattr(hs, "inreply_why", lambda *a, **k: (False, "no earlier piece of this reply within 1.0 s"))
    hs._PIECE_TEXT["text"] = "Okay, I'll pull the offering memo and fill the packet from it, one moment while I read it."      # 94 chars
    vs = {"dec": "light", "size": 448, "quiet_s": 0.96, "rho_quiet": 0.86, "recent_rho": [1.62, 1.62, 1.62, 1.62], "writing": None, "cap_bank_s": 10.0,
          "ahead_s": 0.0, "trigger": {"on": True, "flag": True, "slow": True, "armings": 4, "breaths": 4, "cooling": False, "n": 4, "rho_med": 1.62, "bank_s": 1.12}}
    prep = types.SimpleNamespace(line="r92145-0-p1", valve_state=vs, in_hand=True, drawn_bank=1.12, drawn_total=1.12, declined="", refused="")
    v = hs._valve_plan(prep, 1.12, lambda: 1000.0)
    assert v["act"] == "hold" and v.get("first_piece") is True and v["rule"] == "trigger-need", v
    assert 2.0 <= v["hold_s"] <= 0.40 * 5.697 + 1e-6 and v["hold_s"] <= 16.0
    assert "tiles paint the piece whole" not in str(v.get("why"))


def test_the_pause_is_asked_as_a_breath_and_without_a_piece_before(monkeypatch):
    w = _world(monkeypatch)
    w.wait()
    asks = w.asks()
    assert len(asks) == 1 and asks[0][2]["chain"]["valve"].get("breath") is True                # his picked clips, rounded up
    assert all("pause_before" not in b for _p, b, _t in w.posts)                                   # no piece before it
