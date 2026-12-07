"""(house-rails-28's builder for foreman 95, 2026-12-05) THE DRAWING'S START FOLLOWS THE GLASS AT A PAUSE'S END
(HOUSE_STALL_START_FOLLOWS_GLASS; share LOOKUP-20261205-eyes-forward-at-resume.md).

His 12-05 log: a pause film that may only be left at its last frame ("whole": the sip, the hair tuck) lands her on listen
frame 0, but with the land op on (HOUSE_SPEAK_STALL_LAND=1) the held piece is never re-cued: it is drawn from the still
predicted when it ARRIVED. 12:30 r90989-1-p2 (sip): drawn from ro076 over the glass at f000; 12:30 r90989-2-p2 (hair tuck):
ro096; 13:57:59 r96778-0-p3 (hair tuck): ro196. Fixture tests/fixtures/stale-start-20261205/landings.json (his player.log,
flashhead.log and house-speak-lines.jsonl; times from the clip's play, lands_at - 0.5 - frames / 24; no person id).

A fake player (plan / play / land / status as lib/tool_work_down answers them for a whole clip) and a fake drawing service
(its pictures in hand at the logged time; /line/recue as the service rules it) on a fake clock; house-speak's real
_wait_drawn. The measure is the one the face sees: the listen-loop frame on the glass when the first drawn picture shows,
against the loop frame the drawing started from. No port, no card."""
from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location("house_speak_follow_glass", ROOT / "scripts" / "house-speak.py")
hs = importlib.util.module_from_spec(_s)
_s.loader.exec_module(hs)
FIX = json.loads((ROOT / "tests" / "fixtures" / "stale-start-20261205" / "landings.json").read_text())
CASES = {c["line"]: c for c in FIX["landings"]}
FPS, N_LOOP = 24.0, int(FIX["listen_frames"])
ANCHOR_STEP = 4                                # one rest-open still every 4th loop frame (flashhead.json loop_anchors)


def _gap(a, b):
    d = abs(int(a) - int(b)) % N_LOOP
    return min(d, N_LOOP - d)


@pytest.fixture(autouse=True)
def env(monkeypatch):
    hs._LINE.clear()
    monkeypatch.setitem(hs._WALL, "d", {"flashhead": {"loop": {"key": "clip-v2-listen-screen", "frame": 3, "at": -30.0,
                                                               "fps": FPS, "frames": N_LOOP}}})
    for k, v in (("HOUSE_SPEAK_STALL_POST", "1"), ("HOUSE_SPEAK_STALL_OFF_AIR", "1"), ("HOUSE_SPEAK_STORED_NOTICE", "0"),
                 ("HOUSE_SPEAK_STALL_SOUND", "0"), ("HOUSE_SPEAK_STALL_LAND", "1"),
                 ("HOUSE_SPEAK_STALL_FOLLOW_LANDING", "1"), ("HOUSE_SPEAK_INREPLY_SILENT_FILL", "0")):
        monkeypatch.setenv(k, v)
    for k in ("HOUSE_SPEAK_STALL_MIN_S", "HOUSE_FLASHHEAD_STALL_REDRAW", "HOUSE_STALL_START_FOLLOWS_GLASS",
              "HOUSE_STALL_FOLLOW_GLASS_LATE_S"):
        monkeypatch.delenv(k, raising=False)
    yield
    hs._LINE.clear()


