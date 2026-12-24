"""b30 12-19 THE SENTENCE YIELD (sentence_yield.py; EAR_BRIDGE_SENTENCE_YIELD = 0 | report (default) | 1).

His words 12-19: "she starts new sentences when I am speaking. Usually we swallow a loaded sentence until the other person
finishes. Then 'Got it. I was going to say...'". At the boundary before the next sentence of an answer, somebody else's voice
on the microphone (the ear's notice, basis learned, not her echo, not ended) swallows the sentence: it is kept, not spoken,
nothing on the air is cut, the turn and its work stay. His words are routed with the existing mic_hold route() and the
three-word judge. Fakes only: no voice, no player, no brain, no port; the voice process is a short `sleep`."""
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
from crissa_bridge import sentence_yield as sy, mic_hold, mouth_pause, tool_work, continuation_yield, prespeak  # noqa: E402

SENT = "The second sentence follows it."
LEARNED = {"basis": "learned", "echo": False, "onset_ts": None}


def _ev(events, name, act=None):
    return [e for e in events if e.get("event") == name and (act is None or e.get("act") == act)]


@pytest.fixture
def rig(monkeypatch):
    events, spawned, calls = [], [], {"abort": [], "dispatch": []}
    monkeypatch.setattr(eb, "_log", lambda ev: events.append(ev))
    monkeypatch.setattr(eb, "COSY_ABORT", "http://127.0.0.1:9/v1/stop")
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
    monkeypatch.setattr(eb.cancels, "record", lambda *a, **k: {"summary": "cut", "spoken_chars": 1})
    monkeypatch.setattr(eb, "impress_call", type("I", (), {"active": staticmethod(lambda: False)}))
    monkeypatch.setattr(eb, "hear_session_open", lambda: True)
    monkeypatch.setattr(eb, "setup_running", lambda: False)
    monkeypatch.setattr(eb.speculate, "ear_status", lambda: {"voice_at": time.time()})
    monkeypatch.setattr(eb.held_over, "eval_on", lambda: False)
    monkeypatch.setattr(eb, "_backchannel_quiet", lambda *a, **k: False)
    monkeypatch.setattr(eb, "session_follow_ok", lambda *a, **k: True)
    monkeypatch.setattr(eb, "_barge_turn_words", lambda *a, **k: 3)
    monkeypatch.setattr(eb, "barge_match", lambda t: {})
    monkeypatch.setattr(eb, "wake_match", lambda t: {})
    monkeypatch.setattr(eb, "stop_only", lambda t: False)
    monkeypatch.setattr(eb, "_over_line_ask", lambda msgs: None)
    monkeypatch.setattr(eb.cancels, "position", lambda rows: {"spoken_chars": 0})
    monkeypatch.setattr(eb, "schedule_dispatch", lambda user, meta: calls["dispatch"].append((user, dict(meta))))
    real_abort = eb.abort_mouth
    monkeypatch.setattr(eb, "abort_mouth", lambda reason="interrupt": (calls["abort"].append(reason), real_abort(reason))[1])
    monkeypatch.setattr(continuation_yield, "current_turn", lambda: {"text": "first part of his ask", "pid": "p1"})

    def spawn(spoken, pin, not_before=None, **kw):
        spawned.append(spoken)
        return subprocess.Popen(["sleep", "0.05"], start_new_session=True, stdout=subprocess.PIPE, text=True), None
    monkeypatch.setattr(eb, "_spawn_speak", spawn)
    monkeypatch.setattr(eb, "_speaking", False)
    monkeypatch.setattr(eb, "_speak_proc", None)
    monkeypatch.setattr(eb, "_dispatch_busy", True)
    monkeypatch.setattr(eb, "_pending", None)
    monkeypatch.setenv("EAR_BRIDGE_SENTENCE_YIELD", "1")
    sy.GATE.clear()
    mic_hold.HOLD.clear()
    mouth_pause.PAUSE.clear()
    continuation_yield._PEND.clear()
    eb.asr_barge.STATE.cur = {}
    yield events, spawned, calls
    sy.GATE.clear()
    continuation_yield._PEND.clear()
    prespeak.PRE.drop()


