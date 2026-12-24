"""(b26, 2026-12-05, HELD START FIXES; share RESULT-20261205-held-start-and-512.md) The drawing service's half of his
reading r96778-1 (14:07:45): the first reading piece p5 waited 7.3 s for its pictures and the piece after it lost the
small-decoder mark. Model-free REPLAYS of that reply: his own log's arrivals, sound lengths and chunk times
(tests/fixtures/flashhead-held-start-r96778-1-20261205.json) drive the service's real Hub on a fake clock, with a STUB
drawer on the processor (it keeps a decoder and a state, and each chunk costs what his log says that chunk cost on that
decoder). No card, no model, no port, no unit.

  H1  HOUSE_FLASHHEAD_SIZED_HOLD_QUIET   a sized hold whose card went quiet after it was set is re-sized (N <= 1);
  H2  HOUSE_FLASHHEAD_PRIME_IDLE_ONLY    no idle quiet-lead prime while a next piece waits (+ a log line for every prime);
  H4  HOUSE_FLASHHEAD_REPLY_LIGHT_HEARD  reply_light keeps a piece of the marked reply that arrives just after the piece
                                         before it was heard (p6, 1.72 s after p5's sound ended).
Every switch off = today (pinned), and a line with no hold draws the same pictures in the same order with them on."""
from __future__ import annotations