class World:
    """One held piece and one pause clip from his log. t = 0 is the moment the clip is played (the plan is asked a moment
    before, at -0.2 s). The service's pictures are in hand at the logged time; a re-cue of a piece not yet handed moves its
    start for free, a handed one is redrawn only when the body may (the real service's rule)."""

    def __init__(self, monkeypatch, case, whole=True, whole_in_play=True, on=False):
        self.c, self.whole, self.whole_in_play, self.on = case, whole, whole_in_play, on
        self.t = {"now": -0.2}
        self.posts, self.recues = [], []
        self.start_frame = int(case["old_start_frame"])
        self.ready_at = float(case["pictures_in_hand_rel"])
        self.handed_at = float(case["promoted_rel"])
        self.lands = float(case["lands_rel"])
        self.landing = None
        self.redrawn = 0
        t = self.t
        ns = types.SimpleNamespace(line=case["line"], refused="", retry=lambda: False, declined="", full_chunks=None)
        n, per = int(case["hold_n"]), float(case["hold_per_s"])

        def state(_p):
            now = t["now"]
            d = {"line": ns.line, "in_hand": True, "sound_s": 40.0, "lead_chunks": 0,
                 "start_frame": self.start_frame, "start_loop": "clip-v2-listen-screen"}
            if now < self.ready_at:
                d.update(shown_drawn_s=0.0, hold_s=float(case.get("hold_cap_s", 1.4)), hold_n=n, hold_per_s=per,
                         hold_wait_s=round(self.ready_at - now, 3), hold_due_s=round(self.ready_at - now, 3))
            else:
                d.update(shown_drawn_s=(n + 1) * 1.12)
            return d

        def recue(body):
            self.recues.append(dict(body, now=round(t["now"], 3)))
            if body.get("pin") or body.get("unpin"):
                return {"ok": True, "recuable": True}
            handed = t["now"] >= self.handed_at
            redraw = handed and bool(body.get("redraw")) and bool(body.get("whole_land"))
            if handed and not redraw:
                return {"ok": True, "recued": False, "recuable": False, "why": "its first chunk is drawn: its start is fixed"}
            clock = body["loop_clock"]
            f = int(round(clock["frame"] + (float(body["expected_t0"]) - float(clock["at"])) * clock["fps"])) % N_LOOP
            self.start_frame = f
            out = {"ok": True, "recued": True, "recuable": True, "anchor": "ro%03d" % (ANCHOR_STEP * round(f / ANCHOR_STEP))}
            if redraw:
                self.redrawn += 1
                out["redrawn"] = 2
                self.ready_at = t["now"] + (n + 1) * per          # drawn again: N + 1 chunks at the card's pace
            return out
        ns._get = state
        ns.recue = recue
        ns.shown_s = lambda: hs._Prepared.shown_s(ns)
        self.prep = ns
        monkeypatch.setattr(hs, "_stall_post", self.player)

    def player(self, body):
        op = body.get("op") or "plain"
        now = self.t["now"]
        self.posts.append(dict(body, op=op, now=round(now, 3)))
        clip = self.c["clip"]
        if op == "plan":
            return {"ok": True, "pick": clip, "frames": int(self.c["clip_frames"]), "fps": 24, "land": True,
                    "lands_in_s": round(self.lands - now, 3)}
        if op == "play":
            self.t["now"] = max(now, 0.0)
            out = {"ok": True, "played": clip, "lands_at": round(self.lands, 3), "land": True,
                   "why": "a wait: %s, then v2-listen-screen frame 0" % clip}
            if self.on:                                     # the player's half, the switch in ITS environment
                out["follow_glass"] = True
                if self.whole and self.whole_in_play:
                    out.update(whole=True, key="clip-v2-listen-screen")
            return out
        if op == "land":
            if self.whole and now < self.lands:
                self.landing = self.lands                    # left only at its end: frame 0 at its end, nothing moves
                return {"ok": True, "lands_at": round(self.lands, 3), "loop_frame": body["loop_frame"], "whole": True,
                        "clip_played_s": round(now, 3), "why": "%s is left only at its end" % clip,
                        **({"follow_glass": True} if self.on else {})}
            self.landing = max(float(body["at"]), now + 0.5)       # a clip left early: she goes to the piece's frame
            self.land_frame = int(body["loop_frame"])
            return {"ok": True, "lands_at": round(self.landing, 3), "loop_frame": body["loop_frame"],
                    "clip_played_s": round(min(now, self.lands), 3)}
        if op == "status":
            la = self.landing
            return {"ok": True, "landed_at": round(la, 3) if la is not None and now >= la else None,
                    "lands_at_now": round(la, 3) if la is not None else None}
        return {"ok": True, "played": None}

    def run(self):
        t = self.t
        waited = hs._wait_drawn(self.prep, cap_s=3.0, chunk_s=1.12, busy=lambda: 0, clock=lambda: t["now"],
                                sleep=lambda dt: t.__setitem__("now", t["now"] + dt))
        self.released = t["now"]
        self.first_picture = self.released + hs._speak_offset_s()
        return waited

    def glass_frame_at_first_picture(self):
        """The listen-loop frame on the glass when the piece's first picture shows (a whole clip: frame 0 at its end)."""
        if self.whole:
            return int(round((self.first_picture - self.lands) * FPS)) % N_LOOP
        return int(round(self.land_frame + (self.first_picture - self.landing) * FPS)) % N_LOOP


