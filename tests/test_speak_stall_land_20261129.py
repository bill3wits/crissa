"""(builder S for foreman ff, 2026-11-29) THE FILM GOES TO THE PICTURES (HOUSE_SPEAK_STALL_LAND; the player's half is B1's
HOUSE_STALL_LAND). His ruling: "Why wait for anchor ... let it pick from the earliest possible frame near ... No needless
gaps." Round 3's stalls cost +1.3 to +2.7 s (the whole clip, plate frame 0, the held piece redrawn). Now the held piece keeps
what is drawn; when its pictures are due house-speak posts {op: land, loop_frame: its start frame, at} and releases at the
answered landing: the pause stays the plain wait. Round 3's plain waits 2.24 / 3.36 / 4.48 s must give pauses of the same
length within 0.3 s. A fake player and a fake service that delivers its pictures on a clock; no port."""
from __future__ import annotations

import importlib.util
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_stall_land", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)
CLIP = 0.5 + 99 / 24.0


@pytest.fixture(autouse=True)
def env(monkeypatch):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": {"key": "clip-v2-listen-screen", "frame": 3, "at": 0.0,
                                                               "fps": 24.0, "frames": 259}}})
    for k, v in (("HOUSE_SPEAK_STALL_POST", "1"), ("HOUSE_SPEAK_STALL_OFF_AIR", "1"), ("HOUSE_SPEAK_STORED_NOTICE", "0"),
                 ("HOUSE_SPEAK_STALL_SOUND", "0"), ("HOUSE_FLASHHEAD_STALL_REDRAW", "1"), ("HOUSE_SPEAK_STALL_LAND", "1")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("HOUSE_SPEAK_STALL_MIN_S", raising=False)
    yield
    hs._LINE.clear()


class World:
    def __init__(self, monkeypatch, plain, land_ok=True, late=0.0, refuse=None, end_late=0.0):
        self.refuse, self.end_late, self.ended_at, self.played_at = refuse, end_late, None, None
        self.t, self.posts, self.recues, self.land_ok, self.late = {"now": 0.0}, [], [], land_ok, late
        self.plain = plain
        t = self.t
        ns = types.SimpleNamespace(line="r69905-2-p2", refused="", retry=lambda: False, declined="", full_chunks=None)

        def state(_p):
            if t["now"] < plain:                         # the service: its pictures in hand at the plain wait
                return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 0.0,
                        "hold_s": 4.2, "hold_n": 3, "hold_per_s": 1.12, "hold_wait_s": round(plain - t["now"], 3),
                        "start_frame": 48, "start_loop": "clip-v2-listen-screen"}
            return {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0, "shown_drawn_s": 4.48,
                    "start_frame": 48, "start_loop": "clip-v2-listen-screen"}
        ns._get = state
        ns.recue = lambda body: (self.recues.append(dict(body)) or
                                 ({"ok": True, "recuable": True, "redraw": True} if body.get("pin") else {"ok": True, "recued": True}))
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        self.landing = None
        monkeypatch.setattr(hs, "_stall_post", self.player)

    def player(self, body):
        op = body.get("op") or "plain"
        self.posts.append(dict(body, op=op, now=round(self.t["now"], 3)))
        if op == "plan":
            return {"ok": True, "pick": "v2-stall-keys", "frames": 99, "fps": 24, "lands_in_s": round(CLIP, 3),
                    **({"land": True} if self.land_ok else {})}
        if op == "play":
            self.played_at = self.t["now"]
            return {"ok": True, "played": "v2-stall-keys", "lands_at": round(self.t["now"] + CLIP, 3)}
        if op == "land" and self.refuse:
            return {"ok": False, "lands_at": None, "loop_frame": None, "from": None, "clip_played_s": None,
                    "why": "she is inside a spoken notice" if self.refuse == "inflight" else "she is heads-down"}
        if op == "end":
            if not self.inflight():
                return {"ok": True, "playing": None, "why": "no stall playing"}
            self.ended_at = self.t["now"]
            return {"ok": True, "playing": None, "lands_at": round(self.t["now"] + 0.5, 3)}
        if op == "status" and self.refuse:
            now, fly = self.t["now"], self.inflight()
            land = (self.ended_at + 0.5 + self.end_late) if self.ended_at is not None else None
            return {"ok": True, "playing": "v2-stall-keys" if fly else None,
                    "lands_at_now": round(land if land else self.played_at + CLIP, 3) if self.played_at is not None else None,
                    "landed_at": round(land, 3) if land is not None and now >= land else None}
        if op == "land":
            self.landing = float(body["at"]) + self.late
            return {"ok": True, "lands_at": round(float(body["at"]), 3), "loop_frame": body["loop_frame"],
                    "clip_played_s": round(min(CLIP, float(body["at"]) - self.played_at), 3)}
        if op == "status":
            return {"ok": True, "landed_at": round(self.landing, 3) if self.landing and self.t["now"] >= self.landing else None,
                    "lands_at_now": round(self.landing, 3) if self.landing else None}
        return {"ok": True, "played": None}

    def inflight(self):
        return (self.refuse == "inflight" and self.played_at is not None and self.ended_at is None
                and self.t["now"] < self.played_at + CLIP)

    def run(self):
        t = self.t
        return hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: t["now"],
                              sleep=lambda dt: t.__setitem__("now", t["now"] + dt))