def _say(text=SENT, kind=None):
    done = {}

    def run():
        if kind:
            eb._LINE_KIND.kind = kind               # thread-local: set in the speaking thread
        try:
            eb.speak_blocking(text, skip_quiet=True)
        finally:
            eb._LINE_KIND.kind = None
            done["at"] = time.time()
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return th, done


def _held(timeout=3.0):
    t_end = time.time() + timeout
    while time.time() < t_end:
        if sy.GATE.holding():
            return True
        time.sleep(0.02)
    return False


def _voice(bid="v1", **over):
    body = dict(LEARNED, **over)
    return sy.GATE.note_onset(bid, body, time.time())


def _words(text="so what about the lease", pid="p1"):
    t = {"person_id": pid, "stamp": {"person_id": pid}, "speech_start_ts": time.time()}
    return eb._sentence_yield_turn(t, text, time.time(), {}, True, pid, {"kind": "session"})


def _route(monkeypatch, act, why="x"):
    monkeypatch.setattr(sy.GATE.route, "route", lambda *a, **k: (act, why))


def _end(bid="v1", turn=True):
    sy.GATE.note_end(bid, turn, time.time())


# ── the module alone ─────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_switch_defaults_to_report_and_reads_its_three_values():
    assert sy.mode({}) == "report"
    assert sy.mode({"EAR_BRIDGE_SENTENCE_YIELD": "1"}) == "1"
    assert sy.mode({"EAR_BRIDGE_SENTENCE_YIELD": "0"}) == "0"
    assert sy.mode({"EAR_BRIDGE_SENTENCE_YIELD": "report"}) == "report"
    assert sy.max_s({}) == 8.0 and sy.max_s({"EAR_BRIDGE_SENTENCE_YIELD_MAX_S": "3"}) == 3.0
    assert sy.RESUME_WORDS == "Got it. I was going to say,"
    assert sy.resume_text("A b.") == "Got it. I was going to say, A b."


def test_only_a_learned_voice_that_is_not_her_echo_counts():
    g = sy.Gate()
    assert g.note_onset("a", {"basis": "learning", "echo": False}) is False
    assert g.note_onset("b", {"basis": "no_history", "echo": False}) is False
    assert g.note_onset("c", {"echo": False}) is False
    assert g.note_onset("d", {"basis": "learned", "echo": True}) is False
    assert g.note_onset("e", {"basis": "learned", "echo": False, "would_echo": True}) is False
    assert g.voice_now()[0] is False
    assert g.note_onset("f", {"basis": "learned", "echo": False}) is True
    assert g.voice_now() == (True, "voice_on_the_mic")


def test_the_voice_ends_with_its_report_or_goes_stale():
    g = sy.Gate()
    g.note_onset("f", {"basis": "learned", "echo": False}, now=100.0)
    assert g.voice_now(101.0, {"voice_at": 100.9})[0] is True
    assert g.voice_now(110.0, {"voice_at": 105.0}) == (False, "voice_gone")      # the ear's live stamp says it stopped
    assert g.voice_now(100.0 + sy.ONSET_MAX_S + 1, None) == (False, "onset_stale")
    g.note_end("f", False, now=102.0)
    assert g.voice_now(102.1) == (False, "voice_ended")
    g.note_onset("h", {"basis": "learned", "echo": False}, now=200.0)
    g.note_end("h", True, now=201.0)
    assert g.voice_now(202.0) == (True, "words_in_decode")                       # his words are on their way
    assert g.voice_now(201.0 + sy.DECODE_WAIT_S + 1) == (False, "voice_ended")


def test_route_outcome_words():
    assert sy.outcome_for_route("pass", "her_name") == sy.PASS
    assert sy.outcome_for_route("join", "same_speaker") == sy.DROP
    assert sy.outcome_for_route("aside", "ack_only") == sy.GOT_IT
    assert sy.outcome_for_route("aside", "another_voice") == sy.PLAIN
    assert sy.outcome_for_route("aside", "her_own_voice_or_listener") == sy.PLAIN
    assert sy.outcome_for_route("judge", "after_window") == "judge"
    assert [sy.outcome_for_judge(a) for a in ("IGNORE", "CONTINUE", "STOP", "PAUSE")] == [
        sy.PLAIN, sy.GOT_IT, sy.DROP, sy.DROP]


