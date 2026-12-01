"""THE SPOKEN STALL, BOTH HALVES TOGETHER (integrator for foreman ff, 2026-11-29). Builder S's house-speak half
(HOUSE_SPEAK_STALL_SOUND) and builder B1's player half (HOUSE_STALL_SPOKEN) were each built against the other's
description only. Here S's real house-speak code drives B1's REAL Spoken / Stall objects through the player route's own
dispatch (scripts/house-conductor.py /v1/stall: a body with a "sequence" goes to the spoken half; {op: end} does too while
a sequence is in flight), on one fake clock, a stand-in playhead (B1's), a fake sound sink, and a small real library
folder with one notice, two stalls and one thanks row and their wav files. No port, no device, no card."""
from __future__ import annotations

import importlib.util
import random
import types
from pathlib import Path

import pytest

from test_stall_spoken_20261129 import (ANCHORS, DESK, LENS, PH, PLATE, POOLS, ROLES, Clock, _wav)  # noqa: E402

import tool_work_down as T  # noqa: E402
from conductor import Graph, Sequencer  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_spoken_joint", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)

FADE = 0.5
COND = (ROOT / "scripts" / "house-conductor.py").read_text(encoding="utf-8")


@pytest.fixture
def world(monkeypatch, tmp_path):
    for k in ("HOUSE_STALL_MIN_S", "HOUSE_STALL_MAX_S", "HOUSE_STALL_GAP_S", "HOUSE_STALL_RESERVE_S", "HOUSE_STALL_HEARD_S",
              "HOUSE_STALL_ANY_LISTEN", "HOUSE_TOOL_WORK_DOWN", "HOUSE_TOOL_WORK_ROLES", "HOUSE_SPEAK_STALL_SOUND_LEAD_MS"):
        monkeypatch.delenv(k, raising=False)
    for k, v in (("HOUSE_STALL_PLAY", "1"), ("HOUSE_STALL_PLAN", "1"), ("HOUSE_STALL_SPOKEN", "1"),
                 ("HOUSE_SPEAK_STALL_POST", "1"), ("HOUSE_SPEAK_STALL_SOUND", "1"), ("HOUSE_SPEAK_STALL_OFF_AIR", "1"),
                 ("HOUSE_SPEAK_STORED_NOTICE", "0"), ("HOUSE_FLASHHEAD_STALL_REDRAW", "0")):
        monkeypatch.setenv(k, v)
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": {"key": PLATE, "frame": 9, "at": 0.0, "fps": 24.0,
                                                               "frames": 259}}})
    for k, secs in (("v2-notice-a", 1.1), ("v2-notice-b", 1.2), ("v2-thanks-a", 0.9), ("v2-warn-a", 2.4)):
        _wav(tmp_path / ("clip-%s.wav" % k), secs)
    w = _World(monkeypatch, tmp_path)
    yield w
    hs._LINE.clear()
    hs._SPOKEN.update(proc=None, on=False)


class _World:
    def __init__(self, monkeypatch, lib, need=9.0):   # 8634327fc: the full program from HOUSE_SPEAK_STALL_P3_MIN_S (8.5)
        g = Graph(dict(DESK), dict(POOLS))
        g.roles = dict(ROLES)
        g.listen_loop = PLATE
        seq = Sequencer(g, rng=random.Random(3))
        seq.private, seq.conversation = False, True
        self.c = Clock()
        self.t0 = self.c.t
        self.ph = PH(seq, self.c, PLATE)
        self.notes = []
        self.st = T.Stall(clock=self.c, rng=random.Random(5), note=lambda w, y: self.notes.append(y))
        self.sp = T.Spoken(clock=self.c, rng=random.Random(7), note=lambda w, y: self.notes.append(y), stall=self.st)
        self.st.other = self.sp
        self.lib, self.need = lib, need
        self.posts, self.sounds, self.gates, self.recues, self.seen = [], [], [], [], [PLATE]
        self.cut_during = None
        ns = types.SimpleNamespace(line="r1-2-p2", refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_p):
            rel = self.c.t - self.t0
            if rel < need:
                return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": 3, "hold_wait_s": round(max(0.0, need - rel), 3)}
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48}
        ns._get = state
        ns.recue = lambda body: (self.recues.append(dict(body)) or
                                 ({"ok": True, "recuable": True} if body.get("pin") else
                                  {"ok": True, "recued": True} if body.get("loop_clock") else {"ok": True}))
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        monkeypatch.setattr(hs, "_stall_post", self.route)
        monkeypatch.setattr(hs, "_stall_sound_play", self.sink)
        monkeypatch.setattr(hs, "_stored_gate", lambda text, a, u, on: self.gates.append((text, round(a, 3), on)))
        monkeypatch.setattr(hs, "_stored_sheet_post", lambda items: pytest.fail("no mouth sheet for a spoken film"))

    # ---- the player's /v1/stall, dispatched as scripts/house-conductor.py does it ----------------------------------------
    def route(self, body):
        self.posts.append(dict(body))
        op = str(body.get("op") or ("play" if "need_s" in body else "status"))
        sp, st, ph = self.sp, self.st, self.ph
        if isinstance(body.get("sequence"), (list, str)) or (op == "end" and sp.busy()):
            if op == "plan":
                return sp.plan(ph, body.get("sequence"), ANCHORS, tool=None, lib_dir=str(self.lib), ready=None)
            if op == "end":
                st.end(ph, str(body.get("why") or "asked"), by=str(body.get("by") or ""))
                return sp.end(ph, str(body.get("why") or "asked"))
            if op != "play":
                return sp.status()
            return sp.play(ph, body.get("sequence"), str(body.get("line") or ""), ANCHORS, busy=False, tool=None,
                           heard=bool(body.get("heard")), heard_at=getattr(st, "heard_at", None), lib_dir=str(self.lib),
                           ready=None)
        return {"ok": True, "played": None, "lands_at": None, "why": "not the spoken route: %s" % op}

    # ---- the render thread, as time passes ------------------------------------------------------------------------------
    def advance(self, dt):
        self.c.t += dt
        for _ in range(20):
            ph = self.ph
            cam = ph._cam
            if cam and self.c.t >= cam["t0"] + cam["dur"]:
                ph.cam_done()
            elif ph.key != PLATE and self.c.t >= ph.i_at + LENS.get(ph.key, 259) / 24.0:
                ph.clip_end()
            else:
                break
            self.sp.tick(ph)
            self.st.tick(ph)
            if self.seen[-1] != ph.key:
                self.seen.append(ph.key)

    def sink(self, pcm, sr, sink):
        secs = len(pcm) / 2.0 / sr
        self.sounds.append((round(self.c.t, 3), secs))
        if self.cut_during is not None and len(self.sounds) == self.cut_during:
            hs._SPOKEN["proc"] = types.SimpleNamespace(kill=lambda: None)
            hs._spoken_cut("cut")                                    # his cut-in, while this film's sound plays
            self.advance(0.01)
            return
        steps = max(1, int(secs / 0.01))
        for _ in range(steps):
            self.advance(secs / steps)

    def wait(self):
        return hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=self.c, sleep=self.advance)