# ---- the fault, from his log: red on the base, green with the switch -----------------------------------------------------

@pytest.mark.parametrize("line", sorted(CASES))
def test_the_base_draws_from_the_stale_still(monkeypatch, line):
    """Switch off = today: the start still is the one predicted on arrival, frames away from the glass at f000."""
    w = World(monkeypatch, CASES[line])
    w.run()
    assert [r for r in w.recues if r.get("loop_clock")] == []
    assert w.start_frame == CASES[line]["old_start_frame"]
    assert _gap(w.start_frame, w.glass_frame_at_first_picture()) > 2 * ANCHOR_STEP      # the jump he saw


@pytest.mark.parametrize("line", sorted(CASES))
def test_with_the_switch_the_drawing_starts_on_the_frame_the_glass_is_on(monkeypatch, line):
    c = CASES[line]
    w = World(monkeypatch, c, on=True)
    w.run()
    moved = [r for r in w.recues if r.get("loop_clock")]
    assert len(moved) == 1 and moved[0]["whole_land"] is True and moved[0]["redraw"] is True
    assert moved[0]["now"] == pytest.approx(0.0, abs=0.05)                 # at the play answer, while the clip plays
    assert moved[0]["loop_clock"]["frame"] == 0 and moved[0]["loop_clock"]["at"] == pytest.approx(c["lands_rel"], abs=1e-3)
    assert w.redrawn == 0                       # in all three the play came before the piece was promoted: nothing lost
    assert _gap(w.start_frame, w.glass_frame_at_first_picture()) <= ANCHOR_STEP // 2 + 1
    assert hs._LINE["follow_glass"]["recued"] is True
    # her sound is not held past the clip's own end by the fix (the pause stays the clip)
    assert w.released <= c["lands_rel"] + 0.1


def test_the_sip_case_measured_as_his_page_measures_it(monkeypatch):
    """12:30 r90989-1-p2: off, the drawn start is frame 75 (ro076) over a glass at f000; on, frame 0 (ro000)."""
    c = CASES["r90989-1-p2"]
    off = World(monkeypatch, c)
    off.run()
    hs._LINE.clear()
    on = World(monkeypatch, c, on=True)
    on.run()
    assert off.start_frame == 75 and on.start_frame == 0
    assert on.glass_frame_at_first_picture() in (N_LOOP - 1, 0, 1)


# ---- the late road: a player without the play answer's "whole" (the land answer says it) --------------------------------

def test_the_land_answer_alone_still_moves_the_start_when_the_redraw_fits(monkeypatch):
    c = CASES["r90989-2-p2"]                       # pictures due 2.9 s into a 7.3 s clip: room for a redraw
    w = World(monkeypatch, c, whole_in_play=False, on=True)
    w.run()
    moved = [r for r in w.recues if r.get("loop_clock")]
    assert len(moved) == 1 and moved[0]["now"] > c["promoted_rel"]          # handed by then: redrawn
    assert w.redrawn == 1
    assert _gap(w.start_frame, w.glass_frame_at_first_picture()) <= ANCHOR_STEP // 2 + 1
    assert w.released <= c["lands_rel"] + hs.follow_glass_late_s() + 0.1