import base64
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("flashhead_service_held", ROOT / "scripts" / "flashhead-service.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)
FX = json.loads((ROOT / "tests" / "fixtures" / "flashhead-held-start-r96778-1-20261205.json").read_text(encoding="utf-8"))

SR, FPS, SLICE = 24000, 25.0, 28
CHUNK = SLICE / FPS
T = 1796497660.0                                 # 14:07:40 EST; every time below is T + seconds
P4, P5, P6 = "r96778-1-p4", "r96778-1-p5", "r96778-1-p6"
SWITCHES = ("sized_hold_quiet", "prime_idle_only", "reply_light_heard")
FC = json.loads((ROOT / "tests" / "fixtures" / "flashhead-held-start-false-contested-20261205.json").read_text(encoding="utf-8"))
# his service as it ran at 14:07 (service.json + the unit's env, read 12-05 14:4x): the parts the replay touches
HIS = dict(quiet_lead_chunks=1, prime_quiet_lead=True, warm_start=True, join_lines=False, tail_chunks=2,   # loop tails: 2
           busy_until_heard=True, join_first_only=True, light_fallback=True, light_head_chunks=2, busy_reqs=0,
           light_head_ahead_s=1.6, decoder_start="full", queued_ahead=True, first_piece_hold=True, sized_hold=True,
           light_stay=True, dead_line=True, ahead_guard=True, reply_light=True, light_losing=True, decoder_sync=True,
           idle_s=1.5, full_first=False, sized_hold_total_s=0.0, hold_forecast_worst=False)      # (12-19 sentence start: off = the recorded service) the recorded 12-05 service: before FULL FIRST (12-19), whose light head is the only light a line gets
QUIET_FULL, QUIET_SMALL = 1.20, 0.93             # an unlogged chunk at 512 on a quiet card (this reply's own times)


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def _fh(event=None, line=None):
    return [e for e in FX["flashhead"] if (event is None or e["event"] == event) and (line is None or e.get("line") == line)]


def _logged_costs(events=None):
    """(line, ci) -> (decoder, draw_s) as his log drew it; the decoder read off the service's own events before the chunk."""
    cur, out = {}, {}
    for e in (FX["flashhead"] if events is None else events):
        ev, line = e["event"], e.get("line")
        if ev == "warm_start_used":
            cur[line] = e["route"]
        elif ev in ("light_head", "light_fallback", "reply_light"):
            cur[line] = "small"
        elif ev == "light_head_end":
            cur[line] = "full"
        elif ev == "chunk_done":
            out[(line, e["ci"])] = (cur.get(line, "full"), float(e["draw_s"]))
    return out


LOGGED = _logged_costs()


def _hs(line):
    return next(r for r in FX["house_speak"] if r["fh_line"] == line)


def _sound(seconds, ends=()):
    """Her sound: loud, with 0.35 s of quiet before each sentence end house-speak marked (the fallback's quiet moments)."""
    a = np.full(int(round(seconds * SR)), 3000, "<i2")
    for e in ends:
        i, j = int(round((e - 0.35) * SR)), int(round(e * SR))
        a[max(0, i):max(0, j)] = 0
    return a


class Rig:
    """The service's Hub, its drawer thread replayed as work_once does it (split at the draw so arrivals land inside a
    chunk), and a stub house-speak: feeds, /line/end, /line/state polls and /line/schedule at the times of his log."""

    def __init__(self, start, size=512, costs=None, **cfg):
        self.clock = Clock(start)
        self.hub = S.Hub(FPS, SLICE, size, None, {**S.DEFAULTS, "fast_vae": False, **HIS, **cfg}, clock=self.clock)
        self.hub.ready = True
        self.hub.warm[("", "small")] = ("small", "warm", 0)      # his warm starts, made at boot
        self.hub.primed = ""                                     # the drawer holds the prime drawn after the line before
        self.decoder = "full"
        self.state = ("full", "base", 0)
        self.trace = []           # (start, end, kind, line, ci, decoder, cost)
        self.pics = {}            # line -> [(k, payload)] in the order stored
        self.ext = []             # (t, seq, fn)
        self.speak = {}           # line -> stub house-speak's wait
        self.costs = dict(LOGGED if costs is None else costs)
        self.default = {"full": QUIET_FULL, "small": QUIET_SMALL}

    # -- the outside world -----------------------------------------------------------------------------------------------
    def at(self, t, fn):
        self.ext.append((t, len(self.ext), fn))

    def stream(self, line, first_at, seconds, pace, est_s=None, ends=(), end_after=0.1):
        """A prepared piece's sound, posted as house-speak posts it: rows of 0.25 s of wall time, made at `pace` x real time."""
        a = _sound(seconds, ends)
        step = 0.25 * pace
        n = int(np.ceil(seconds / step))
        for i in range(n):
            lo, hi = int(round(i * step * SR)), int(round(min(seconds, (i + 1) * step) * SR))
            body = {"line": line, "unscheduled": True, "sr": SR,
                    "rows": [[round(i * step, 4), base64.b64encode(a[lo:hi].tobytes()).decode("ascii")]]}
            if i == 0 and est_s is not None:
                body["est_s"] = est_s
            self.at(first_at + 0.25 * i, lambda b=body: self.hub.feed(b))
        self.at(first_at + 0.25 * n + end_after, lambda: self.hub.end({"line": line, "sound_s": seconds}))

    def waits(self, line, start, schedule_after=0.005, t0_after=0.15, cap_s=3.0, fixed=None):
        """Stub house-speak (_wait_drawn, HS:3715): poll /line/state every 50 ms from `start`; go when one shown chunk is in
        hand and no hold, or at its ready cap + the hold's hold_s; then /line/schedule (fixed=(at, t0) pins it to the log)."""
        self.speak[line] = {"start": start, "cap_s": cap_s, "hold_s": None, "decided": None, "after": schedule_after,
                            "t0_after": t0_after, "fixed": fixed}
        if fixed:
            self.at(fixed[0], lambda: self._schedule(line, fixed[1]))

    def _schedule(self, line, t0):
        self.hub.schedule({"line": line, "t0": t0})
        self.trace.append((self.clock(), self.clock(), "schedule", line, None, None, round(t0, 3)))

    def _polls(self):
        for line, w in self.speak.items():
            if w["decided"] is not None or self.clock() < w["start"] or w["fixed"]:
                continue
            st = self.hub.line_state(line)
            if not st.get("in_hand"):
                continue
            if w["hold_s"] is None and st.get("hold_s") is not None:
                w["hold_s"] = float(st["hold_s"])
            held = st.get("hold_n") is not None
            ready = (not held) and float(st.get("shown_drawn_s") or 0.0) >= CHUNK - 1e-6
            capped = self.clock() >= w["start"] + w["cap_s"] + (w["hold_s"] or 0.0)
            if ready or capped:
                w["decided"] = self.clock()
                w["why"] = "drawn" if ready else "cap"
                go, t0 = self.clock() + w["after"], self.clock() + w["t0_after"]
                self.at(go, lambda ln=line, t0=t0: self._schedule(ln, t0))

    # -- the drawer --------------------------------------------------------------------------------------------------------
    def _cost(self, line, ci, dec):
        got = self.costs.get((line, ci))
        if got is not None and got[0] == dec:
            return got[1]
        return self.default[dec]

    def _start(self, job):
        """What work_once does before the draw; returns (cost, finish)."""
        hub = self.hub
        if job.get("prime"):
            self.state = (self.decoder, "base", 0)
            cost = float(hub.draw_s[-1]) if hub.draw_s else self.default[self.decoder]     # one chunk, as the last one cost
            return cost * int(job["chunks"]), ("prime", None, None, lambda: hub.primed_done(""))
        if job.get("next"):
            cur = (self.decoder, self.state)
            if job["reset"]:
                st = (self.decoder, job["line"], 0)
                if job.get("warm") is not None:
                    st = (self.decoder, job["line"], 0)
            else:
                st = job["state"]
            dec = st[0]
            if job.get("use"):
                dec = job["use"]
            cost = self._cost(job["line"], job["ci"], dec)
            new = (dec, job["line"], job["ci"] + 1)
            payload = "%s|%d|%s" % (job["line"], job["ci"], dec)

            def fin():
                self.decoder, self.state = cur
                hub.store_next(job["line"], job["ci"], [payload.encode()] * SLICE, cost, job.get("sound"), new,
                               dec=dec)
                self._kept(job["line"], job["ci"], payload)
            return cost, ("next", job["line"], job["ci"], fin, dec)
        if job.get("restore") is not None:
            self.decoder = job["restore"][0]
        if job.get("use"):
            self.decoder = job["use"]
        dec = self.decoder
        cost = self._cost(job["line"], job["ci"], dec)
        payload = "%s|%d|%s" % (job["line"], job["ci"], dec)

        def fin():
            self.state = (dec, job["line"], job["ci"] + 1)
            hub.store(job["line"], job["ci"], [payload.encode()] * SLICE, cost, sound=job.get("sound"), dec=dec)
            self._kept(job["line"], job["ci"], payload)
        return cost, ("main", job["line"], job["ci"], fin, dec)

    def _kept(self, line, ci, payload):
        self.pics.setdefault(line, []).append((ci, payload))

    def run(self, until, tick=0.01):
        busy = None                                    # (end, kind, line, ci, finish, decoder, start)
        while self.clock() < until:
            if busy is None:
                job = self.hub.next_job()
                if job is not None:
                    cost, info = self._start(job)
                    kind, line, ci, fin = info[:4]
                    dec = info[4] if len(info) > 4 else self.decoder
                    busy = (self.clock() + cost, kind, line, ci, fin, dec, self.clock(), cost)
                    continue
            pend = sorted(self.ext)
            t_ext = pend[0][0] if pend else float("inf")
            t_draw = busy[0] if busy is not None else float("inf")
            t_poll = self.clock() + 0.05
            t_next = min(t_ext, t_draw, t_poll, until)
            if busy is None:
                t_next = min(t_next, self.clock() + tick)
            self.clock.t = max(self.clock.t, t_next)
            if busy is not None and self.clock() >= busy[0] - 1e-9:
                end, kind, line, ci, fin, dec, began, cost = busy
                busy = None
                fin()
                self.trace.append((began, end, kind, line, ci, dec, round(cost, 3)))
            while self.ext and sorted(self.ext)[0][0] <= self.clock() + 1e-9:
                item = sorted(self.ext)[0]
                self.ext.remove(item)
                try:
                    item[2]()
                except S.BadRequest:
                    pass
            self._polls()
        return self


def _said(monkeypatch):
    said = []
    monkeypatch.setattr(S, "say", lambda ev, **kw: said.append(dict(kw, event=ev, at=None)))
    return said


def replay(monkeypatch, until=90.0, **switches):
    """Reply r96778-1 from p4's arrival (14:07:45.6) to `until`: p4, p5 (the reading's first piece), and with until past
    121.9 p6. Returns (rig, said) with each say() stamped with the replay clock."""
    said = []
    rig = Rig(T + 65.5, **switches)
    monkeypatch.setattr(S, "say", lambda ev, **kw: said.append(dict(kw, event=ev, at=round(rig.clock() - T, 3))))
    hs4, hs5, hs6 = _hs(P4), _hs(P5), _hs(P6)
    rig.stream(P4, T + 65.612, hs4["pieces"][-1][3], hs4["pocket_pace"], est_s=round(hs4["chars"] / 16.5, 2))
    rig.waits(P4, T + 65.612, fixed=(T + 68.763, T + 68.91))                      # p4's own start is as logged
    ends5 = [p[3] for p in hs5["pieces"]]
    rig.stream(P5, T + 72.99, ends5[-1], hs5["pocket_pace"], est_s=round(hs5["chars"] / 16.5, 2), ends=ends5)
    rig.at(T + 73.005, lambda: rig.hub.recue({"line": P5, "pin": True}))         # the stall's ask (logged recue_pin)
    rig.waits(P5, T + 72.99, schedule_after=0.424, t0_after=0.733)                # the land release, as logged at 80.29
    if until > 121.9:
        ends6 = [p[3] for p in hs6["pieces"]]
        rig.stream(P6, T + 121.949, ends6[-1], hs6["pocket_pace"], est_s=round(hs6["chars"] / 16.5, 2), ends=ends6)
        rig.waits(P6, T + 121.949, schedule_after=0.005, t0_after=0.148)
    rig.run(T + until)
    return rig, said


def _ev(said, name, line=None):
    return [e for e in said if e["event"] == name and (line is None or e.get("line") == line)]


def _between(rig, a, b):
    return [r for r in rig.trace if a - 1e-6 <= r[0] < b - 1e-6]


# ---- the fixture is his log ----------------------------------------------------------------------------------------------

def test_the_fixture_holds_his_p5_gap_one_chunk_long_with_nothing_logged_in_it():
    done = next(e for e in _fh("line_done", P4))
    prom = next(e for e in _fh("next_line_promoted", P5))
    assert prom["chunks_ready"] == 0
    gap = prom["t"] - done["t"]
    assert gap == pytest.approx(1.267, abs=0.002)
    assert [e for e in FX["flashhead"] if done["t"] < e["t"] < prom["t"]] == []     # the drawer was busy, and said nothing
    held = next(e for e in _fh("held_for_pictures", P5))
    assert held["n"] == 3 and held["held_s"] == pytest.approx(7.302) and "4 chunks" in held["why"]
    assert _hs(P5)["drawn_wait_s"] == pytest.approx(7.3)
    assert "beside" not in next(e for e in _fh("line", P6))                         # p6 came as a new line, not beside p5
    p5_end = next(r for r in FX["player"] if r.get("line") == P5 and r.get("event") == "line_closed")["own_end"]
    assert next(e for e in _fh("line", P6))["arrived_at"] - p5_end == pytest.approx(1.724, abs=0.002)


# ---- today, replayed: the replay draws what his log drew --------------------------------------------------------------------

def test_off_the_replay_reproduces_his_p5_hold_and_SHOWS_the_prime_between_p4s_end_and_p5s_promotion(monkeypatch):
    rig, said = replay(monkeypatch)
    sh = _ev(said, "sized_hold", P5)
    assert len(sh) == 1 and sh[0]["n"] == 3 and sh[0]["at"] == pytest.approx(72.99, abs=0.01)
    done = _ev(said, "line_done", P4)[0]["at"]
    prom = _ev(said, "next_line_promoted", P5)[0]["at"]
    assert done == pytest.approx(74.70, abs=0.05)                                    # p4's six chunks end as logged
    jobs = [(r[2], r[3]) for r in _between(rig, T + done, T + prom)]
    assert jobs == [("prime", None)], jobs                                          # THE PRIME: the one job in the gap
    pr = _ev(said, "prime_quiet_lead")
    assert pr and pr[-1]["after"] == P4 and pr[-1]["next"] == P5                    # and now it is logged, with who waited
    assert prom - done == pytest.approx(rig.trace[[r[2] for r in rig.trace].index("prime")][6], abs=0.06)
    held = _ev(said, "held_for_pictures", P5)
    assert len(held) == 1 and held[0]["n"] == 3                                      # never re-sized: 1 + 3 chunks or the cap
    assert rig.speak[P5]["decided"] - T == pytest.approx(80.29, abs=0.35)           # his log: house-speak went at 80.29


# ---- H2: no prime while a next piece waits -------------------------------------------------------------------------------

def _h2_ok(rig, said):
    done = _ev(said, "line_done", P4)[0]["at"]
    prom = _ev(said, "next_line_promoted", P5)[0]["at"]
    assert [r for r in _between(rig, T + done, T + prom + 1e-3) if r[2] == "prime"] == []
    assert prom - done < 0.05
    return prom


def test_h2_red_without_it_the_prime_takes_a_chunk_before_p5(monkeypatch):
    rig, said = replay(monkeypatch)
    with pytest.raises(AssertionError):
        _h2_ok(rig, said)


def test_h2_green_with_it_p5_is_promoted_at_p4s_end_and_its_wait_is_a_chunk_shorter(monkeypatch):
    off, _ = replay(monkeypatch)
    rig, said = replay(monkeypatch, prime_idle_only=True)
    _h2_ok(rig, said)
    assert rig.speak[P5]["decided"] < off.speak[P5]["decided"] - 0.9
    assert not [e for e in _ev(said, "prime_quiet_lead") if e.get("next")]          # no prime with a piece waiting
    assert _ev(said, "warm_start_used", P5)                                         # p5 still starts warm


def test_h2_on_an_idle_drawer_still_primes_and_says_so(monkeypatch):
    said = _said(monkeypatch)
    for on in (False, True):
        hub = S.Hub(FPS, SLICE, 448, None, dict(S.DEFAULTS, quiet_lead_chunks=1, prime_quiet_lead=True,
                                                prime_idle_only=on), clock=Clock(100.0))
        hub.ready = True
        job = hub.next_job()
        assert job is not None and job.get("prime") is True, on
    assert len(_ev(said, "prime_quiet_lead")) == 2 and _ev(said, "prime_quiet_lead")[0]["next"] is None


# ---- H1: the sized hold is re-sized once the card is quiet ---------------------------------------------------------------

def _h1_ok(rig, said):
    q = _ev(said, "sized_hold_quiet", P5)
    assert len(q) == 1 and q[0]["n_was"] == 3 and q[0]["n"] == 1 and q[0]["last_draw_s"] < 0.95
    held = _ev(said, "held_for_pictures", P5)
    assert len(held) == 1 and held[0]["n"] == 1 and "2 chunks are in hand" in held[0]["why"]
    return held[0]["at"]


def test_h1_red_without_it_p5_waits_for_four_chunks_after_the_card_went_quiet(monkeypatch):
    rig, said = replay(monkeypatch)
    fast = [r for r in rig.trace if r[3] == P5 and r[2] == "main" and r[6] < 0.95]
    assert fast and fast[0][4] == 1                                                  # its first chunk: 0.91 s, the card quiet
    with pytest.raises(AssertionError):
        _h1_ok(rig, said)


def test_h1_green_with_it_the_hold_ends_at_two_chunks_and_p5_goes_on_about_2_5_s_sooner(monkeypatch):
    off, _ = replay(monkeypatch)
    rig, said = replay(monkeypatch, sized_hold_quiet=True)
    end = _h1_ok(rig, said)
    two = [r for r in rig.trace if r[3] == P5 and r[2] == "main" and r[4] == 2][0][1]
    assert end - (two - T) < 0.1                                                     # at the poll after its 2nd chunk
    assert off.speak[P5]["decided"] - rig.speak[P5]["decided"] > 2.0


def test_h1_and_h2_together(monkeypatch):
    off, _ = replay(monkeypatch)
    rig, said = replay(monkeypatch, sized_hold_quiet=True, prime_idle_only=True)
    _h1_ok(rig, said)
    _h2_ok(rig, said)
    assert off.speak[P5]["decided"] - rig.speak[P5]["decided"] > 3.0


def test_h1_on_a_card_that_stays_contested_keeps_its_n(monkeypatch):
    """The same reply on a card that stays busy (every unlogged and logged chunk of p5 at p4's 1.47 s): nothing is quiet."""
    said = []
    rig = Rig(T + 65.5, sized_hold_quiet=True)
    rig.costs = {k: (d, max(c, 1.47)) for k, (d, c) in LOGGED.items()}
    rig.default = {"full": 1.6, "small": 1.47}
    monkeypatch.setattr(S, "say", lambda ev, **kw: said.append(dict(kw, event=ev)))
    hs4, hs5 = _hs(P4), _hs(P5)
    rig.stream(P4, T + 65.612, hs4["pieces"][-1][3], hs4["pocket_pace"], est_s=3.44)
    rig.waits(P4, T + 65.612, fixed=(T + 68.763, T + 68.91))
    rig.stream(P5, T + 72.99, hs5["pieces"][-1][3], hs5["pocket_pace"], est_s=40.67)
    rig.waits(P5, T + 72.99, schedule_after=0.424, t0_after=0.733)
    rig.run(T + 90.0)
    assert not _ev(said, "sized_hold_quiet")
    held = _ev(said, "held_for_pictures", P5)
    assert held and held[0]["n"] == 3


# ---- H4: the reply's small decoder holds for the piece that comes just after the one before was heard ---------------------

def _h4_ok(rig, said):
    assert _ev(said, "reply_light_set", P5)                                         # p5 fell behind and went small (logged)
    j = _ev(said, "reply_light_heard", P6)
    assert len(j) == 1 and j[0]["beside"] == P5 and j[0]["gap_s"] == pytest.approx(1.72, abs=0.3)
    assert _ev(said, "reply_light", P6) and not _ev(said, "light_head_end", P6)
    p6 = [r for r in rig.trace if r[3] == P6 and r[2] == "main"]
    assert len(p6) >= 6 and all(r[5] == "small" for r in p6), [(r[4], r[5]) for r in p6]
    assert not _ev(said, "light_losing", P6)


def test_h4_red_without_it_p6_drops_the_mark_goes_back_to_full_and_falls_behind(monkeypatch):
    rig, said = replay(monkeypatch, until=131.0)
    assert _ev(said, "light_head_end", P6)
    assert any(r[5] == "full" for r in rig.trace if r[3] == P6 and r[2] == "main")
    with pytest.raises(AssertionError):
        _h4_ok(rig, said)


def test_h4_green_with_it_p6_stays_on_the_small_decoder(monkeypatch):
    """(b30 12-19) the 12-05 rule, pinned with HOUSE_FLASHHEAD_FULL_FIRST off: with it on, p6 is handed back to the full decoder once its pictures in hand cover the full decoder's loss."""
    rig, said = replay(monkeypatch, until=131.0, reply_light_heard=True, full_first=False)
    _h4_ok(rig, said)


def test_h4_his_next_turn_is_not_grouped(monkeypatch):
    """The same reply name later than reply_light_gap_s after her last sound: a fresh start, the mark dropped (as today)."""
    said = _said(monkeypatch)
    clock = Clock(1000.0)
    hub = S.Hub(FPS, SLICE, 512, None, dict(S.DEFAULTS, light_fallback=True, light_head_chunks=2, busy_reqs=0,
                                            reply_light=True, reply_light_heard=True), clock=clock)
    hub.feed({"line": "r5-0-p3", "t0": 1000.0, "sr": SR, "rows": [[1000.0, base64.b64encode(_sound(2.0).tobytes()).decode()]]})
    hub.end({"line": "r5-0-p3", "sound_s": 2.0})
    hub.reply_light = "r5-0"
    for gap, grouped in ((2.4, True), (2.6, False)):
        prev = hub.sound
        prev.reported = True
        clock.t = prev.wall_end() + gap
        hub.feed({"line": "r5-0-p%d" % (4 if grouped else 5), "unscheduled": True, "sr": SR,
                  "rows": [[0.0, base64.b64encode(_sound(2.0).tobytes()).decode()]]})
        assert (getattr(hub.sound, "beside", None) == prev.line) is grouped, gap
        hub.end({"line": hub.sound.line, "sound_s": 2.0})
        hub.schedule({"line": hub.sound.line, "t0": clock.t})
    assert len(_ev(said, "reply_light_heard")) == 1


# ---- a line with NO hold: the same pictures, in the same order, with the switches on ----------------------------------------

def _no_hold(monkeypatch, **sw):
    """A reply on a quiet card at 448 (full 0.90 s, small 0.67 s): a clause on the air, a long piece queued beside it."""
    said = []
    rig = Rig(T, size=448, **sw)
    rig.costs = {}
    rig.default = {"full": 0.90, "small": 0.67}
    monkeypatch.setattr(S, "say", lambda ev, **kw: said.append(dict(kw, event=ev)))
    rig.stream("r7-0-p1", T + 0.2, 3.4, 3.8, est_s=3.4)
    rig.waits("r7-0-p1", T + 0.2, schedule_after=0.005, t0_after=0.3)
    rig.stream("r7-0-p2", T + 2.5, 20.0, 3.8, est_s=20.0, ends=(4.0, 9.0, 14.0, 20.0))
    rig.waits("r7-0-p2", T + 2.5, schedule_after=0.005, t0_after=0.3)
    rig.run(T + 40.0)
    return rig, said


def test_no_hold_the_frames_and_chunk_order_are_byte_identical_with_the_switches_on(monkeypatch):
    off, s_off = _no_hold(monkeypatch)
    on, s_on = _no_hold(monkeypatch, **{k: True for k in SWITCHES})
    assert not _ev(s_off, "sized_hold") and not _ev(s_on, "sized_hold")
    assert off.pics and off.pics == on.pics
    lines = lambda r: [(x[2], x[3], x[4], x[5]) for x in r.trace if x[2] in ("main", "next")]  # noqa: E731
    assert lines(off) == lines(on)


def test_no_hold_a_lone_line_is_byte_identical_with_the_switches_on(monkeypatch):
    out = []
    for sw in ({}, {k: True for k in SWITCHES}):
        said = []
        monkeypatch.setattr(S, "say", lambda ev, **kw: said.append(dict(kw, event=ev)))
        rig = Rig(T, size=448, **sw)
        rig.costs, rig.default = {}, {"full": 0.90, "small": 0.67}
        rig.at(T + 0.1, lambda r=rig: r.hub.feed({"line": "r8-0-p1", "t0": T + 3.0, "sr": SR, "rows": [
            [T + 3.0, base64.b64encode(_sound(6.0, (3.0, 6.0)).tobytes()).decode()]]}))
        rig.at(T + 0.2, lambda r=rig: r.hub.end({"line": "r8-0-p1", "sound_s": 6.0}))
        rig.run(T + 15.0)
        out.append((rig.pics, [(x[2], x[3], x[4], x[5]) for x in rig.trace]))
    assert out[0][0] and out[0] == out[1]


# ---- the switches are dark --------------------------------------------------------------------------------------------------

def test_the_three_switches_are_are_off_in_code_read_from_env_and_ship_on_as_on_his_wall():
    for k in SWITCHES:
        assert S.DEFAULTS[k] is False, k
    env = {"HOUSE_FLASHHEAD_SIZED_HOLD_QUIET": "1", "HOUSE_FLASHHEAD_PRIME_IDLE_ONLY": "1",
           "HOUSE_FLASHHEAD_REPLY_LIGHT_HEARD": "1"}
    cfg = S.load_config("/nonexistent.json", env=env)
    assert all(cfg[k] is True for k in SWITCHES)
    assert S.DEFAULTS["sized_hold_quiet_n"] == 1 and S.DEFAULTS["sized_hold_quiet_s"] == pytest.approx(0.95)
    assert S.DEFAULTS["reply_light_gap_s"] == pytest.approx(2.5)
    name = next(n for n in ("crissa-wall-defaults.json", "crissa-wall-defaults.json") if (ROOT / "config" / n).exists())
    shipped = (ROOT / "config" / name).read_text(encoding="utf-8")        # (the kit's own name for it, for the layer's check)
    shipped_env = json.loads(shipped)["env"]       # (fold4) 26 ships them ON: his Wall has run them since window A' + B (the code defaults stay off)
    for k in env:
        assert str(shipped_env.get(k)) == "1", k


# ---- H1, V2 (15:1x ruling, relief-valve finding 2): "contested" per decoder and face size --------------------------------------
# At 512 the FULL decoder takes 1.16-1.22 s on a QUIET card; the old 1.0 s line called that contested and held the first
# long piece of three readings 3 chunks for nothing (13:57 p3, 12-04 p24 / p32: share DESIGN-20261205-relief-valve.md
# finding 2). The truly contested one (14:07 p4, light decoder 1.44-1.48 s while her brain wrote) must stay contested.

def replay_window(monkeypatch, name, until_after=14.0, **switches):
    """One FC window: the short piece before (arriving on an idle service, scheduled as his log scheduled it) and the
    reading's long piece arriving beside it; the stub house-speak goes for the long piece when it may."""
    w = FC["windows"][name]
    ev = w["flashhead"]
    first = lambda e, ln: next(x for x in ev if x["event"] == e and x.get("line") == ln)   # noqa: E731
    a, b = w["before"], w["held"]
    t_a, t_b = first("line", a)["arrived_at"], first("line", b)["arrived_at"]
    sch = first("scheduled", a)
    hs_a, hs_b = w["house_speak"]
    said = []
    rig = Rig(t_a - 0.05, costs=_logged_costs(ev), **switches)
    monkeypatch.setattr(S, "say", lambda e, **kw: said.append(dict(kw, event=e, at=round(rig.clock() - t_b, 3))))
    rig.stream(a, t_a, hs_a["pieces"][-1][3], hs_a["pocket_pace"], est_s=round(hs_a["chars"] / 16.5, 2))
    rig.waits(a, t_a, fixed=(sch["t"], sch["first_sound_heard_at"]))
    ends = [p[3] for p in hs_b["pieces"]]
    rig.stream(b, t_b, ends[-1], hs_b["pocket_pace"], est_s=round(hs_b["chars"] / 16.5, 2), ends=ends)
    rig.waits(b, t_b, schedule_after=0.005, t0_after=0.148)
    rig.run(t_b + until_after)
    return rig, said, w


FALSE = (("1357-p3", 1.16), ("1204-p24", 1.22), ("1204-p32", 1.21))


def test_v2_the_fixture_holds_three_false_contested_holds_at_512_on_a_full_chunk():
    for name, last in FALSE:
        w = FC["windows"][name]
        sh = [e for e in w["flashhead"] if e["event"] == "sized_hold" and e["line"] == w["held"]]
        assert len(sh) == 1 and sh[0]["n"] == 3 and ("took %.2f s" % last) in sh[0]["why"], name
        held = [e for e in w["flashhead"] if e["event"] == "held_for_pictures" and e["line"] == w["held"]]
        assert held and held[0]["n"] == 3 and held[0]["held_s"] > 5.0, name
        cfg = [e for e in FX["flashhead"] if e["event"] == "config"]
        assert not cfg or all(e["size"] == 512 for e in cfg)


@pytest.mark.parametrize("name,last", FALSE)
def test_v2_red_off_the_replay_holds_the_reading_piece_three_chunks_on_a_quiet_full_chunk(monkeypatch, name, last):
    rig, said, w = replay_window(monkeypatch, name)
    sh = _ev(said, "sized_hold", w["held"])
    assert len(sh) == 1 and sh[0]["n"] == 3 and "contested" in sh[0]["why"], sh
    lastr = float(sh[0]["why"].split("took ")[1].split(" s")[0])
    assert 1.0 <= lastr < 1.3                                       # a quiet full chunk at 512 (his log: %.2f) % last
    held = _ev(said, "held_for_pictures", w["held"])
    assert held and held[0]["n"] == 3


@pytest.mark.parametrize("name,last", FALSE)
def test_v2_green_on_no_three_chunk_hold_and_the_piece_goes_sooner(monkeypatch, name, last):
    off, _, w = replay_window(monkeypatch, name)
    rig, said, _ = replay_window(monkeypatch, name, sized_hold_quiet=True)
    assert not [e for e in _ev(said, "sized_hold", w["held"]) if e["n"] >= 2], _ev(said, "sized_hold", w["held"])
    assert not [e for e in _ev(said, "held_for_pictures", w["held"]) if e["n"] >= 2]
    b = w["held"]
    assert rig.speak[b]["decided"] is not None and off.speak[b]["decided"] is not None
    assert off.speak[b]["decided"] - rig.speak[b]["decided"] > 2.0, (off.speak[b], rig.speak[b])


def test_v2_1407_p4_the_truly_contested_piece_still_reads_contested_and_p5_is_not_held_three_chunks(monkeypatch):
    rig, said = replay(monkeypatch, sized_hold_quiet=True)
    sh4 = _ev(said, "sized_hold", P4)
    assert len(sh4) == 1 and "light" in sh4[0]["why"] and sh4[0]["n"] == 1            # its own first chunk: 1.44 s on light
    sh5 = _ev(said, "sized_hold", P5)
    assert len(sh5) == 1 and "contested" in sh5[0]["why"] and "light" in sh5[0]["why"]   # set while she wrote: 1.47 s
    held = _ev(said, "held_for_pictures", P5)
    assert len(held) == 1 and held[0]["n"] == 1                                      # re-sized once the card went quiet


def _hub(size=512, **cfg):
    hub = S.Hub(FPS, SLICE, size, None, dict(S.DEFAULTS, sized_hold_quiet=True, fast_vae=False, **cfg), clock=Clock(100.0))
    hub.draw_at = 100.0
    return hub


def test_v2_the_lines_per_decoder_and_size():
    hub = _hub()
    assert hub._busy_line("full", "contested") == pytest.approx(1.22 * 1.10)
    assert hub._busy_line("light", "own") == pytest.approx(0.96 * 1.10)
    assert hub._busy_line("light", "quiet") == pytest.approx(0.96 * 1.10)
    for last, dec, want in ((1.16, "full", False), (1.27, "full", False), (1.85, "full", True), (0.94, "light", False),
                            (1.44, "light", True), (1.47, "light", True)):
        hub.draw_s, hub.draw_dec = [last], dec
        assert hub._card_contested()[0] is want, (last, dec)
    h448 = _hub(448)
    assert h448._busy_line("full", "contested") == pytest.approx(0.91 * 1.10)
    low = _hub(384)                                                   # 12-19 (VALVE HONEST): the Low rung has quiet times too, SCALED from the 448 bench
    assert low._busy_line("full", "contested") == pytest.approx(0.64 * 1.10)   # (not measured on the card yet: owed)
    assert low._busy_line("light", "own") == pytest.approx(0.49 * 1.10) and low._busy_line("light", "quiet") == pytest.approx(0.49 * 1.10)
    old = _hub(320)                                                   # no dial at this size: the old lines
    assert old._busy_line("full", "contested") == pytest.approx(1.0)
    assert old._busy_line("light", "own") == pytest.approx(0.95) and old._busy_line("light", "quiet") == pytest.approx(0.95)
    off = S.Hub(FPS, SLICE, 512, None, dict(S.DEFAULTS), clock=Clock(100.0))   # switch off: today's 1.0 s, any decoder
    off.draw_at, off.draw_s, off.draw_dec = 100.0, [1.16], "full"
    assert off._card_contested()[0] is True


def test_v2_the_decoder_is_the_drawers_own_word():
    hub = _hub()
    for given, want in (("small", "light"), ("full", "full"), ("light", "light")):
        hub._note_dec(given)
        assert hub.draw_dec == want
    hub.light_now = True
    hub._note_dec(None)
    assert hub.draw_dec == "light"                                      # no word from the drawer: what the service believes
    src = (ROOT / "scripts" / "flashhead-service.py").read_text(encoding="utf-8")
    assert src.count('dec=getattr(drawer, "decoder", None)') == 1 and "dec=dec)" in src   # work_once hands it on


def test_v2_brain_dial_dark_reads_a_stub_never_a_port(monkeypatch):
    def no_net(*a, **k):
        raise AssertionError("a test reached a port")
    monkeypatch.setattr(S.urllib.request, "urlopen", no_net)
    started = []
    monkeypatch.setattr(S.threading, "Thread", lambda *a, **k: started.append(k.get("name")) or type(
        "T", (), {"start": lambda self: None})())
    hub = _hub()
    assert S.DEFAULTS["sized_hold_brain"] is False and hub._brain_writing() is None
    hub.draw_s, hub.draw_dec = [1.28], "full"                          # between the quiet top (1.22) and the line (1.34)
    assert hub._card_contested()[0] is False
    on = _hub(sized_hold_brain=True)
    on.draw_s, on.draw_dec = [1.28], "full"
    assert on._brain_writing() is None and on._card_contested()[0] is False      # no url, no stub: chunk time alone
    for n, want in ((2, True), (0, False)):
        on.brain_busy_fn = lambda n=n: n
        assert on._card_contested()[0] is want, n
    assert started == []                                              # no busy_url: no poller
    _hub(sized_hold_brain=True, busy_url="http://127.0.0.1:8000/v1/loads")
    assert started == ["brain-load"]                                  # with one: the read-only poller (stubbed here)
    env = S.load_config("/nonexistent.json", env={"HOUSE_FLASHHEAD_SIZED_HOLD_BRAIN": "1"})
    assert env["sized_hold_brain"] is True


@pytest.mark.parametrize("name,last", FALSE)
def test_v2_red_v1_lines_with_the_switch_on_but_no_dial_at_512_still_hold_three_chunks(monkeypatch, name, last):
    """The V1 build of this switch (re-size only, the 1.0 / 0.95 s lines): the hold is still SET at n = 3."""
    rig, said, w = replay_window(monkeypatch, name, sized_hold_quiet=True, sized_hold_quiet_s_full_512=0,
                                 sized_hold_quiet_s_light_512=0)
    sh = _ev(said, "sized_hold", w["held"])
    assert len(sh) == 1 and sh[0]["n"] == 3
