"""b30 12-18 A HOLD PAUSES HER VOICE, NOT HER WORK (mouth_pause.py; EAR_BRIDGE_MIC_HOLD_KEEPS_WORK, default 0) and WORDS
OVER HER WORK (EAR_BRIDGE_WORDS_OVER_WORK, default 0 | report | 1). Found on a live deal run: the mic hold judged remarks to
the room right and still lost the work, because it stopped her voice with abort_mouth, whose moved cancel token ends the
turn's brain call and its tool rounds. With the switch on the hold pauses the line instead; the cut record's outcome either
lets the line go on from the top of its sentence (no "Go on." turn) or makes today's cancel. Fakes only: no voice, no
player, no brain; the voice process is a `sleep` in its own session."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import barge, mouth_pause, mic_hold, tool_work  # noqa: E402

LINE = "The first sentence is here. The second sentence follows it."


def _ev(events, name):
    return [e for e in events if e.get("event") == name]


# ── the module alone ─────────────────────────────────────────────────────────────────────────────────────────────────
def test_switches_default_off():
    assert mouth_pause.on({}) is False
    assert mouth_pause.on({"EAR_BRIDGE_MIC_HOLD_KEEPS_WORK": "1"}) is True
    assert mouth_pause.words_over_work({}) == "0"
    assert mouth_pause.words_over_work({"EAR_BRIDGE_WORDS_OVER_WORK": "report"}) == "report"
    assert mouth_pause.words_over_work({"EAR_BRIDGE_WORDS_OVER_WORK": "1"}) == "1"
    assert mouth_pause.max_s({}) == 30.0


def test_rest_from_the_top_of_the_sentence_she_was_in():
    r = mouth_pause.rest_from_sentence_top
    assert r(LINE, "") == LINE                                         # cut in the first sentence: all of it again
    assert r(LINE, "The first sentence is here.") == "The second sentence follows it."
    assert r(LINE, "The first sentence") == LINE                       # words, not a whole sentence: from its top
    assert r(LINE, LINE) == ""                                          # all said: nothing again
    assert r(LINE, "Something else.") == LINE


def test_settle_maps_the_cut_record():
    p = mouth_pause.Pause()
    p.start("b1", why="mic_hold", at=time.time(), token=3, pid=11)
    now = time.time()
    assert p.settle("cut", "b1", due=False, now=now) is None
    assert p.settle("resume", "b1", due=False, now=now) is None          # going on waits for the resume's quiet
    assert p.settle("resume", "b1", due=True, now=now) == "go_on"
    for st in ("took", "dropped", "lost"):
        assert p.settle(st, "b1", due=False, now=now) == "cancel"
    assert p.settle("cut", "b2", due=False, now=now) == "cancel"         # another cut replaced it
    assert p.settle("cut", "b1", due=False, now=now + 31) == "cancel"    # the cap


def test_the_cut_record_tells_its_changes():
    b = barge.Barge()
    seen = []
    b.on_change = lambda snap: seen.append(snap["state"])
    b.note_turn({"person_id": "p1"}, "bau")
    b.cut("b1", answering=True, now=100.0)
    b.aside("aside", now=100.0, wait_s=3.0)
    assert seen == ["resume"]
    assert b.went_on("her paused line goes on") is True and b.cur["state"] == "resumed"
    b.cut("b2", answering=True, now=200.0)
    b.took("turn")
    assert seen[-1] == "took"
    b.cut("b3", answering=True, now=300.0)
    assert b.due(300.0 + barge.END_WAIT_S + 1, busy=False) == "lost" and seen[-1] == "lost"


# ── the bridge, with a fake voice ────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def rig(monkeypatch, tmp_path):
    events, spawned, records = [], [], []
    monkeypatch.setattr(eb, "_log", lambda ev: events.append(ev))
    monkeypatch.setattr(eb, "COSY_ABORT", "http://127.0.0.1:9/v1/stop")          # nothing of his is reached
    monkeypatch.setattr(eb, "HOUSE_SPEAK", Path(__file__))
    monkeypatch.setattr(eb, "_cosy_up", lambda: True)
    monkeypatch.setattr(eb, "announced_on", lambda: False)
    monkeypatch.setattr(eb, "_write_tts_gate", lambda **kw: None)
    monkeypatch.setattr(eb, "type_reply", lambda text, title="crissa": False)
    monkeypatch.setattr(eb, "ear_still_hearing", lambda: False)
    monkeypatch.setattr(eb.her_words, "on_air", lambda text: None)
    monkeypatch.setattr(eb.her_words, "off_air", lambda: None)
    monkeypatch.setattr(eb.her_words, "cut", lambda rec, why: None)
    monkeypatch.setattr(eb.quiet_state, "line_begin", lambda: None)
    monkeypatch.setattr(eb.quiet_state, "line_end", lambda: None)
    monkeypatch.setattr(eb.heard_roll, "note", lambda *a, **k: None)
    monkeypatch.setattr(eb.cut_rework, "on_cut", lambda *a, **k: False)
    monkeypatch.setattr(eb.cancels, "record", lambda why, rows, now=None: records.append((why, len(rows), now)) or
                        {"summary": "cut", "spoken_chars": 1})
    monkeypatch.setattr(eb, "impress_call", type("I", (), {"active": staticmethod(lambda: False)}))

    def spawn(spoken, pin, not_before=None, **kw):
        spawned.append(spoken)
        return subprocess.Popen(["sleep", "5"], start_new_session=True, stdout=subprocess.PIPE, text=True), None
    monkeypatch.setattr(eb, "_spawn_speak", spawn)
    monkeypatch.setattr(eb, "_speaking", False)
    monkeypatch.setattr(eb, "_speak_proc", None)
    monkeypatch.setattr(eb, "_dispatch_busy", True)
    monkeypatch.setattr(eb, "_pending", None)
    monkeypatch.setenv("EAR_BRIDGE_MIC_HOLD_KEEPS_WORK", "1")
    monkeypatch.setenv("EAR_BRIDGE_MIC_HOLD_PAUSE_MAX_S", "4")
    mouth_pause.PAUSE.clear()
    eb.asr_barge.STATE.cur = {}
    eb.asr_barge.STATE.note_turn({"person_id": "p1"}, "bau")
    yield events, spawned, records
    mouth_pause.PAUSE.clear()
    p = eb._speak_proc
    if p is not None:
        p.kill()


def _speak_in_thread(kind=None):
    done = {}

    def run():
        if kind:
            eb._LINE_KIND.kind = kind
        try:
            eb.speak_blocking(LINE, skip_quiet=True)
        finally:
            eb._LINE_KIND.kind = None
            done["at"] = time.time()
    th = threading.Thread(target=run, daemon=True)
    th.start()
    for _ in range(100):
        if eb._speak_proc is not None:
            break
        time.sleep(0.02)
    return th, done


def _pause(bid="b1"):
    eb.asr_barge.STATE.cut(bid, partial="", via="mic", answering=True, now=time.time(), cut_why=mic_hold.CUT_WHY)
    assert eb.pause_mouth(mic_hold.CUT_WHY, bid) is True


def test_an_aside_pauses_her_line_and_it_goes_on_with_the_work_alive(rig, monkeypatch):
    events, spawned, records = rig
    monkeypatch.setattr(eb, "aired_part", lambda piece, elapsed: "The first sentence is here.")
    token = eb._cancel_token
    th, done = _speak_in_thread()
    _pause()
    time.sleep(0.2)
    assert eb._cancel_token == token                       # the turn's brain call and tool rounds go on
    assert eb._speaking is False and th.is_alive()         # her voice stopped; the line waits for the verdict
    eb.asr_barge.STATE.aside("mic hold: her_own_voice_or_listener", wait_s=0.0)
    assert eb._mouth_pause_tick(time.time() + 0.1) is False
    for _ in range(100):
        if len(spawned) == 2:
            break
        time.sleep(0.02)
    assert spawned == [LINE, "The second sentence follows it."]       # from the top of the sentence she was in
    assert eb.asr_barge.STATE.cur["state"] == "resumed"                # no "Go on." turn is asked
    assert eb._cancel_token == token and not records                   # no cancel record: nothing was cancelled
    assert _ev(events, "mouth_pause_go_on") and _ev(events, "mouth_pause_line")[0]["rest_chars"] == 31
    eb._speak_proc.kill()
    th.join(3)
    assert not th.is_alive()


def test_a_real_turn_makes_todays_cancel_at_once(rig):
    events, spawned, records = rig
    token = eb._cancel_token
    th, done = _speak_in_thread()
    _pause()
    time.sleep(0.1)
    eb.asr_barge.STATE.took("mic hold: the rest of his turn")      # the hook turns the pause into today's cancel
    th.join(3)
    assert not th.is_alive() and spawned == [LINE]
    assert eb._cancel_token == token + 1                             # the turn ends as before
    assert records and records[0][0] == mic_hold.CUT_WHY             # the deferred cancel record, of where she stopped
    assert _ev(events, "mouth_pause_end")[0]["act"] == "cancel"


def test_no_verdict_within_the_cap_is_todays_cancel(rig):
    events, spawned, records = rig
    token = eb._cancel_token
    th, done = _speak_in_thread()
    t0 = time.time()
    _pause()
    th.join(8)
    assert not th.is_alive() and 3.5 < time.time() - t0 < 7
    assert eb._cancel_token == token + 1 and spawned == [LINE]


def test_a_paused_working_line_is_not_said_again(rig):
    events, spawned, records = rig
    th, done = _speak_in_thread(kind=tool_work.CALLOUT)
    _pause()
    eb.asr_barge.STATE.aside("aside", wait_s=0.0)
    eb._mouth_pause_tick(time.time() + 0.1)
    th.join(3)
    assert not th.is_alive() and spawned == [LINE]
    assert _ev(events, "mouth_pause_line_done")[0]["why"] == "a callout is not said again"


def _onset(monkeypatch):
    monkeypatch.setattr(mic_hold, "report_only", lambda body, env=None: False)
    monkeypatch.setattr(mic_hold.HOLD, "decide", lambda **kw: (True, "voice_over_her_answer"))
    monkeypatch.setattr(mic_hold.HOLD, "start", lambda *a, **k: {})
    monkeypatch.setattr(eb, "hear_session_open", lambda: True)
    monkeypatch.setattr(eb, "_barge_keep_session", lambda now: None)
    return eb._mic_hold_onset({"id": "b9", "onset_ts": time.time()}, time.time())


def test_the_hold_pauses_with_the_switch_on(rig, monkeypatch):
    events, spawned, records = rig
    token = eb._cancel_token
    th, done = _speak_in_thread()
    out = _onset(monkeypatch)
    assert out["held"] is True and _ev(events, "mic_hold")[0]["paused"] is True
    assert eb._cancel_token == token
    eb.abort_mouth("test_end")
    th.join(3)


def test_the_hold_cancels_as_today_with_the_switch_off(rig, monkeypatch):
    events, spawned, records = rig
    monkeypatch.setenv("EAR_BRIDGE_MIC_HOLD_KEEPS_WORK", "0")
    token = eb._cancel_token
    th, done = _speak_in_thread()
    out = _onset(monkeypatch)
    th.join(3)
    assert out["held"] is True and _ev(events, "mic_hold")[0]["paused"] is False
    assert eb._cancel_token == token + 1 and not th.is_alive()
    assert not _ev(events, "mouth_pause")


# ── words over her work ──────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture
def work(monkeypatch):
    events, notes = [], []
    monkeypatch.setattr(eb, "_log", lambda ev: events.append(ev))
    monkeypatch.setattr(eb.job_hold, "active", lambda now=None: True)
    monkeypatch.setattr(eb.heard_roll, "note", lambda *a, **k: notes.append((a, k)))
    monkeypatch.setattr(eb, "_pending", ("The figures look right to me.", {"person_id": "p1"}))
    return events, notes


def test_words_over_work_off_is_todays_rule(work, monkeypatch):
    events, notes = work
    monkeypatch.delenv("EAR_BRIDGE_WORDS_OVER_WORK", raising=False)
    monkeypatch.setattr(eb, "_held_over_verdict", lambda text: pytest.fail("no ask with the switch off"))
    assert eb._words_over_work("The figures look right to me.") is False


def test_words_over_work_report_logs_the_would(work, monkeypatch):
    events, notes = work
    monkeypatch.setenv("EAR_BRIDGE_WORDS_OVER_WORK", "report")
    monkeypatch.setattr(eb, "_held_over_verdict", lambda text: "NOT")
    assert eb._words_over_work("The figures look right to me.") is False
    for _ in range(50):
        if _ev(events, "words_over_work"):
            break
        time.sleep(0.02)
    row = _ev(events, "words_over_work")[0]
    assert row["mode"] == "report" and row["would"] == "keep_work" and row["act"] == "today"
    assert eb._pending is not None                                     # today's rule: the words stay queued


def test_words_over_work_on_keeps_the_work_for_a_remark_to_the_room(work, monkeypatch):
    events, notes = work
    monkeypatch.setenv("EAR_BRIDGE_WORDS_OVER_WORK", "1")
    monkeypatch.setattr(eb, "_held_over_verdict", lambda text: "NOT")
    assert eb._words_over_work("The figures look right to me.") is True
    assert eb._pending is None and notes and notes[0][1].get("lane") == "room"
    monkeypatch.setattr(eb, "_pending", ("Fill the second template too.", {"person_id": "p1"}))
    monkeypatch.setattr(eb, "_held_over_verdict", lambda text: "TO")
    assert eb._words_over_work("Fill the second template too.") is False     # words to her: today's rule
    assert eb._pending is not None


# ── words the job hold queued are the next turn, never the end of the job turn ──────────────────────────────────────
def test_job_held_words_do_not_end_the_job_turn(monkeypatch):
    events = []
    monkeypatch.setattr(eb, "_log", lambda ev: events.append(ev))
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD", "1")
    monkeypatch.delenv("EAR_BRIDGE_JOB_HOLD_KEEPS_TURN", raising=False)
    monkeypatch.setattr(eb.job_hold, "active", lambda now=None: True)
    monkeypatch.setitem(eb._JOB_HELD, "text", "You see it. The two properties are done.")
    assert eb.job_hold.keeps_turn_on({}) is True
    assert eb._job_held_pending("You see it.  The two properties are done.", "first_clause") is True
    assert _ev(events, "job_hold_keeps_turn")[0]["where"] == "first_clause"
    assert eb._job_held_pending("Something else entirely.", "first_clause") is False        # not the hold's words
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD_KEEPS_TURN", "0")
    assert eb._job_held_pending("You see it. The two properties are done.") is False       # the kill
    monkeypatch.setenv("EAR_BRIDGE_JOB_HOLD_KEEPS_TURN", "1")
    monkeypatch.setattr(eb.job_hold, "active", lambda now=None: False)
    assert eb._job_held_pending("You see it. The two properties are done.") is False       # no job in hand