def test_the_land_answer_alone_keeps_the_start_when_the_redraw_would_run_long(monkeypatch):
    c = CASES["r96778-0-p3"]                       # four chunks to redraw, 1.5 s before the landing: kept, as today
    w = World(monkeypatch, c, whole_in_play=False, on=True)
    w.run()
    assert [r for r in w.recues if r.get("loop_clock")] == []
    assert "past the landing" in hs._LINE["follow_glass_kept"]
    assert w.start_frame == c["old_start_frame"]


# ---- unchanged: a clip left early, and a piece with no pause ------------------------------------------------------------

def _trace(w):
    return ([{k: v for k, v in p.items() if k != "now"} for p in w.posts], [dict(r) for r in w.recues], w.released,
            w.start_frame)


def test_a_pause_left_early_is_unchanged(monkeypatch):
    c = CASES["r90989-1-p2"]
    off = World(monkeypatch, c, whole=False)
    off.run()
    hs._LINE.clear()
    on = World(monkeypatch, c, whole=False, on=True)
    on.run()
    assert _trace(on) == _trace(off)
    assert [p for p in on.posts if p["op"] == "land"][0]["loop_frame"] == c["old_start_frame"]   # the glass goes to it
    assert "follow_glass" not in hs._LINE and "follow_glass_kept" not in hs._LINE


def test_a_piece_with_no_pause_is_unchanged(monkeypatch):
    c = dict(CASES["r90989-1-p2"], pictures_in_hand_rel=1.5, promoted_rel=0.0)   # a 1.7 s hold: under the 2 s minimum
    runs = []
    for on in (False, True):
        hs._LINE.clear()
        w = World(monkeypatch, c, on=on)
        w.run()
        runs.append(_trace(w))
        assert not [p for p in w.posts if p["op"] in ("plan", "play", "land")]
    assert runs[0] == runs[1]


def test_off_sends_nothing_new_to_the_service(monkeypatch):
    for line in CASES:
        hs._LINE.clear()
        w = World(monkeypatch, CASES[line])
        w.run()
        assert not any("whole_land" in r for r in w.recues)
        assert "follow_glass" not in hs._LINE


# ---- the in-reply silent fill: its clips always run to the anchor ------------------------------------------------------

def test_a_fill_clip_moves_the_start_onto_its_anchor(monkeypatch):
    t = {"now": 10.0}
    recues = []
    prep = types.SimpleNamespace(line="r96778-0-p5", hold_due_s=4.0, hold_wait_s=4.0, hold_n=1, hold_per_s=0.95,
                                 recue=lambda b: recues.append(dict(b)) or {"ok": True, "recued": True, "anchor": "ro000"})
    answer = {"ok": True, "played": "v2-stall-glance", "lands_at": 14.6, "follow_glass": True}
    monkeypatch.setattr(hs, "_stall_post", lambda body: dict(answer))
    hs._inreply_tick(prep, 10.0, 0.0, 2.24, clock=lambda: t["now"], sleep=lambda dt: None)
    moved = [r for r in recues if r.get("loop_clock")]
    assert len(moved) == 1 and moved[0]["loop_clock"]["frame"] == 0 and moved[0]["loop_clock"]["at"] == 14.6
    assert moved[0]["expected_t0"] == pytest.approx(14.6)
    answer.pop("follow_glass")                                          # the player's switch off
    recues.clear()
    prep2 = types.SimpleNamespace(line="r96778-0-p5", hold_due_s=4.0, hold_wait_s=4.0, hold_n=1, hold_per_s=0.95,
                                  recue=lambda b: recues.append(dict(b)) or {"ok": True, "recued": True})
    hs._inreply_tick(prep2, 10.0, 0.0, 2.24, clock=lambda: t["now"], sleep=lambda dt: None)
    assert recues == []                                                   # off: the fill as it is on his Wall


