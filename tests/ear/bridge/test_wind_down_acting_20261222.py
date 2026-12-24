"""b30 12-22: THE WIND-DOWN ACTS (EAR_BRIDGE_WIND_DOWN = 1): the bridge pauses her line for a voice already going, TELLS THE EAR
(POST <ear>/v1/ear/hold, once, own thread, 0.5 s) that this episode is the one that paused her, and the road after is the
existing hold's. The 12-22 15:21:21 case as rows: a 2 s voice, 30.1 dB over the learned echo level, his print 0.555.
Fakes only: no sound, no ports, no brain, no ~/.crissa."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import ear_bridge as eb, mic_hold, mouth_pause, wind_down as wd  # noqa: E402
from crissa_bridge import barge as asr_barge  # noqa: E402

ECHO = -54.5
HIS_WORDS = "I think they just caught the ship."


def flag(now, db=ECHO + 30.1):
    return {"in_use": True, "db": db, "echo_db": ECHO, "basis": "learned", "updated_ts": now}


def drive(secs=2.0, t0=1000.0):
    for i in range(int(secs / 0.05) + 1):
        now = t0 + i * 0.05
        eb._wind_down_tick(now, flag(now))


def own(cls, sim, **kw):
    return {"class": cls, "sim_person": sim, "low_sim": 0.15, "on_air": True, "level_db": -25.0, "floor_db": -54.5,
            "margin_db": 29.5, "echo_margin_db": 17.0, "text": "x", **kw}


def turn(text, o, pid=None):
    return {"text": text, "person_id": pid, "stamp": {"person_id": pid, "voice_emb_sim": o.get("sim_person")},
            "speech_start_ts": 1000.5, "speech_end_ts": 1002.5, "ear_facts": {"episode": "b-1", "looks": [], "own": o}}


class FakeProc:
    pid = 4242


class NoThread:
    def __init__(self, *a, **k):
        self.target, self.args = k.get("target") or (a[1] if len(a) > 1 else None), k.get("args", ())
        NoThread.made.append(self)

    def start(self):
        pass
    made: list = []


@pytest.fixture
def br(monkeypatch):
    rows, calls, tells = [], [], []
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
    monkeypatch.setattr(eb, "_wd_tell_ear", lambda bid, onset: tells.append((bid, onset)))
    monkeypatch.setattr(wd, "fade", lambda pid, **k: calls.append(("fade", pid)) or {"faded": True})
    monkeypatch.setattr(eb, "_WD", wd.Watch())
    monkeypatch.setattr(eb, "schedule_dispatch", lambda *a, **k: calls.append(("dispatch",)))
    monkeypatch.setattr(eb, "session_follow_ok", lambda *a, **k: True)
    monkeypatch.setattr(eb, "_barge_turn_words", lambda t, text: 0)
    monkeypatch.setattr(eb, "_three_word_run", lambda text, m: calls.append(("judge", text)))     # the brain judge: never a real call
    monkeypatch.setattr(eb, "_held_over_eval", lambda text: calls.append(("eval", text)))
    monkeypatch.setattr(eb.held_over, "note", lambda *a, **k: calls.append(("held_over.note",)) or None)
    eb._WD_LAST.clear()
    eb._WD_LAST.update(bid="b-1", onset=999.1, at=999.1)
    mic_hold.HOLD.clear()
    mouth_pause.PAUSE.clear()
    asr_barge.STATE.cur = {}
    monkeypatch.setattr(asr_barge.STATE, "_turn", {"text": "her answer's turn", "meta": {}})    # a turn to go on with
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "1")
    monkeypatch.delenv("EAR_BRIDGE_WIND_DOWN_EAR_TAGS", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_WIND_DOWN_UNKNOWN", raising=False)
    tok = eb._cancel_token
    yield rows, calls, tells
    assert eb._cancel_token == tok                          # the cancel token never moves
    mic_hold.HOLD.clear()
    mouth_pause.PAUSE.clear()


def acted(br):
    drive()
    return br


# ---------------------------------------------------------------- the 15:21 case, acting
def test_1521_case_fade_pause_hold_tag_once_token_unchanged(br):
    rows, calls, tells = br
    drive()
    wdr = [r for r in rows if r["event"] == "wind_down"]
    assert len(wdr) == 1 and wdr[0]["act"] == "paused" and wdr[0]["over_db"] == pytest.approx(30.1, abs=0.2)
    assert calls.index(("fade", 4242)) < calls.index(("pause", "wind_down", "b-1"))
    assert not [c for c in calls if c[0] == "abort"]
    cur = mic_hold.HOLD.current()
    assert cur["state"] == "held" and cur["why"] == "wind_down" and cur["id"] == "b-1"
    assert tells == [("b-1", 999.1)]                          # the ear is told once, with the voice's own id and onset
    drive(t0=1010.0)
    assert tells == [("b-1", 999.1)]                          # one pause per line


def test_the_tell_is_a_thread_it_never_blocks_the_pause(monkeypatch):
    NoThread.made.clear()
    monkeypatch.setattr(eb.threading, "Thread", NoThread)
    eb._wd_tell_ear("b-1", 5.0)
    assert len(NoThread.made) == 1 and NoThread.made[0].target is eb._wd_tell_run and NoThread.made[0].args == ("b-1", 5.0)


def test_the_tell_is_one_post_with_id_why_onset_and_a_half_second_limit(monkeypatch):
    rows, seen = [], {}
    monkeypatch.setattr(eb, "_log", lambda ev: rows.append(dict(ev)))

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"ok": True, "how": "live"}).encode()

    def fake(req, timeout=None):
        seen.update(url=req.full_url, body=json.loads(req.data), timeout=timeout, method=req.get_method())
        return R()
    monkeypatch.setattr(eb.urllib.request, "urlopen", fake)
    eb._wd_tell_run("b-9", 12.5)
    assert seen["url"].endswith("/v1/ear/hold") and seen["method"] == "POST" and seen["timeout"] == 0.5
    assert seen["body"] == {"id": "b-9", "why": "wind_down", "onset_ts": 12.5}
    t = [r for r in rows if r["event"] == "wind_down_tag"]
    assert len(t) == 1 and t[0]["ok"] is True and t[0]["how"] == "live"


# ---------------------------------------------------------------- (a) his words
def test_a_his_words_are_routed_by_the_hold_road(br):
    rows, calls, tells = br
    drive()
    o = own("HIS", 0.555)
    t = turn(HIS_WORDS, o, pid="user")
    eb._mic_hold_turn(t, HIS_WORDS, 1003.0, {}, True, "user", {})
    r = [x for x in rows if x["event"] == "mic_hold_turn"]
    assert len(r) == 1 and r[0]["act"] in ("pass", "join", "aside", "judge") and r[0]["why"] != "another_voice"
    assert not [x for x in rows if x["event"] == "wind_down_unknown_voice"]
    out = [x for x in rows if x["event"] == "wind_down_outcome"]
    assert len(out) == 1 and out[0]["route"] != "unknown_voice" and out[0]["action"] != "unknown_voice"


# ---------------------------------------------------------------- (b) no words
def test_b_no_words_the_end_report_is_a_blip_and_her_line_goes_on(br):
    rows, calls, tells = br
    drive()
    got = eb.barge_from_ear({"phase": "end", "id": "b-1", "turn": False, "why": "no_utterance", "cut_why": mic_hold.CUT_WHY})
    assert got["ok"] is True
    out = [x for x in rows if x["event"] == "wind_down_outcome"]
    assert len(out) == 1 and out[0]["route"] == "no_words"
    assert [x for x in rows if x["event"] == "mic_hold_blip"]
    assert mic_hold.HOLD.current()["state"] == "blip"          # not stuck 'held'
    assert got["next"] == "resume" and asr_barge.STATE.cur.get("state") == "resume"


# ---------------------------------------------------------------- (c) a low print: resume, not guidance
def test_c_yeah_at_a_low_print_resumes_at_once_by_the_backchannel_road_and_says_so(br, monkeypatch):
    """'Yeah.' is a backchannel: the existing road resumes her line at once (the verdict is not needed); the outcome row says so."""
    rows, calls, tells = br
    drive()
    asides = []
    monkeypatch.setattr(asr_barge.STATE, "aside", lambda why, now=None, wait_s=None: asides.append(why) or True)
    t = turn("Yeah.", own("UNMATCHED", 0.137, why="sim_not_low"))
    assert eb._mic_hold_turn(t, "Yeah.", 1003.0, {}, True, "user", {}) is True
    assert asides == ["mic hold: backchannel"] and ("dispatch",) not in calls
    out = [x for x in rows if x["event"] == "wind_down_outcome"]
    assert len(out) == 1 and out[0]["action"] == "backchannel" and out[0]["to_her"] is False


def test_c_unmatched_low_print_words_resume_and_are_not_guidance(br, monkeypatch):
    rows, calls, tells = br
    drive()
    asides = []
    monkeypatch.setattr(asr_barge.STATE, "aside", lambda why, now=None, wait_s=None: asides.append(why) or True)
    o = own("UNMATCHED", 0.137, why="sim_not_low")
    t = turn("Could you pass the salt over here?", o)
    assert eb._mic_hold_turn(t, "Could you pass the salt over here?", 1003.0, {}, True, "user", {}) is True
    assert asides == ["mic hold: another_voice"]                # her line goes on (the aside / resume road)
    assert ("dispatch",) not in calls                           # never routed as his guidance
    assert mic_hold.HOLD.current()["state"] == "aside"
    assert [c for c in calls if c[0] == "held_over.note"] == [("held_over.note",)]       # the no-hold road: noted as said over her
    assert not [t_ for t_ in rows if t_["event"] == "heard_over_to_her"]
    out = [x for x in rows if x["event"] == "wind_down_outcome"]
    assert len(out) == 1 and out[0]["action"] == "unknown_voice" and out[0]["to_her"] is False
    assert [x for x in rows if x["event"] == "wind_down_unknown_voice"][0]["class"] == "UNMATCHED"


def test_c_nobody_resumes_too(br, monkeypatch):
    rows, calls, tells = br
    drive()
    monkeypatch.setattr(asr_barge.STATE, "aside", lambda *a, **k: True)
    t = turn("I'm sorry.", own("NOBODY", 0.086))
    assert eb._mic_hold_turn(t, "I'm sorry.", 1003.0, {}, True, "user", {}) is True
    assert [x for x in rows if x["event"] == "wind_down_outcome"][0]["action"] == "unknown_voice"


def test_c_her_name_or_a_stop_word_is_never_undone(br, monkeypatch):
    rows, calls, tells = br
    drive()
    monkeypatch.setattr(asr_barge.STATE, "aside", lambda *a, **k: True)
    t = turn("Crissa, stop.", own("UNMATCHED", 0.10))
    assert eb._mic_hold_turn(t, "Crissa, stop.", 1003.0, {}, True, "user", {}) is False       # the hold's pass road
    assert not [x for x in rows if x["event"] == "wind_down_unknown_voice"]


def test_c_the_mixed_band_print_is_routed_as_any_held_voice(br):
    rows, calls, tells = br
    drive()
    t = turn("That sounds right to me.", own("UNMATCHED", 0.33))
    eb._mic_hold_turn(t, "That sounds right to me.", 1003.0, {}, True, "user", {})
    assert not [x for x in rows if x["event"] == "wind_down_unknown_voice"]


def test_c_switch_route_leaves_the_words_on_the_hold_road(br, monkeypatch):
    rows, calls, tells = br
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN_UNKNOWN", "route")
    drive()
    t = turn("Could you pass the salt over here?", own("UNMATCHED", 0.137))
    eb._mic_hold_turn(t, "Could you pass the salt over here?", 1003.0, {}, True, "user", {})
    assert not [x for x in rows if x["event"] == "wind_down_unknown_voice"]


def test_c_a_first_frame_hold_is_never_touched_by_the_verdict(br):
    rows, calls, tells = br
    mic_hold.HOLD.start("b-2", onset_ts=1.0, at=time.time(), answer=None, turn={})       # why = "" (not a wind-down hold)
    t = turn("Could you pass the salt over here?", own("UNMATCHED", 0.137))
    eb._mic_hold_turn(t, "Could you pass the salt over here?", 1003.0, {}, True, "user", {})
    assert not [x for x in rows if x["event"] == "wind_down_unknown_voice"]


# ---------------------------------------------------------------- (d) the tell fails
@pytest.mark.parametrize("how", ["raise", "not_ok", "slow"])
def test_d_a_failed_tell_is_one_row_and_the_hold_ends_as_a_blip(br, monkeypatch, how):
    rows, calls, tells = br
    drive()

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"ok": False, "how": "unknown", "why": "no such episode"}).encode()

    def fake(req, timeout=None):
        if how == "not_ok":
            return R()
        raise TimeoutError("timed out") if how == "slow" else OSError("refused")
    monkeypatch.setattr(eb.urllib.request, "urlopen", fake)
    eb._wd_tell_run("b-1", 999.1)
    tag = [r for r in rows if r["event"] == "wind_down_tag"]
    assert len(tag) == 1 and tag[0]["ok"] is False
    assert mic_hold.HOLD.current()["state"] == "blip"       # nothing left 'held'
    out = [x for x in rows if x["event"] == "wind_down_outcome"]
    assert len(out) == 1 and out[0]["route"] == "no_words"
    assert [x for x in rows if x["event"] == "mic_hold_blip"]
    assert not [c for c in calls if c[0] == "abort"]         # she is not cancelled: the line resumes by the barge road


# ---------------------------------------------------------------- switches
def test_report_and_zero_no_tell_no_pause(br, monkeypatch):
    rows, calls, tells = br
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "report")
    drive()
    assert tells == [] and calls == [] and [r["act"] for r in rows if r["event"] == "wind_down"] == ["would"]
    rows.clear()
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN", "0")
    drive(t0=1010.0)
    assert tells == [] and calls == [] and rows == []


def test_ear_tags_kill_refuses_to_pause(br, monkeypatch):
    rows, calls, tells = br
    monkeypatch.setenv("EAR_BRIDGE_WIND_DOWN_EAR_TAGS", "0")
    drive()
    assert tells == [] and calls == []
    assert [r["act"] for r in rows if r["event"] == "wind_down"] == ["blocked"]


def test_a_failing_act_is_today_not_a_stuck_pause(br, monkeypatch):
    rows, calls, tells = br
    monkeypatch.setattr(eb, "_wd_tell_ear", lambda b, o: (_ for _ in ()).throw(RuntimeError("x")))
    drive()                                                   # the tick catches it: one error row, no exception
    assert [r["act"] for r in rows if r["event"] == "wind_down"][-1] in ("error", "paused")


def test_the_limits_that_bound_a_pause_are_named():
    assert mouth_pause.max_s() == 30.0 and mic_hold.HELD_MAX_S == 45.0
    assert wd.tag_timeout_s() == 0.5 and wd.unknown_mode() == "resume"


# ---------------------------------------------------------------- FOLLOW-UP 12-22 evening: the own-voice gate refuses a held turn
def _paused_hold(monkeypatch, why_hold=None):
    """A wind-down pause as `_wind_down_act` makes it, with the mouth_pause record the stubbed pause_mouth does not write."""
    drive()
    mouth_pause.PAUSE.start("b-1", why="wind_down", at=time.time(), token=eb._cancel_token, pid=4242)


def test_the_old_gate_site_alone_left_the_hold_held_and_wrote_no_outcome(br, monkeypatch):
    """(a)-(d) BEFORE the fix: the gate's `_barge_aside` resumes her line (b) but the hold stays 'held' (a), no outcome row (c),
    nothing counted (d)."""
    rows, calls, tells = br
    monkeypatch.setattr(eb, "HOLD_SETTLE_ON_ASIDE", False)     # b30 12-23 R8: the aside now settles a hold; this pins today's act (switch 0)
    _paused_hold(monkeypatch)
    eb._barge_aside(True, "no voice at the echo level (own verdict)")
    assert asr_barge.STATE.snapshot()["state"] == "resume"
    assert mouth_pause.PAUSE.settle("resume", "b-1", due=True, now=time.time()) == "go_on"      # (b) resumed, not a cancel
    assert mic_hold.HOLD.current()["state"] == "held"                                           # (a) the hole
    assert not [r for r in rows if r["event"] == "wind_down_outcome"]                           # (c) the hole
    assert eb._WD.disarmed_until == 0.0 and not eb._WD._noword                                  # (d) the hole


def test_a_refused_wind_down_hold_ends_as_a_blip_with_the_outcome_and_the_count(br, monkeypatch):
    rows, calls, tells = br
    _paused_hold(monkeypatch)
    eb._barge_aside(True, "no voice at the echo level (own verdict)")
    eb._hold_refused()
    assert mic_hold.HOLD.current()["state"] == "blip"
    out = [r for r in rows if r["event"] == "wind_down_outcome"]
    assert len(out) == 1 and out[0]["action"] == "refused_nobody" and out[0]["to_her"] is False
    assert len(eb._WD._noword) == 1
    assert [r for r in rows if r["event"] == "mic_hold_blip" and r["next"] == "refused_nobody"]
    assert mouth_pause.PAUSE.settle("resume", "b-1", due=True, now=time.time()) == "go_on"


def test_a_refused_first_frame_hold_ends_as_a_blip_too_and_writes_no_wind_down_row(br):
    rows, calls, tells = br
    mic_hold.HOLD.start("b-2", onset_ts=1.0, at=time.time(), answer=None, turn={})      # the first-frame hold (why "")
    eb._hold_refused()
    assert mic_hold.HOLD.current()["state"] == "blip"
    assert not [r for r in rows if r["event"] == "wind_down_outcome"]
    assert len(mic_hold.HOLD._blips) == 1                                               # counted toward the hold's own disarm


def test_no_hold_held_nothing_happens(br):
    rows, calls, tells = br
    eb._hold_refused()
    assert rows == [] and mic_hold.HOLD.current() == {}


def test_two_refused_pauses_in_60s_disarm_the_wind_down(br, monkeypatch):
    rows, calls, tells = br
    for i in range(2):
        mic_hold.HOLD.clear()
        mouth_pause.PAUSE.clear()
        asr_barge.STATE.cur = {}
        t0, row = 1000.0 + 30 * i, None
        for k in range(int(2.0 / 0.05) + 1):
            row = row or eb._wind_down_tick(t0 + k * 0.05, flag(t0 + k * 0.05, ))
        assert row
        eb._hold_refused()
        eb._WD.fired_lines.clear()                              # the next line (one pause per line)
    out = [r for r in rows if r["event"] == "wind_down_outcome"]
    assert len(out) == 2 and out[1].get("disarmed_s") == wd.DISARM_S


def test_an_unknown_voice_outcome_counts_toward_the_disarm_too(br, monkeypatch):
    rows, calls, tells = br
    drive()
    monkeypatch.setattr(asr_barge.STATE, "aside", lambda *a, **k: True)
    t = turn("Could you pass the salt over here?", own("UNMATCHED", 0.137))
    eb._mic_hold_turn(t, "Could you pass the salt over here?", 1003.0, {}, True, "user", {})
    assert len(eb._WD._noword) == 1


def test_the_gate_site_calls_the_refusal_ender():
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text()
    i = src.index('own_verdict.gate(t, text, exempt_fn=lambda: _own_exempt(t, text), log=_log) == "refuse"')
    assert "_hold_refused()" in src[i:i + 500]


def test_a_wind_down_outcome_with_no_count_does_not_disarm():
    w = wd.Watch()
    w.ep = {"id": "x", "at": 1.0, "act": "paused", "done": False}
    w.outcome(2.0, route="judge", action="STOP", to_her=True)
    assert not w._noword