# ── the gate at a boundary ───────────────────────────────────────────────────────────────────────────────────────────
def test_voice_on_the_mic_swallows_the_next_sentence_and_cuts_nothing(rig):
    events, spawned, calls = rig
    token = eb._cancel_token
    _voice()
    th, done = _say()
    assert _held()
    time.sleep(0.5)
    assert spawned == [] and th.is_alive()                         # not started
    assert eb._cancel_token == token and calls["abort"] == []      # nothing cut, the turn stands
    assert eb._dispatch_busy is True and eb._pending is None       # the answer and its work are kept
    _end(turn=False)                                                # a cough: no words
    th.join(5)
    assert not th.is_alive() and spawned == [SENT]                 # plainly, no "Got it."
    r = _ev(events, "sentence_yield", "resume")[0]
    assert r["outcome"] == sy.PLAIN and r["waited_s"] >= 0.4
    assert eb._cancel_token == token and calls["abort"] == []


def test_the_first_sentence_is_held_too(rig, monkeypatch):
    events, spawned, calls = rig
    monkeypatch.setattr(eb.asr_barge.AIR, "snapshot", lambda: [])       # no answer row yet: nothing of hers was said
    _voice()
    th, _ = _say("The first sentence is here.")
    assert _held() and spawned == []
    _end(turn=False)
    th.join(5)
    assert spawned == ["The first sentence is here."]


def test_a_blip_or_her_own_echo_never_holds(rig):
    events, spawned, calls = rig
    for body in ({"basis": "learning", "echo": False}, {"basis": "learned", "echo": True},
                 {"basis": "no_history", "echo": False}, {}):
        spawned.clear()
        sy.GATE.clear()
        sy.GATE.note_onset("x", body, time.time())
        th, _ = _say()
        th.join(5)
        assert spawned == [SENT]
        assert not _ev(events, "sentence_yield", "hold")


def test_it_does_not_hold_a_callout_a_reading_or_a_closed_conversation(rig, monkeypatch):
    events, spawned, calls = rig
    _voice()
    th, _ = _say(kind=tool_work.CALLOUT)
    th.join(5)
    assert spawned == [SENT]
    spawned.clear()
    monkeypatch.setattr(eb.held_act, "reading_turn", lambda token: True)
    th, _ = _say()
    th.join(5)
    assert spawned == [SENT]
    spawned.clear()
    monkeypatch.setattr(eb.held_act, "reading_turn", lambda token: False)
    monkeypatch.setattr(eb, "hear_session_open", lambda: False)
    th, _ = _say()
    th.join(5)
    assert spawned == [SENT] and not _ev(events, "sentence_yield", "hold")


def test_a_streamed_multi_piece_answer_is_still_in_scope(rig):
    """StreamingReader calls held_act.reader_on(+1) for every multi-piece conversation answer; sentence_yield must still fire."""
    events, spawned, calls = rig
    eb.held_act.reader_on(+1)
    try:
        _voice()
        th, _ = _say()
        assert _held()
        assert spawned == []
        _end(turn=False)
        th.join(5)
        assert spawned == [SENT]
    finally:
        eb.held_act.reader_on(-1)


def test_the_cap_ends_the_wait_and_she_goes_on(rig, monkeypatch):
    events, spawned, calls = rig
    monkeypatch.setenv("EAR_BRIDGE_SENTENCE_YIELD_MAX_S", "1")
    _voice()
    t0 = time.time()
    th, _ = _say()
    th.join(6)
    assert not th.is_alive() and spawned == [SENT]                 # plainly: no "Got it." at a cap
    assert 0.9 < time.time() - t0 < 4
    r = _ev(events, "sentence_yield", "resume")[0]
    assert r["why"] == "cap" and r["outcome"] == sy.PLAIN


