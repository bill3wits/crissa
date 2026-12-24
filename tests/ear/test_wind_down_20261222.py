"""b30 12-22: WIND DOWN on a sustained, loud-enough voice (wind_down.py + the bridge wiring). Fakes only: no sound, no
ports, no brain, no ~/.crissa. Level and time from the mic flag decide; the existing judge gives the verdict."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import ear_bridge as eb, mic_hold, mouth_pause, wind_down as wd  # noqa: E402
from crissa_bridge import barge as asr_barge  # noqa: E402

ECHO = -54.5


def flag(now, db=-30.0, echo=ECHO, in_use=True, basis="learned", age=0.0):
    return {"in_use": in_use, "db": db, "echo_db": echo, "basis": basis, "updated_ts": now - age}


def run(w, t0, secs, **kw):
    """Feed the flag every 50 ms for `secs`; the first decision row, or None."""
    n = int(secs / 0.05) + 1
    for i in range(n):
        now = t0 + i * 0.05
        st = kw.pop("state_fn", None)
        row = w.feed(now, flag(now, **kw.get("fl", {})), line_key=kw.get("key", 1), in_scope=kw.get("scope", True),
                     facing=kw.get("facing"), facing_ts=(now if kw.get("facing") is not None else None))
        if row:
            return row, now - t0
    return None, None


# ---------------------------------------------------------------- pure logic
def test_sustained_and_loud_acts_at_09():
    row, at = run(wd.Watch(), 1000.0, 2.0)
    assert row and 0.9 <= at <= 0.96
    assert row["over_db"] == pytest.approx(24.5, abs=0.1) and row["facing"] is None


def test_a_dip_resets_the_clock():
    w = wd.Watch()
    for i in range(14):                                         # 0.7 s loud
        now = 1000 + i * 0.05
        assert w.feed(now, flag(now), line_key=1, in_scope=True) is None
    now = 1000 + 14 * 0.05
    assert w.feed(now, flag(now, db=-50.0), line_key=1, in_scope=True) is None   # one frame under the bar
    row = None
    for i in range(15, 40):
        now = 1000 + i * 0.05
        row = row or w.feed(now, flag(now), line_key=1, in_scope=True)
        if row:
            assert now - (1000 + 15 * 0.05) >= 0.9 - 1e-6
    assert row


def test_room_talk_and_her_own_leftover_never_act():
    assert run(wd.Watch(), 1000.0, 5.0, fl={"db": ECHO + 12})[0] is None
    assert run(wd.Watch(), 1000.0, 5.0, fl={"db": ECHO + 7})[0] is None
    assert run(wd.Watch(), 1000.0, 5.0, fl={"db": ECHO + 15.9})[0] is None
    assert run(wd.Watch(), 1000.0, 5.0, fl={"db": ECHO + 16.0})[0] is not None


@pytest.mark.parametrize("fl", [{"basis": "learning"}, {"basis": "off_air"}, {"echo": None}, {"in_use": False}])
def test_no_learned_level_no_evidence(fl):
    assert run(wd.Watch(), 1000.0, 5.0, fl=fl)[0] is None


def test_stale_flag_never_acts():
    w = wd.Watch()
    for i in range(80):
        now = 1002 + i * 0.05                                   # the flag was written at 1000 and never refreshed
        assert w.feed(now, flag(1000.0), line_key=1, in_scope=True) is None


def test_facing_fresh_acts_at_045_stale_at_09():
    row, at = run(wd.Watch(), 1000.0, 2.0, facing=True)
    assert row and 0.45 <= at <= 0.51 and row["facing"] is True
    # a fact older than 2 s counts as not facing
    w = wd.Watch()
    got = None
    for i in range(40):
        now = 1000 + i * 0.05
        got = got or w.feed(now, flag(now), line_key=1, in_scope=True, facing=True, facing_ts=now - 2.5)
        if got:
            assert now - 1000 >= 0.9 - 1e-6
    assert got and got["facing"] is False


def test_facing_switch_off_and_false_fact(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN_FACING", "0")
    row, at = run(wd.Watch(), 1000.0, 2.0, facing=True)
    assert row and at >= 0.9
    monkeypatch.delenv("EAR_BRIDGE_WIND_DOWN_FACING")
    row, at = run(wd.Watch(), 1000.0, 2.0, facing=False)
    assert row and at >= 0.9 and row["facing"] is False


def test_one_per_line_and_next_line_again():
    w = wd.Watch()
    assert run(w, 1000.0, 2.0, key=7)[0]
    assert run(w, 1003.0, 2.0, key=7)[0] is None
    assert run(w, 1006.0, 2.0, key=8)[0]


def test_out_of_scope_never_acts():
    assert run(wd.Watch(), 1000.0, 3.0, scope=False)[0] is None


def test_disarm_after_two_no_word_episodes():
    w = wd.Watch()
    for k, t in ((1, 1000.0), (2, 1010.0)):
        assert run(w, t, 2.0, key=k)[0]
        w.mark_acted("paused")
        out = w.outcome(t + 3, no_words=True)
        assert out["action"] == "no_words"
    assert out["disarmed_s"] == wd.DISARM_S
    assert run(w, 1020.0, 3.0, key=3)[0] is None
    assert run(w, 1075.0, 3.0, key=4)[0] is not None       # 60 s on it is armed again


def test_no_words_in_report_does_not_disarm():
    w = wd.Watch()
    for k, t in ((1, 1000.0), (2, 1010.0), (3, 1020.0)):
        assert run(w, t, 2.0, key=k)[0]
        w.outcome(t + 3, no_words=True)
    assert w.disarmed_until == 0.0


def test_mode_zero_consults_nothing(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "0")

    class Boom(dict):
        def get(self, *a):
            raise AssertionError("flag consulted")
    w = wd.Watch()
    assert w.feed(1.0, Boom(), line_key=1, in_scope=True) is None


def test_mode_parsing(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_WIND_DOWN", raising=False)
    assert wd.mode() == "report"
    for v, want in (("1", "1"), ("on", "1"), ("0", "0"), ("off", "0"), ("report", "report"), ("junk", "report")):
        monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", v)
        assert wd.mode() == want


def test_outcome_once_and_to_her():
    w = wd.Watch()
    assert w.outcome(1.0, route="judge", action="IGNORE") is None
    assert run(w, 1000.0, 2.0)[0]
    o = w.outcome(1005.0, route="judge", action="IGNORE", to_her=wd.to_her_from_judge("IGNORE"))
    assert o["to_her"] is False and o["route"] == "judge"
    assert w.outcome(1006.0, route="judge", action="STOP") is None
    assert wd.to_her_from_judge("STOP") is True and wd.to_her_from_judge("") is None


# ---------------------------------------------------------------- the fade
SINKS = (
    "Sink Input #41\n\tVolume: front-left: 65536 / 100% / 0.00 dB\n\tProperties:\n\t\tapplication.process.id = \"500\"\n"
    "Sink Input #42\n\tVolume: front-left: 52428 /  80% / -5.81 dB\n\tProperties:\n\t\tapplication.process.id = \"777\"\n")


class Runner:
    def __init__(self, listing=SINKS):
        self.calls, self.listing = [], listing

    def __call__(self, args, timeout):
        self.calls.append(list(args))
        return self.listing if args[:1] == ["list"] else ""


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_fade_steps_in_order_within_bound():
    r, c = Runner(), Clock()
    out = wd.fade(777, ms=180, run=r, sleep=c.sleep, clock=c.now, pids={777})
    sets = [a for a in r.calls if a[0] == "set-sink-input-volume"]
    assert out["faded"] and 4 <= len(sets) <= 6
    assert all(a[1] == "42" for a in sets)                       # its own sink input, never the sink
    vols = [int(a[2].rstrip("%")) for a in sets]
    assert vols == sorted(vols, reverse=True) and vols[0] < 80 and vols[-1] == 0
    assert c.t * 1000 <= 180 + 60
    assert not any(a[0] == "set-sink-volume" for a in r.calls)


def test_fade_stream_not_found_is_no_fade():
    r, c = Runner(), Clock()
    out = wd.fade(999, ms=180, run=r, sleep=c.sleep, clock=c.now, pids={999})
    assert out == {**out, "faded": False, "why": "no_stream"}
    assert [a[0] for a in r.calls] == ["list"] and c.t == 0.0


def test_fade_zero_ms_makes_no_call():
    r = Runner()
    assert wd.fade(777, ms=0, run=r, pids={777})["faded"] is False
    assert r.calls == []


def test_fade_never_raises():
    def bad(a, t):
        raise RuntimeError("x")
    assert wd.fade(777, ms=180, run=bad, pids={777})["faded"] is False


# ---------------------------------------------------------------- the bridge wiring (fakes)
class FakeProc:
    pid = 4242


@pytest.fixture
def bridge(monkeypatch):
    rows, calls = [], []
    monkeypatch.setattr(eb, "_log", lambda ev: rows.append(dict(ev)))
    monkeypatch.setattr(eb, "_speak_proc", FakeProc())
    monkeypatch.setattr(eb, "_speaking", True)
    monkeypatch.setattr(eb, "_dispatch_busy", True)
    monkeypatch.setattr(eb, "barge_scope", lambda: (True, "her_line"))
    monkeypatch.setattr(eb, "hear_session_open", lambda: True)
    monkeypatch.setattr(eb, "_barge_keep_session", lambda t: None)
    monkeypatch.setattr(eb, "_wd_facing_poll", lambda now: None)
    monkeypatch.setattr(eb, "pause_mouth", lambda why, bid: calls.append(("pause", why, bid)) or True)
    monkeypatch.setattr(eb, "abort_mouth", lambda why: calls.append(("abort", why)))
    monkeypatch.setattr(wd, "fade", lambda pid, **k: calls.append(("fade", pid)) or {"faded": True})
    monkeypatch.setattr(eb, "_WD", wd.Watch())
    eb._WD_LAST.clear()
    eb._WD_LAST.update(bid="b-1", onset=1.0, at=1.0)
    mic_hold.HOLD.clear()
    mouth_pause.PAUSE.clear()
    asr_barge.STATE.cur = {}
    monkeypatch.setattr(eb, "_wd_tell_ear", lambda bid, onset: None)   # the tell itself: tests/ear/bridge/test_wind_down_acting_20261222.py
    tok = eb._cancel_token
    yield rows, calls
    assert eb._cancel_token == tok                              # the cancel token never moves
    mic_hold.HOLD.clear()
    mouth_pause.PAUSE.clear()


def drive(secs=1.5, t0=1000.0):
    for i in range(int(secs / 0.05) + 1):
        now = t0 + i * 0.05
        eb._wind_down_tick(now, flag(now))


def test_report_mode_row_and_no_act(bridge, monkeypatch):
    rows, calls = bridge
    monkeypatch.delenv("EAR_BRIDGE_WIND_DOWN", raising=False)
    drive()
    wdr = [r for r in rows if r["event"] == "wind_down"]
    assert len(wdr) == 1 and wdr[0]["act"] == "would" and wdr[0]["line"] == "answer"
    assert {"sustain_s", "db", "echo_db", "over_db", "facing", "chars"} <= set(wdr[0])
    assert calls == [] and mic_hold.HOLD.current() == {}


def test_mode_one_pauses_once_and_starts_a_hold(bridge, monkeypatch):
    rows, calls = bridge
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "1")
    drive()
    assert [c for c in calls if c[0] == "pause"] == [("pause", "wind_down", "b-1")]
    assert calls.index(("fade", 4242)) < calls.index(("pause", "wind_down", "b-1"))
    assert not [c for c in calls if c[0] == "abort"]
    cur = mic_hold.HOLD.current()
    assert cur["state"] == "held" and cur["why"] == "wind_down" and cur["id"] == "b-1"
    assert asr_barge.STATE.cur.get("cut_why") == mic_hold.CUT_WHY      # the existing road takes the words
    assert [r for r in rows if r["event"] == "wind_down"][0]["act"] == "paused"
    drive(t0=1010.0)                                                   # one per line, and now a hold is in flight
    assert len([c for c in calls if c[0] == "pause"]) == 1


def test_mode_one_blocked_while_the_ear_does_not_tag(bridge, monkeypatch):
    rows, calls = bridge
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "1")
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN_EAR_TAGS", "0")        # the kill (the tell is built; default on)
    drive()
    assert calls == []
    assert [r for r in rows if r["event"] == "wind_down"][0]["act"] == "blocked"


def test_mode_zero_nothing(bridge, monkeypatch):
    rows, calls = bridge
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "0")
    drive()
    assert rows == [] and calls == []


def test_scope_refusals(bridge, monkeypatch):
    rows, calls = bridge
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "1")
    monkeypatch.setattr(eb, "hear_session_open", lambda: False)
    drive()
    monkeypatch.setattr(eb, "hear_session_open", lambda: True)
    monkeypatch.setattr(eb, "_speak_proc", None)
    drive(t0=1010.0)
    monkeypatch.setattr(eb, "_speak_proc", FakeProc())
    mic_hold.HOLD.start("h", onset_ts=1.0, at=__import__("time").time(), answer=None, turn={})
    drive(t0=1020.0)
    assert rows == [] and calls == []


def test_announce_line_is_in_scope(bridge, monkeypatch):
    rows, calls = bridge
    monkeypatch.setattr(eb, "_dispatch_busy", False)
    drive()
    assert [r for r in rows if r["event"] == "wind_down"][0]["line"] == "announce"


@pytest.mark.parametrize("how,kw,expect", [
    ("route", dict(route="pass", action="her_name", to_her=True), ("pass", True)),
    ("judge_stop", dict(route="judge", action="STOP", to_her=True), ("judge", True)),
    ("judge_ignore", dict(route="judge", action="IGNORE", to_her=False), ("judge", False)),
    ("no_words", dict(no_words=True), ("no_words", None)),
])
def test_outcome_row_written(bridge, how, kw, expect):
    rows, calls = bridge
    drive()
    eb._wd_outcome(**kw)
    out = [r for r in rows if r["event"] == "wind_down_outcome"]
    assert len(out) == 1 and out[0]["route"] == expect[0] and out[0]["to_her"] is expect[1]
    eb._wd_outcome(**kw)
    assert len([r for r in rows if r["event"] == "wind_down_outcome"]) == 1


def test_ignore_resumes_from_the_sentence_top(bridge, monkeypatch):
    """After the wind-down hold, a 'not to me' (IGNORE) is the mouth_pause 'went on' road: the cut line says again from
    the top of its sentence, and no cancel is made."""
    rows, calls = bridge
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "1")
    drive()
    mouth_pause.PAUSE.start("b-1", why="wind_down", at=1.0, token=eb._cancel_token, pid=4242)
    assert mouth_pause.PAUSE.go_on("judge IGNORE") and mouth_pause.PAUSE.wait(lambda: True, 0.1) == "go_on"
    assert mouth_pause.rest_from_sentence_top("One. Two three. Four.", "One.") == "Two three. Four."
    assert mouth_pause.rest_from_sentence_top("One. Two three.", "One. Tw") == "One. Two three."
    eb._wd_outcome(route="judge", action="IGNORE", to_her=False)
    assert [r for r in rows if r["event"] == "wind_down_outcome"][0]["to_her"] is False
    assert not [c for c in calls if c[0] == "abort"]


def test_facing_poll_reads_presence_at_most_once_a_second(monkeypatch):
    import time as _t
    seen = []
    monkeypatch.setattr(eb, "_get", lambda url, timeout=3.0: seen.append(url) or {"facing": {"ok": True, "ts": 5.0}})
    monkeypatch.setattr(eb, "_WD_FACING", {"ok": None, "ts": None, "asked": 0.0})
    eb._wd_facing_poll(100.0)
    eb._wd_facing_poll(100.4)                                   # inside the second: no new ask
    for _ in range(40):
        if eb._WD_FACING["ok"] is not None:
            break
        _t.sleep(0.025)
    assert eb._WD_FACING["ok"] is True and eb._WD_FACING["ts"] == 5.0 and len(seen) == 1
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN_FACING", "0")
    eb._wd_facing_poll(200.0)
    _t.sleep(0.1)
    assert len(seen) == 1
