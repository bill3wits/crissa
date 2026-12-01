"""THE EARLY LEAVE, BOTH HALVES TOGETHER (integrator for foreman ff, 2026-11-29; his ruling 12:05: "Why wait for anchor ...
let it pick from the earliest possible frame near ... No needless gaps"). Builder S's house-speak land road
(HOUSE_SPEAK_STALL_LAND) drives builder B1's REAL Stall (HOUSE_STALL_LAND, lib/tool_work_down) through the player route's
own dispatch (scripts/house-conductor.py /v1/stall: land, plan, play with a pick, status, end), on one fake clock, with
B1's stand-in playhead stepped in the render loop's order and a fake drawing service whose pictures are due at the plain
wait. No port, no card."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

from test_stall_land_early_20261129 import FRAME, PASS, _frame_aware  # noqa: E402
from test_stall_play_20261129 import ANCHORS, PLATE, STALLS, _world  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_land_joint", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)
START_FRAME = 48


@pytest.fixture(autouse=True)
def env(monkeypatch):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_ANY_LISTEN", "HOUSE_STALL_SPOKEN", "HOUSE_TOOL_WORK_DOWN", "HOUSE_STALL_LEARN_LATE",
              "HOUSE_SPEAK_STALL_MIN_S", "HOUSE_SPEAK_STALL_OVERRUN_S"):
        monkeypatch.delenv(k, raising=False)
    for k, v in (("HOUSE_STALL_PLAY", "1"), ("HOUSE_STALL_PLAN", "1"), ("HOUSE_STALL_LAND", "1"),
                 ("HOUSE_SPEAK_STALL_POST", "1"), ("HOUSE_SPEAK_STALL_OFF_AIR", "1"), ("HOUSE_SPEAK_STALL_LAND", "1"),
                 ("HOUSE_SPEAK_STALL_FOLLOW_LANDING", "1"), ("HOUSE_SPEAK_STALL_SOUND", "0"),
                 ("HOUSE_SPEAK_STORED_NOTICE", "0"), ("HOUSE_FLASHHEAD_STALL_REDRAW", "0")):
        monkeypatch.setenv(k, v)
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": {"key": PLATE, "frame": 3, "at": 0.0, "fps": 24.0,
                                                               "frames": 259}}})
    yield
    hs._LINE.clear()


class World:
    def __init__(self, monkeypatch, plain, on_air_from=None):
        self.st, self.ph, self.c, self.notes = _world()
        _frame_aware(self.ph)
        self.t0, self.plain, self.on_air_from = self.c.t, plain, on_air_from
        self.posts, self.recues, self.replies = [], [], []
        self.acc = 0.0
        ns = types.SimpleNamespace(line="r1-2-p2", refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_p):
            rel = self.c.t - self.t0
            if rel < plain:
                return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": 3, "hold_per_s": 1.12, "hold_wait_s": round(plain - rel, 3),
                        "start_frame": START_FRAME, "start_loop": PLATE}
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48,
                    "start_frame": START_FRAME, "start_loop": PLATE}
        ns._get = state
        ns.recue = lambda body: (self.recues.append(dict(body)) or
                                 ({"ok": True, "recuable": True, "redraw": True} if body.get("pin") else {"ok": True}))
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        monkeypatch.setattr(hs, "_stall_post", self.route)

    # ---- /v1/stall as scripts/house-conductor.py dispatches it (HOUSE_STALL_LAND, HOUSE_STALL_PLAN on) ----------------
    def route(self, body):
        st, ph = self.st, self.ph
        op = str(body.get("op") or ("play" if "need_s" in body else "status"))
        rel = round(self.c.t - self.t0, 3)
        if op == "land":
            out = st.land(ph, body.get("loop_frame"), body.get("at"), str(body.get("line") or ""), ANCHORS, busy=self.on_air(),
                          tool=None)
        elif op == "plan":
            out = st.plan(ph, body.get("need_s"), ANCHORS, busy=self.on_air(), tool=None, ready=None)
        elif op == "play" and "pick" in body:
            out = st.play_pick(ph, body.get("pick"), str(body.get("line") or ""), ANCHORS, busy=self.on_air(), tool=None,
                               heard=bool(body.get("heard")))
        elif op == "play":
            out = st.ask(ph, body.get("need_s"), str(body.get("line") or ""), ANCHORS, busy=self.on_air(), tool=None,
                         ready=None)
        elif op == "end":
            out = st.end(ph, str(body.get("why") or "asked"), by=str(body.get("by") or ""))
        else:
            out = st.status()
        self.posts.append(dict(body, op=op, rel=rel))
        self.replies.append((op, dict(out or {})))
        return out

    def on_air(self) -> bool:
        return self.on_air_from is not None and self.c.t - self.t0 >= self.on_air_from

    # ---- the render loop, in its own order (B1's _sim) ------------------------------------------------------------------
    def sleep(self, dt):
        end = self.c.t + max(dt, 1e-6)
        ph, st = self.ph, self.st
        while self.c.t < end:
            step = min(PASS, end - self.c.t)
            self.c.t += step
            st.tick(ph)
            cam = ph._cam
            if cam:
                if self.c.t >= cam["t0"] + cam["dur"]:
                    ph.cam_done()
                    self.acc = 0.0
                continue
            self.acc += step
            while self.acc >= FRAME:
                self.acc -= FRAME
                ph.i += 1
                ph.i_at = self.c.t
                if ph.i >= len(ph.lib.frames(ph.key)):
                    ph.i = 0
                    ph.clip_end() if ph.seq.graph.role(ph.key) != "loop" else ph.seam()

    def run(self):
        return hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=self.c, sleep=self.sleep)


def _ops(w):
    return [p["op"] for p in w.posts]


def test_a_336_hold_the_stall_leaves_for_the_pictures_and_the_pause_stays_the_wait(monkeypatch):
    w = World(monkeypatch, 3.36)
    waited = w.run()
    plan = next(r for op, r in w.replies if op == "plan")
    assert plan.get("land") is True                                          # B1's flag, read by S's road
    assert hs._LINE.get("stall_played") in STALLS
    lands = [p for p in w.posts if p["op"] == "land"]
    assert len(lands) == 1 and lands[0]["loop_frame"] == START_FRAME          # the piece's own start frame
    assert lands[0]["rel"] == pytest.approx(3.36 - hs.STALL_LAND_POST_S, abs=0.1)   # about 0.5 s before the pictures
    land_reply = next(r for op, r in w.replies if op == "land")
    assert land_reply["ok"] and land_reply["from"] in STALLS                 # she left the clip while it played
    assert w.recues == []                                                    # nothing re-cued, nothing redrawn
    assert abs(waited - 3.36) <= 0.3, (waited, _ops(w), w.notes[-3:])
    w.sleep(1.0)
    assert w.ph.key == PLATE and w.st.landed_at is not None                  # on her plate loop, the landing seen


def test_a_448_hold_after_the_clip_has_ended_lands_within_the_loop(monkeypatch):
    w = World(monkeypatch, 4.48)                                             # the clip is 0.5 + 80/24 = 3.83 s
    waited = w.run()
    land_reply = next(r for op, r in w.replies if op == "land")
    assert land_reply["ok"] and land_reply["from"] not in STALLS            # already back on her listening loop
    assert w.recues == []
    assert abs(waited - 4.48) <= 0.3, (waited, _ops(w), w.notes[-3:])
    w.sleep(1.0)
    assert w.ph.key == PLATE


def test_a_refused_land_still_releases_her_sound_when_the_pictures_are_ready(monkeypatch):
    """The land is refused (she is on the air): S's rule (foreman ff 11-29) with the clip still in flight: {op: end}, and
    her sound released at that landing, never before her pictures are ready."""
    w = World(monkeypatch, 3.36, on_air_from=3.36 - hs.STALL_LAND_POST_S - 0.05)
    waited = w.run()
    land_reply = next(r for op, r in w.replies if op == "land")
    assert land_reply["ok"] is False and "on the air" in land_reply["why"]
    assert "end" in _ops(w)[_ops(w).index("land"):]                         # the clip ended for her
    assert waited >= 3.36 - 0.05 and waited <= 3.36 + 1.0, (waited, _ops(w))