# ── each outcome of his words ────────────────────────────────────────────────────────────────────────────────────────
def test_her_name_or_a_stop_word_is_todays_road_and_she_stays_stopped(rig, monkeypatch):
    events, spawned, calls = rig
    token = eb._cancel_token
    _voice()
    th, _ = _say()
    assert _held()
    _route(monkeypatch, "pass", "her_name")
    assert _words("Crissa stop") is False                          # not taken here: today's road decides
    eb.abort_mouth("name_interrupt")                               # that road's cut
    th.join(5)
    assert not th.is_alive() and spawned == []                     # the swallowed sentence goes with the cut
    assert eb._cancel_token == token + 1
    assert eb.aired_part(SENT, 12.0) == ""                         # and none of it counts as said


def test_his_turn_going_on_is_one_turn_asked_again(rig, monkeypatch):
    events, spawned, calls = rig
    token = eb._cancel_token
    _voice()
    th, _ = _say()
    assert _held()
    _route(monkeypatch, "join", "same_turn")
    assert _words("and the second property too") is True
    th.join(5)
    assert not th.is_alive() and spawned == []
    assert eb._cancel_token == token + 1                           # the swallowed answer is dropped
    assert len(calls["dispatch"]) == 1
    joined, meta = calls["dispatch"][0]
    assert joined == "first part of his ask and the second property too" and meta.get("continuation_yield")


def test_a_new_ask_drops_the_rest_and_is_answered(rig, monkeypatch):
    events, spawned, calls = rig
    token = eb._cancel_token
    monkeypatch.setattr(eb.over_line, "decide", lambda *a, **k: {"action": "STOP", "by": "model"})
    _voice()
    th, _ = _say()
    assert _held()
    _route(monkeypatch, "judge", "after_window")
    assert _words("what is the cap rate on lot three") is True
    th.join(6)
    assert not th.is_alive() and spawned == []
    assert eb._cancel_token == token + 1
    assert [d[0] for d in calls["dispatch"]] == ["what is the cap rate on lot three"]


def test_pause_drops_the_rest_and_asks_nothing(rig, monkeypatch):
    events, spawned, calls = rig
    token = eb._cancel_token
    monkeypatch.setattr(eb.over_line, "decide", lambda *a, **k: {"action": "PAUSE", "by": "model"})
    _voice()
    th, _ = _say()
    assert _held()
    _route(monkeypatch, "judge", "after_window")
    _words("hold on a second")
    th.join(6)
    assert spawned == [] and calls["dispatch"] == [] and eb._cancel_token == token + 1


def test_a_remark_to_her_says_got_it_then_the_swallowed_sentence_and_is_answered_after(rig, monkeypatch):
    events, spawned, calls = rig
    token = eb._cancel_token
    monkeypatch.setattr(eb.over_line, "decide", lambda *a, **k: {"action": "CONTINUE", "by": "model"})
    _voice()
    th, _ = _say()
    assert _held()
    _route(monkeypatch, "judge", "after_window")
    assert _words("also check the tax figure") is True
    th.join(6)
    assert spawned == ["Got it. I was going to say, " + SENT]     # his words, exactly, then the swallowed sentence
    assert eb._cancel_token == token and calls["abort"] == []
    assert eb._pending is not None and "tax figure" in str(eb._pending[0])        # his ask is answered after
    # said once per held stretch: the next sentence, with nobody speaking, is plain
    spawned.clear()
    sy.GATE.clear()
    th, _ = _say("A third sentence.")
    th.join(5)
    assert spawned == ["A third sentence."]


def test_an_acknowledgement_says_got_it_and_goes_on(rig, monkeypatch):
    events, spawned, calls = rig
    _voice()
    th, _ = _say()
    assert _held()
    _route(monkeypatch, "aside", "ack_only")
    assert _words("right, okay") is True
    th.join(5)
    assert spawned == ["Got it. I was going to say, " + SENT]