@pytest.mark.parametrize("plain", [2.24, 3.36, 4.48])
def test_round3_holds_keep_their_length_with_the_stall(monkeypatch, plain):
    w = World(monkeypatch, plain)
    waited = w.run()
    assert hs._LINE["stall_played"] == "v2-stall-keys" and hs._LINE["stall_program"] == "P1"
    lands = [p for p in w.posts if p["op"] == "land"]
    assert len(lands) == 1 and lands[0]["loop_frame"] == 48                          # onto the piece's own start frame
    assert lands[0]["now"] == pytest.approx(plain - hs.STALL_LAND_POST_S, abs=0.06)    # posted as its pictures came due
    assert w.recues == []                                                             # no re-cue, no redraw on this road
    assert abs(waited - plain) <= 0.3 and abs(hs._LINE["stall_pause_s"] - hs._LINE["stall_plain_wait_s"]) <= 0.3
    assert hs._LINE["stall_left_at_s"] <= CLIP          # she left the clip early, or after its own end on the plate


def test_a_late_landing_holds_her_sound_until_she_is_there(monkeypatch):
    w = World(monkeypatch, 4.48, late=0.4)
    waited = w.run()
    assert hs._LINE["stall_landing_true_s"] == pytest.approx(0.4, abs=0.01)
    assert waited == pytest.approx(4.48 + 0.4, abs=0.08)


def test_a_player_without_the_land_op_keeps_the_old_rules(monkeypatch):
    w = World(monkeypatch, 4.48, land_ok=False)
    w.run()
    assert not [p for p in w.posts if p["op"] == "land"] and [r for r in w.recues if r.get("pin")]


def test_the_stall_minimum_is_now_two_seconds(monkeypatch):
    assert hs.stall_min_s() == 2.0
    w = World(monkeypatch, 1.8)
    w.run()
    assert not [p for p in w.posts if p["op"] in ("plan", "play", "land")]


def test_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_STALL_LAND", "0")
    w = World(monkeypatch, 4.48)
    w.run()
    assert not [p for p in w.posts if p["op"] == "land"] and "stall_pause_s" not in hs._LINE