def test_a_fill_clip_too_short_for_the_redraw_keeps_the_start(monkeypatch):
    recues = []
    prep = types.SimpleNamespace(line="r96778-0-p5", hold_due_s=2.0, hold_wait_s=2.0, hold_n=3, hold_per_s=1.16,
                                 recue=lambda b: recues.append(dict(b)) or {"ok": True, "recued": True})
    monkeypatch.setattr(hs, "_stall_post", lambda body: {"ok": True, "played": "v2-stall-glance", "lands_at": 12.5,
                                                         "follow_glass": True})
    hs._inreply_tick(prep, 10.0, 0.0, 4.48, clock=lambda: 10.0, sleep=lambda dt: None)
    assert recues == [] and "past the landing" in hs._LINE["follow_glass_kept"]


# ---- the player's half and the service's half ----------------------------------------------------------------------------

def _twd():
    sys.path.insert(0, str(ROOT / "lib"))
    import tool_work_down  # noqa: PLC0415
    return tool_work_down


def test_the_player_says_whole_only_with_the_switch(monkeypatch):
    twd = _twd()
    rows = {"v2-stall-sip": {"whole": True}, "v2-stall-keys": {}}
    ph = types.SimpleNamespace(seq=types.SimpleNamespace(graph=types.SimpleNamespace(row=lambda k: rows.get(k))))
    for on, pick, want in (("0", "v2-stall-sip", {}),
                           ("1", "v2-stall-sip", {"follow_glass": True, "whole": True, "key": "v2-listen-screen"}),
                           ("1", "v2-stall-keys", {"follow_glass": True})):
        monkeypatch.setenv("HOUSE_STALL_START_FOLLOWS_GLASS", on)
        out = {}
        twd.Stall._whole_note(None, ph, pick, "v2-listen-screen", out)
        assert out == want
    monkeypatch.setenv("HOUSE_STALL_WHOLE", "0")                         # whole clips killed: nothing is whole
    out = {}
    twd.Stall._whole_note(None, ph, "v2-stall-sip", "v2-listen-screen", out)
    assert out == {"follow_glass": True}


def test_the_switch_in_house_speaks_own_environment_also_works(monkeypatch):
    monkeypatch.setenv("HOUSE_STALL_START_FOLLOWS_GLASS", "1")
    c = CASES["r90989-1-p2"]
    w = World(monkeypatch, c, on=False)            # a player that says nothing: the land answer's "whole" road
    w.run()
    assert hs._LINE["follow_glass"]["recued"] is True
    assert _gap(w.start_frame, w.glass_frame_at_first_picture()) <= ANCHOR_STEP // 2 + 1


def test_the_service_redraws_a_whole_landing_without_stall_redraw(monkeypatch):
    """The real Hub (stall_redraw OFF, as on his kit): a handed piece is fixed for a plain re-cue, redrawn from the landing
    for one that carries whole_land."""
    _r = importlib.util.spec_from_file_location("redraw_case_for_follow_glass", ROOT / "tests" / "test_stall_redraw_20261129.py")
    R = importlib.util.module_from_spec(_r)
    _r.loader.exec_module(R)
    hub, clock, card, said = R._own_case(monkeypatch, on=False)
    plate = dict(R.LOOP, frame=0, at=clock.t + 3.0)
    fixed = hub.recue({"line": "P", "loop_clock": plate, "expected_t0": clock.t + 3.0, "redraw": True})
    assert fixed["recued"] is False and "fixed" in fixed["why"]
    moved = hub.recue({"line": "P", "loop_clock": plate, "expected_t0": clock.t + 3.0, "redraw": True, "whole_land": True})
    assert moved["recued"] is True and moved["anchor"] == "ro000" and moved["redrawn"] == 1
    assert int(getattr(hub.sound, "drawn", 0)) == 0 and hub.sound.loop_start_frame == 0