def test_a_backchannel_counts_as_an_acknowledgement(rig, monkeypatch):
    events, spawned, calls = rig
    monkeypatch.setattr(eb, "_backchannel_quiet", lambda *a, **k: True)
    _voice()
    th, _ = _say()
    assert _held()
    assert _words("mm hm") is True
    th.join(5)
    assert spawned == ["Got it. I was going to say, " + SENT]


@pytest.mark.parametrize("why", ["another_voice", "her_own_voice_or_listener", "unstamped_turn_known_voice"])
def test_a_voice_that_is_not_for_her_goes_on_plainly(rig, monkeypatch, why):
    events, spawned, calls = rig
    _voice()
    th, _ = _say()
    assert _held()
    _route(monkeypatch, "aside", why)
    assert _words("did you see the game") is True
    th.join(5)
    assert spawned == [SENT]


def test_a_judge_that_says_not_to_her_goes_on_plainly(rig, monkeypatch):
    events, spawned, calls = rig
    monkeypatch.setattr(eb.over_line, "decide", lambda *a, **k: {"action": "IGNORE", "by": "model"})
    _voice()
    th, _ = _say()
    assert _held()
    _route(monkeypatch, "judge", "after_window")
    assert _words("tell him I will call back") is True
    th.join(6)
    assert spawned == [SENT] and calls["dispatch"] == [] and calls["abort"] == []


def test_no_words_after_the_end_report_she_goes_on_plainly(rig):
    events, spawned, calls = rig
    _voice()
    th, _ = _say()
    assert _held()
    _end(turn=True)                                                # words were promised ...
    time.sleep(0.4)
    assert spawned == []                                           # ... and are waited for
    th.join(sy.DECODE_WAIT_S + 3)                                  # ... but the decode never came
    assert spawned == [SENT]


# ── the work, the prespoken rest, the report mode, the switch off ────────────────────────────────────────────────────
def test_a_job_in_hand_survives_a_hold(rig, monkeypatch):
    events, spawned, calls = rig
    token = eb._cancel_token
    eb._pending = ("a queued follow-up", {"person_id": "p1"})
    job = {"rounds": 3}
    _voice()
    th, _ = _say()
    assert _held()
    time.sleep(0.6)
    assert eb._cancel_token == token and eb._dispatch_busy is True and job["rounds"] == 3
    assert eb._pending == ("a queued follow-up", {"person_id": "p1"}) and calls["abort"] == []
    _end(turn=False)
    th.join(5)
    assert spawned == [SENT] and eb._cancel_token == token


def test_the_prespoken_rest_is_dropped_unheard_when_a_voice_starts_but_only_when_acting(rig, monkeypatch):
    events, spawned, calls = rig
    proc = subprocess.Popen(["sleep", "5"], start_new_session=True)
    prespeak.PRE.item = {"text": SENT, "token": eb._cancel_token, "proc": proc, "tmp": None, "at": time.time()}
    monkeypatch.setenv("EAR_BRIDGE_SENTENCE_YIELD", "report")
    eb._sentence_yield_onset(dict(LEARNED, id="v1"), time.time())
    assert prespeak.PRE.item is not None and proc.poll() is None       # report: nothing changes
    monkeypatch.setenv("EAR_BRIDGE_SENTENCE_YIELD", "1")
    eb._sentence_yield_onset(dict(LEARNED, id="v2"), time.time())
    assert prespeak.PRE.item is None
    proc.wait(3)
    assert proc.poll() is not None
    # an echo frame drops nothing
    proc2 = subprocess.Popen(["sleep", "5"], start_new_session=True)
    prespeak.PRE.item = {"text": SENT, "token": eb._cancel_token, "proc": proc2, "tmp": None, "at": time.time()}
    eb._sentence_yield_onset({"id": "v3", "basis": "learned", "echo": True}, time.time())
    assert prespeak.PRE.item is not None
    prespeak.PRE.drop()
    proc2.wait(3)