def test_the_own_case_end_to_end_the_real_service_names_the_frame_and_nothing_is_redrawn(monkeypatch):
    # the service's real Hub (the redraw test's own case: piece 2 promoted with its first chunk drawn on a 1.2 s card)
    _r = importlib.util.spec_from_file_location("redraw_case_for_land", ROOT / "tests" / "test_stall_redraw_20261129.py")
    R = importlib.util.module_from_spec(_r)
    _r.loader.exec_module(R)
    hub, clock, card, said = R._own_case(monkeypatch, on=True)
    start = hub.sound.anchor
    st = hub.line_state("P")
    assert st["start_frame"] == hub.sound.loop_start_frame and "hold_s" in st      # the service names the piece's frame
    R.hs = hs
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": dict(R.LOOP)}})
    posts = []

    def player(body):
        op = body.get("op")
        posts.append(dict(body, now=clock.t))
        if op == "plan":
            return {"ok": True, "pick": "stall-a", "frames": 99, "fps": 24, "lands_in_s": R.STALL_S, "land": True}
        if op == "play":
            return {"ok": True, "played": "stall-a", "lands_at": clock.t + R.STALL_S}
        if op == "land":
            return {"ok": True, "lands_at": float(body["at"]), "loop_frame": body["loop_frame"], "clip_played_s": 1.0}
        return {"ok": True, "landed_at": None}
    monkeypatch.setattr(hs, "_stall_post", player)
    ns = types.SimpleNamespace(line="P", refused="", retry=lambda: False, declined="", full_chunks=None)
    ns._get = lambda path: hub.line_state("P")
    ns.recue = lambda body: pytest.fail("the land road re-cues nothing: %r" % (body,))
    ns.shown_s = lambda: hs._Prepared.shown_s(ns)
    t0 = clock.t
    waited = hs._wait_drawn(ns, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: clock.t, sleep=card.step)
    land = [p for p in posts if p.get("op") == "land"]
    assert len(land) == 1 and land[0]["loop_frame"] == st["start_frame"]
    assert hub.sound.anchor == start and not [e for e in said if e["event"] == "redraw"]   # kept what was drawn
    assert hs._LINE["stall_played"] == "stall-a" and "hold_s" not in hub.line_state("P")   # released with its pictures
    assert abs(hs._LINE["stall_pause_s"] - hs._LINE["stall_plain_wait_s"]) <= 0.3 and waited == hs._LINE["stall_pause_s"]
    assert waited < 3 * 1.2 + 1.2 + 0.3, (t0, waited)                                    # the plain wait, not the clip


@pytest.mark.parametrize("plain", [2.24, 3.36])
def test_a_refused_land_with_the_clip_in_flight_ends_it_and_follows_that_landing(monkeypatch, plain):
    w = World(monkeypatch, plain, refuse="inflight")
    waited = w.run()
    ends = [p for p in w.posts if p["op"] == "end"]
    assert hs._LINE["stall_land_refused"] == "she is inside a spoken notice"
    assert len(ends) == 1 and ends[0]["now"] == pytest.approx(plain - hs.STALL_LAND_POST_S, abs=0.06)   # ended at once
    assert abs(waited - plain) <= 0.3 and waited < CLIP                  # never waits for the clip to run out


def test_a_refused_land_follows_a_late_plate_landing_up_to_the_cap(monkeypatch):
    w = World(monkeypatch, 3.36, refuse="inflight", end_late=0.9)
    waited = w.run()
    ended = [p for p in w.posts if p["op"] == "end"][0]["now"]
    assert waited == pytest.approx(ended + 0.5 + 0.9, abs=0.08)          # her sound when she is really on the plate
    w2 = World(monkeypatch, 3.36, refuse="inflight", end_late=5.0)
    hs._LINE.clear()
    waited2 = w2.run()
    ended2 = [p for p in w2.posts if p["op"] == "end"][0]["now"]
    assert waited2 == pytest.approx(ended2 + 0.5 + 1.0, abs=0.08) and "stall_landing_cap" in hs._LINE


def test_a_refused_land_with_no_clip_in_flight_releases_with_the_pictures(monkeypatch):
    w = World(monkeypatch, 4.48, refuse="free")
    waited = w.run()
    assert hs._LINE["stall_land_refused"] == "she is heads-down"
    assert not [p for p in w.posts if p["op"] == "end"]
    assert waited == pytest.approx(4.48, abs=0.06)