def test_notice_stall_thanks_through_the_real_player_half(world):
    w = world
    waited = w.wait()
    plans = [p for p in w.posts if p.get("op") == "plan"]
    plays = [p for p in w.posts if p.get("op") == "play"]
    assert plans and plans[0]["sequence"] == ["notice", "stall", "thanks"]
    assert len(plays) == 1, w.posts
    played = hs._LINE.get("stall_sound_played")
    assert played and [p["role"] for p in played] == ["notice", "thanks"], (played, hs._LINE, w.notes)
    assert len(w.sounds) == 2
    lat = hs.MOUTH_LATENCY_MS / 1000.0
    starts = {i["role"]: i["starts_at"] for i in w.last_items}
    for (at, _secs), role in zip(w.sounds, ("notice", "thanks")):
        assert abs((at + lat) - starts[role]) < 0.02, (role, at, starts[role])     # each wav at its first moving frame
    assert [g[0] for g in w.gates if g[2]] == ["Hang on for me.", "Okay, thanks."]
    lands = hs._LINE["stall_lands_at"]
    assert w.t0 + waited >= lands - 1e-6                                            # the held piece released at the landing (waited: seconds from the start)
    moved = [r for r in w.recues if r.get("loop_clock")][0]
    assert moved["loop_clock"]["frame"] == 0 and moved["loop_clock"]["at"] == pytest.approx(lands, abs=1e-3)
    w.advance(1.0)
    assert w.ph.key == PLATE and not w.sp.items                                     # her plate, the sequence over
    keys = [k for k in w.seen if k != PLATE]
    assert [DESK[k].get("text") for k in keys] == ["Hang on for me.", None, "Okay, thanks."]


def test_every_spoken_request_carries_its_sequence(world):
    w = world
    w.wait()
    spoken = [p for p in w.posts if p.get("op") in ("plan", "play")]
    assert spoken and all(isinstance(p.get("sequence"), list) and p["sequence"] for p in spoken), spoken
    # the route treats a request without one as a plain stall: none of S's plan / play posts may lack it
    i = COND.index('if STALL_SPOKEN and (isinstance(body.get("sequence"), (list, str))')
    assert i > 0


def test_a_cut_in_ends_both_the_sound_and_the_films(world):
    w = world
    w.cut_during = 1                                                                # during the notice's sound
    w.wait()
    ends = [p for p in w.posts if p.get("op") == "end"]
    assert ends and ends[0]["why"] == "cut"
    assert len(w.sounds) == 1                                                       # the thanks is never played
    assert not w.sp.items                                                           # the player's sequence ended
    w.advance(1.0)
    assert w.ph.key == PLATE                                                        # back on her plate


@pytest.fixture(autouse=True)
def _keep_items(monkeypatch):
    """Record the play reply's items (their starts_at) as the route hands them to house-speak."""
    real = T.Spoken.play

    def play(self, *a, **k):
        out = real(self, *a, **k)
        _World.last_items = list(out.get("items") or [])
        return out
    monkeypatch.setattr(T.Spoken, "play", play)


def test_a_usual_four_second_hold_gets_no_spoken_line(monkeypatch, tmp_path, world):
    """8634327fc's program (HOUSE_SPEAK_NOTICE_MIN_S 6.0): a 4 s hold inside a long answer never says 'Hang on for me.'"""
    w = _World(monkeypatch, tmp_path, need=4.0)
    for k, secs in (("v2-notice-a", 1.1), ("v2-notice-b", 1.2), ("v2-thanks-a", 0.9)):
        _wav(tmp_path / ("clip-%s.wav" % k), secs)
    w.wait()
    assert w.sounds == [] and not [g for g in w.gates if g[2]]
    assert all(p.get("sequence") in (None, ["stall"]) for p in w.posts if p.get("op") == "plan")