def test_report_logs_would_hold_and_changes_nothing(rig, monkeypatch):
    events, spawned, calls = rig
    monkeypatch.setenv("EAR_BRIDGE_SENTENCE_YIELD", "report")
    token = eb._cancel_token
    eb._sentence_yield_onset(dict(LEARNED, id="v1"), time.time())
    th, _ = _say()
    th.join(5)
    assert spawned == [SENT]                                        # started at once, as today
    w = _ev(events, "sentence_yield", "would_hold")
    assert len(w) == 1 and w[0]["id"] == "v1" and w[0]["basis"] == "learned"
    assert not sy.GATE.holding()
    spawned.clear()
    th, _ = _say("Another sentence.")
    th.join(5)
    assert len(_ev(events, "sentence_yield", "would_hold")) == 1    # one row per voice
    _route(monkeypatch, "aside", "ack_only")
    assert _words("right, okay") is False                           # the turn's road is not touched
    wr = _ev(events, "sentence_yield", "would_route")[0]
    assert wr["outcome"] == sy.GOT_IT and wr["would"] is True
    eb._sentence_yield_end("v1", True, time.time() + 1.5)
    rel = _ev(events, "sentence_yield", "would_release")[0]
    assert rel["waited_s"] >= 1.4
    assert eb._cancel_token == token and calls["abort"] == [] and calls["dispatch"] == []


def _events_sequence(events):
    return [e.get("event") for e in events]


def test_switch_off_is_todays_call_sequence_byte_for_byte(rig, monkeypatch):
    events, spawned, calls = rig
    # the recorded run: today's code path (the gate removed) with a voice on the mic
    monkeypatch.setattr(eb, "_sentence_yield_gate", lambda text, token: text)
    _voice()
    th, _ = _say()
    th.join(5)
    base_events, base_spawned = _events_sequence(events), list(spawned)
    assert base_spawned == [SENT]
    events.clear()
    spawned.clear()
    calls["abort"].clear()
    # switch 0, the real gate
    monkeypatch.undo()
    monkeypatch.setattr(eb, "_log", lambda ev: events.append(ev))
    monkeypatch.setattr(eb, "COSY_ABORT", "http://127.0.0.1:9/v1/stop")
    monkeypatch.setattr(eb, "HOUSE_SPEAK", Path(__file__))
    monkeypatch.setattr(eb, "_cosy_up", lambda: True)
    monkeypatch.setattr(eb, "announced_on", lambda: False)
    monkeypatch.setattr(eb, "_write_tts_gate", lambda **kw: None)
    monkeypatch.setattr(eb, "type_reply", lambda text, title="crissa": False)
    monkeypatch.setattr(eb, "ear_still_hearing", lambda: False)
    monkeypatch.setattr(eb.her_words, "on_air", lambda text: None)
    monkeypatch.setattr(eb.her_words, "off_air", lambda: None)
    monkeypatch.setattr(eb.quiet_state, "line_begin", lambda: None)
    monkeypatch.setattr(eb.quiet_state, "line_end", lambda: None)
    monkeypatch.setattr(eb, "hear_session_open", lambda: True)
    monkeypatch.setattr(eb, "setup_running", lambda: False)
    monkeypatch.setattr(eb, "_spawn_speak", lambda spoken, pin, not_before=None, **kw: (
        spawned.append(spoken), (subprocess.Popen(["sleep", "0.05"], start_new_session=True, stdout=subprocess.PIPE, text=True), None))[1])
    monkeypatch.setattr(eb, "_speaking", False)
    monkeypatch.setattr(eb, "_speak_proc", None)
    monkeypatch.setattr(eb, "_dispatch_busy", True)
    monkeypatch.setenv("EAR_BRIDGE_SENTENCE_YIELD", "0")
    sy.GATE.clear()
    assert sy.GATE.note_onset("v1", dict(LEARNED), time.time())
    th, _ = _say()
    th.join(5)
    assert spawned == base_spawned
    assert _events_sequence(events) == base_events
    assert sy.GATE.current() == {} and sy.GATE.would_current() == {}   # nothing was read or written by the gate


def test_unsaid_marks_the_swallowed_sentence_only_once():
    g = sy.Gate()
    g.mark_unsaid(SENT)
    assert g.take_unsaid("x " + SENT) is True
    assert g.take_unsaid(SENT) is False
