"""b30 12-17 after_end (EAR_BRIDGE_AFTER_END, EAR_BRIDGE_IDLE_FROM_VOICE): after the session ends she still has ears for 3
minutes; a relevant line gets ONE check by the User's name, his yes reopens and every line since the end is one turn; his no,
a second voice, a call by name end the window. The idle clock counts from the end of her voice. Shapes of the turns logged
12-17 14:12 (invented wording); no network, no sound."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import after_end as A  # noqa: E402
from crissa_bridge import cut_rework as R  # noqa: E402

BRIDGE = ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py"

# the shape of his 14:12 lines after the end (invented words): a request, questions, half lines, a place, a remark
AFTER = ["Okay. Tell me what the checker found.", "Are we out of the draft stage?", "Did you run the numbers? Sorry, I.",
         "I, I missed it. Run the numbers.", "And we do have two buildings, but not.", "In that folder.",
         "Maple, something court.", "Maybe bring in those two.", "Those two packets inside the client folder.",
         "And then we can put our write-up in there."]


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    for k in (A.SWITCH_ENV, A.JUDGE_S_ENV, A.VOICE_ENV, A.JOB_MIN_ENV, "CRISSA_NAME_ABOUT_HER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_IDENTITY", str(tmp_path / "identity"))
    A.reset()
    yield
    A.reset()


def _hear(text, now, pid="pat", work=True):
    return A.hear(text, pid=pid, uid="pat", now=now, work_open=work)


def test_defaults():
    assert A.mode() == "on" and A.judge_s() == 180.0 and A.voice_clock_on() and A.job_min_s() == 60.0


def test_his_lines_one_check_then_yes_answers_all_in_order():
    assert A.note_end(1000.0, "timeout")
    acts = [_hear(t, 1001.0 + i) for i, t in enumerate(AFTER)]
    assert acts[0]["act"] == "ask" and acts[0]["say"] == "Pat, is that to me?"
    assert all(a["act"] == "log" for a in acts[1:])           # one check a window
    r = _hear("Yes.", 1030.0)
    assert r["act"] == "reopen" and r["why"] == "to_her_after_end" and r["lines"] == 10
    assert r["turn"].startswith("Okay. Tell me what the checker found. Are we out")
    assert r["turn"].endswith("put our write-up in there.")
    assert not A.live(1031.0)


def test_yes_with_more_words_keeps_them():
    A.note_end(0.0, "timeout")
    _hear("Can you show me the summary?", 1.0)
    r = _hear("Yeah, the second one.", 5.0)
    assert r["act"] == "reopen" and r["turn"].endswith("the second one.") and r["lines"] == 2


def test_no_ends_quietly():
    A.note_end(0.0, "timeout")
    assert _hear("What did the checker say?", 1.0)["act"] == "ask"
    r = _hear("No, not you.", 3.0)
    assert r["act"] == "close" and r["why"] == "no"
    assert _hear("Did you run it?", 4.0)["act"] == "none"


def test_second_voice_ends_the_window():
    A.note_end(0.0, "timeout")
    _hear("So the building is in town.", 1.0)
    r = _hear("I think so too.", 2.0, pid="guest")
    assert r["act"] == "close" and r["why"] == "two_party"
    assert not A.live(3.0)


def test_greeting_to_someone_else_ends_it():
    A.note_end(0.0, "timeout")
    r = _hear("Hey Sam, did you see the game?", 1.0)
    assert r["act"] == "close" and r["why"] == "two_party"


def test_a_call_by_name_closes_for_the_wake_road():
    A.note_end(0.0, "timeout")
    r = A.hear("Crissa, are you there?", pid="pat", uid="pat", now=1.0, wake=True)
    assert r["act"] == "close" and r["why"] == "called"


def test_remarks_and_about_her_are_not_asked():
    A.note_end(0.0, "timeout")
    assert _hear("Nice weather today.", 1.0)["why"] == "remark"
    assert _hear("Crissa is reading well today.", 2.0)["why"] == "about_her"
    assert not A.state().get("asked")


def test_work_lines_count_only_with_work_open():
    assert A.relevant("In that folder.", work_open=True) == (True, "on_the_work")
    assert A.relevant("In that folder.", work_open=False)[0] is False
    assert A.relevant("Tell me what the checker found.")[0] is True
    assert A.relevant("Did you run the numbers?")[0] is True


def test_unknown_voice_is_not_counted_and_not_two_party():
    A.note_end(0.0, "timeout")
    assert _hear("Did you run it?", 1.0, pid="")["act"] == "none"
    assert A.live(2.0)


def test_window_times_out_and_voice_off_opens_none(monkeypatch):
    A.note_end(0.0, "timeout")
    assert _hear("Did you run it?", 181.0)["act"] == "none"
    assert not A.note_end(0.0, "voice_edge")
    assert A.note_end(0.0, "pause_request") and A.note_end(0.0, "voice_pause")
    monkeypatch.setenv(A.JUDGE_S_ENV, "30")
    A.note_end(0.0, "timeout")
    assert A.live(29.0) and not A.live(31.0)


def test_report_mode_flags_but_bridge_does_nothing(monkeypatch):
    monkeypatch.setenv(A.SWITCH_ENV, "report")
    A.note_end(0.0, "timeout")
    assert _hear("Did you run it?", 1.0)["report"] is True
    assert _hear("Yes.", 2.0)["report"] is True


def test_off_opens_nothing(monkeypatch):
    monkeypatch.setenv(A.SWITCH_ENV, "0")
    assert not A.note_end(0.0, "timeout")
    assert _hear("Did you run it?", 1.0)["act"] == "none"
    assert not A.hold_clears(1.0)


def test_users_name_from_identity_store(tmp_path):
    p = tmp_path / "identity" / "people" / "pat"
    p.mkdir(parents=True)
    (p / "person.json").write_text(json.dumps({"name": "patricia lee"}))
    assert A.user_name("pat") == "Patricia"
    assert A.user_name("kim") == "Kim"
    assert A.user_name("user") == "" and A.check_line("") == "Is that to me?"


def test_idle_clock_from_her_voice():
    # his 14:11:52 reply ended -> window to 14:12:12; her done line ended 14:12:06: the window moves to 14:12:26
    assert A.keep_until(100.0, 94.0, 20.0) == 114.0
    assert A.keep_until(100.0, 94.0, 20.0, job=True) == 154.0          # 60 s around a job
    assert A.keep_until(100.0, 60.0, 20.0) == 100.0                    # an older voice end changes nothing
    assert A.keep_until(0.0, 94.0, 20.0) == 0.0                        # a closed session is never reopened by it


def test_idle_clock_off(monkeypatch):
    monkeypatch.setenv(A.VOICE_ENV, "0")
    assert A.keep_until(100.0, 94.0, 20.0, job=True) == 100.0


def test_cut_rework_skips_a_no_words_resume(monkeypatch):
    monkeypatch.setenv(R.ENV, "1")
    R.clear()
    rec = {"request": "Open the client project.", "said": "Opening the client project on the", "last_sentence": "",
           "next_sentence": ""}
    assert R.on_cut(rec, "mic_hold", reading=False, now=0.0)
    assert R.note_for("Go on.", now=1.0, resume=True) == ("", "resume")
    assert R.pending() is None
    R.clear()


def test_bridge_wiring():
    src = BRIDGE.read_text(encoding="utf-8")
    assert "from . import after_end" in src
    for why in ("pause_request", "voice_edge", "voice_pause", "timeout"):
        assert '_after_end_open("%s")' % why in src
    assert "after_end.keep_until(session_until" in src
    assert "_ae_turn = _after_end_hear(t, text, now, bool(wm.get(\"hit\")))" in src
    assert "if after_end.hold_clears():\n            _after_end_watch()" in src
    assert "after_end.hold_clears() and not _office_locked()" in src
    assert 'resume=bool(_TURN_FLAGS.get("resume"))' in src
    i = src.index("if not sess_open and after_end.live(now):")
    assert src.index("late_answer_open(now)") < i < src.index("gate = classify_hear(")


# ── the stop that came back (14:24, invented wording): an ask to stop closes the reading; the resume road's own
#    'Go on.' continues the cut line only; a no-words end waits for the ear's words ──────────────────────────────────
def _bridge():
    from crissa_bridge import ear_bridge as B
    return B


@pytest.mark.parametrize("text", ["Thanks, Kit. You can stop there.", "Okay, stop there.", "Thanks, that's all.",
                                  "That'll do.", "Stop reading.", "That's enough for now."])
def test_stop_asks_close(text):
    B = _bridge()
    assert B._STOP_ASK_CLOSES.search(text) or B._STOP_FOR_GOOD.search(text)


@pytest.mark.parametrize("text", ["Stop.", "Wait.", "Hold on.", "Keep going.", "That's it?", "Is that all you have?",
                                  "That's interesting."])
def test_pauses_and_questions_do_not_close(text):
    B = _bridge()
    assert not B._STOP_ASK_CLOSES.search(text) and not B._STOP_FOR_GOOD.search(text)


def test_stop_ask_kill(monkeypatch):
    B = _bridge()
    monkeypatch.setenv("EAR_BRIDGE_STOP_ASK_CLOSES", "0")
    assert not B.stop_ask_closes_on()
    monkeypatch.setenv("EAR_BRIDGE_STOP_ASK_CLOSES", "1")
    assert B.stop_ask_closes_on() and B.resume_cut_line_only_on()


class _Mem:
    def __init__(self):
        self.reopened = False

    def last_reading(self, closed_too=False):
        return {"title": "a novel", "last_sentence": "He opened his eyes."}

    def reopen_reading(self):
        self.reopened = True


def test_resume_road_never_reopens_a_closed_reading(monkeypatch):
    B = _bridge()
    monkeypatch.setattr(B, "reading_record", lambda mem: None)
    m = _Mem()
    assert B.reading_turn("Go on.", m, reopen=False) == (False, "")
    assert not m.reopened
    if B.GO_ON_REOPENS:
        B.reading_turn("Go on.", m)                    # his own go-on still reopens it
        assert m.reopened


def test_no_words_end_waits_for_his_words():
    from crissa_bridge import barge as G
    assert G.NO_WORDS_WAIT_S == 1.5
    st = G.Barge()
    st.note_turn({"person_id": "pat"}, "bau")
    st.cut("b1", answering=True, now=100.0)
    assert st.ended("b1", turn=False, why="no_utterance", cut_why="mic_hold", now=100.0) == "resume"
    assert st.due(100.6, busy=False) is None            # 0.5 s was today's wait: his words had not come yet
    assert st.other_turn("his words came after the cut") is True
    assert st.due(102.0, busy=False) is None


def test_bridge_wiring_resume_and_stop():
    src = BRIDGE.read_text(encoding="utf-8")
    assert "reading_turn(_rt_text, _CONVO if (owner and HISTORY) else None, reopen=_rt_reopen)" in src
    assert 'close_reading("stop_ask")' in src
    assert 'asr_barge.STATE.other_turn("his words came after the cut")' in src
    assert "_LAST_CUT.update(reading=bool(held_act.reading_now(_cancel_token)" in src
