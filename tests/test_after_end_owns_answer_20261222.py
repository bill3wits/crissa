"""b30 12-22 EAR_BRIDGE_AFTER_END_OWNS_ANSWER: a yes to 'is that to me?' keeps the ask. The 12:16 rows (invented names):
a line heard after the session closed -> the check 'Krista, is that to me?' -> the check line (a question of hers) opened a
session by the question-opens rule, which closed the window and threw the held line away -> 'Yes, it is. Please.' went to the
brain alone. Now the window owns its own answer. No sound, no network: main() on stubs."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import after_end as A  # noqa: E402
from crissa_bridge import ear_bridge as eb  # noqa: E402

HELD = "All right, Krista. Just read Genesis one for me, please."
CHECK = "Krista, is that to me?"
OWNS = "EAR_BRIDGE_AFTER_END_OWNS_ANSWER"


class _Stop(BaseException):
    pass


def _gate(tmp_path, text, end):
    g = {"schema": "house_tts_gate/v1", "speaking": False, "last_reply": text, "who": "crissa", "notice": "",
         "updated_ts": end, "air_at": end - 2.0, "air_until": end}
    p = tmp_path / "gate.json"
    p.write_text(json.dumps(g))
    return p


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    for k in (A.SWITCH_ENV, A.JUDGE_S_ENV, OWNS, "CRISSA_NAME_ABOUT_HER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_IDENTITY", str(tmp_path / "identity"))
    monkeypatch.setenv("HOUSE_VOICE_CACHE_URL", "")
    monkeypatch.setenv("HOUSE_HEAR_HEALTH_URL", "")
    A.reset()
    yield
    A.reset()


def _loop(monkeypatch, tmp_path, lines, *, wake=None, owns=None):
    """main() on stubs. lines = [(text, pid)]: one is heard per tick; after the first, her check line (a question) has
    just ended on the gate. Returns (events, dispatched)."""
    monkeypatch.setattr(eb, "HOME", tmp_path)
    monkeypatch.setattr(eb.heard_roll, "HOME", tmp_path)
    monkeypatch.setattr(eb.cancels, "HOME", tmp_path)
    (tmp_path / "init-run.json").write_text(json.dumps({"status": "done"}))
    if owns is not None:
        monkeypatch.setenv(OWNS, owns)
    A.note_end(time.time() - 60.0, "timeout")
    uid = "krista"
    gate = tmp_path / "gate.json"
    events, sent, spoken = [], [], []
    ticks = {"n": 0}

    def mk(i, text, pid):
        return {"ts": time.time() + i, "text": text, "person_id": pid, "via": "ear",
                "stamp": {"person_id": pid, "voice_emb_sim": 0.9, "source": "voice_emb"}}

    def get(url, timeout=1.5):
        if url != eb.STT_TURNS:
            return {}
        ticks["n"] += 1
        n = ticks["n"]
        if n <= 2:
            return {"turns": []}
        k = n - 3                                         # tick 3 hears line 0, tick 4 line 1 ...
        if k >= len(lines):
            raise _Stop()
        if k == 0:                                        # her check line ended just before his answer
            _gate(tmp_path, CHECK, time.time() - 0.5)
        return {"turns": [mk(k, *lines[k])]}

    _gate(tmp_path, "Nothing to ask.", time.time() - 100.0)
    stubs = {"_get": get, "_log": events.append, "_reset_speech_logs": lambda: None,
             "start_abort_listener": lambda: None, "voice_on_cached": lambda: True,
             "_tool_hold_active": lambda: None, "request_session_look": lambda **kw: {},
             "own_voice_gate_paths": lambda: [gate], "is_mouth_echo": lambda t: False,
             "house_mouth_on_air": lambda *a, **k: False, "user_id_from_mode": lambda: uid,
             "user_voice_prints": lambda u: 3, "resume_pending": lambda now=None: False,
             "is_oracle_feed": lambda t: False, "is_spoken_via": lambda t: True,
             "clear_session_board": lambda: None, "listening_off": lambda why: None,
             "schedule_dispatch": lambda u, m: (sent.append(u), _stop_if(len(sent), 1)),
             "speak_blocking": lambda line, *a, **k: spoken.append(line),
             "pa_yield_for_hear": lambda *a, **k: None, "pending_phase": lambda: "",
             "render_skips_crissa": lambda: False, "ear_still_hearing": lambda *a, **k: False,
             "wake_match": lambda text: {"hit": bool(wake and wake in text)},
             "_job_near": lambda now=None: False,
             "PA_PLAY": tmp_path / "announce-play.json", "POLL": 0.01, "FLUSH_FAST": 0.0, "SEED_WAIT_S": 5.0,
             "_speaking": False, "_speak_proc": None, "_dispatch_busy": False}
    for k, v in stubs.items():
        monkeypatch.setattr(eb, k, v)
    monkeypatch.setattr(eb, "QUESTION_OPENS", True)
    monkeypatch.setattr(eb.own_voice, "mode", lambda: "off")
    monkeypatch.setenv("EAR_BRIDGE_OWN_VOICE", "off")
    with pytest.raises(_Stop):
        eb.main()
    return events, sent, spoken


def _stop_if(n, want):
    if n >= want:
        raise _Stop()


def _opened(events):
    return [e for e in events if e.get("event") == "session_open" and e.get("why") == "her_question"]


def test_the_five_rows_a_yes_sends_the_held_line(monkeypatch, tmp_path):
    ev, sent, spoken = _loop(monkeypatch, tmp_path, [(HELD, "krista"), ("Yes, it is. Please.", "krista")])
    assert sent and sent[0].startswith(HELD), sent
    assert "Please." in sent[0] and sent[0] != "Yes, it is. Please."
    assert not _opened(ev)
    assert any(e.get("event") == "session_open_skipped" for e in ev)
    assert any(e.get("event") == "session_reopen" for e in ev)


def test_switch_off_is_todays_road_the_held_line_is_lost(monkeypatch, tmp_path):
    ev, sent, spoken = _loop(monkeypatch, tmp_path, [(HELD, "krista"), ("Yes, it is. Please.", "krista")], owns="0")
    assert _opened(ev)
    assert sent and HELD not in sent[0]


def test_a_no_ends_the_window_and_nothing_is_sent(monkeypatch, tmp_path):
    ev, sent, spoken = _loop(monkeypatch, tmp_path, [(HELD, "krista"), ("No, not you.", "krista"), ("x", "krista")])
    assert sent == [] and not _opened(ev)
    assert A.state().get("closed") == "no"


def test_a_wake_word_in_the_answer_ends_the_window(monkeypatch, tmp_path):
    ev, sent, spoken = _loop(monkeypatch, tmp_path, [(HELD, "krista"), ("Hey Crissa, yes.", "krista"), ("x", "krista")],
                             wake="Crissa")
    assert A.state().get("closed") == "called"
    assert not any(e.get("event") == "session_reopen" for e in ev)


def test_the_windows_clock_still_ends_it():
    A.note_end(1000.0, "timeout")
    assert A.hear(HELD, pid="k", uid="k", now=1001.0, work_open=False)["act"] == "ask"
    assert A.owns_answer(1002.0)
    assert not A.owns_answer(1000.0 + 181.0)               # silence: the window's own clock
    assert A.hear("Yes.", pid="k", uid="k", now=1000.0 + 181.0)["act"] == "none"


def test_owns_answer_needs_an_ask_the_on_mode_and_the_switch(monkeypatch):
    A.note_end(1000.0, "timeout")
    assert not A.owns_answer(1001.0)                       # nothing asked yet
    A.hear(HELD, pid="k", uid="k", now=1001.0)
    assert A.owns_answer(1002.0)
    monkeypatch.setenv(OWNS, "0")
    assert not A.owns_answer(1002.0)
    monkeypatch.delenv(OWNS)
    monkeypatch.setenv(A.SWITCH_ENV, "report")
    A.note_end(2000.0, "timeout")
    A.hear(HELD, pid="k", uid="k", now=2001.0)
    assert not A.owns_answer(2002.0)                       # report mode: the bridge says nothing, so nothing to own


def test_an_ordinary_question_of_hers_still_opens_a_session(monkeypatch, tmp_path):
    """QUESTION_OPENS unchanged: no window (or no ask) = the 20 s session opens as before."""
    monkeypatch.setattr(eb, "HOME", tmp_path)
    assert not A.owns_answer(time.time())
    ev, sent, spoken = _loop_plain(monkeypatch, tmp_path)
    assert _opened(ev) and sent == ["Let's read something together."]


def _loop_plain(monkeypatch, tmp_path):
    import test_round17_talk_20261013 as R
    return R._loop(monkeypatch, tmp_path) + (None,)
