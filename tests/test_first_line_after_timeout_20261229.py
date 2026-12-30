"""b31 12-29: the first line after a session's quiet window ran out was dropped as 'paused' (the end was declared only at the
end of the pass that heard it). Now the end is declared first, so the line reaches the after-end judgement; a line whose
speech began inside the window is a session turn. main() on stubs, no sound, no network."""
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


class _Stop(BaseException):
    pass


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    for k in (A.SWITCH_ENV, A.JUDGE_S_ENV, "CRISSA_NAME_ABOUT_HER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_IDENTITY", str(tmp_path / "identity"))
    monkeypatch.setenv("HOUSE_VOICE_CACHE_URL", "")
    monkeypatch.setenv("HOUSE_HEAR_HEALTH_URL", "")
    A.reset()
    monkeypatch.setitem(eb._SPOKE, "end", 0.0)
    yield
    A.reset()


def _loop(monkeypatch, tmp_path, second, *, started_in_window, session_sec=0.4, who="krista", tail_s=0.0, more=None, same_batch=None):
    """tick 3: a wake line opens a session (0.4 s window); tick 4 (after the window): `second`. Returns (events, sent)."""
    monkeypatch.setattr(eb, "HOME", tmp_path)
    monkeypatch.setattr(eb.heard_roll, "HOME", tmp_path)
    monkeypatch.setattr(eb.cancels, "HOME", tmp_path)
    (tmp_path / "init-run.json").write_text(json.dumps({"status": "done"}))
    events, sent = [], []
    ticks = {"n": 0, "t_open": None, "i": 0}
    gate = tmp_path / "gate.json"
    gate.write_text(json.dumps({"schema": "house_tts_gate/v1", "speaking": False, "last_reply": "x", "who": "crissa",
                                "notice": "", "updated_ts": time.time() - 100, "air_at": time.time() - 102,
                                "air_until": time.time() - 100}))

    def mk(text, start=None, who="krista"):
        now = time.time()
        t = {"ts": now, "text": text, "person_id": who, "via": "ear",
             "stamp": {"person_id": who, "voice_emb_sim": 0.9 if who else 0.1, "source": "voice_emb"}}
        if start is not None:
            t["speech_start_ts"] = start
        return t

    def get(url, timeout=1.5):
        if url != eb.STT_TURNS:
            return {}
        ticks["n"] += 1
        n = ticks["n"]
        if n <= 2:
            return {"turns": []}
        if n == 3:
            ticks["t_open"] = time.time()
            return {"turns": [mk("Krista, hello there.")]}
        if n == 4:
            time.sleep(session_sec + 0.5)                 # the window runs out unseen
            now = time.time()
            first = [mk(second, (ticks["t_open"] + 0.2) if started_in_window else now - 0.1, who)]
            return {"turns": [mk(w, now + d, p) for w, p, d in (same_batch or [])] + first}    # the ear lists the newest first
        if more is not None and ticks["i"] < len(more):   # each later poll: one batch of (words, who, speech start from now)
            time.sleep(0.3)
            batch = more[ticks["i"]]
            ticks["i"] += 1
            return {"turns": [mk(w, time.time() + d, p) for w, p, d in batch]}
        if ticks.setdefault("t_second", time.time()) + tail_s > time.time():
            return {"turns": []}
        raise _Stop()

    stubs = {"_get": get, "_log": events.append, "_reset_speech_logs": lambda: None,
             "start_abort_listener": lambda: None, "voice_on_cached": lambda: True,
             "_tool_hold_active": lambda: None, "request_session_look": lambda **kw: {},
             "own_voice_gate_paths": lambda: [gate], "is_mouth_echo": lambda t: False,
             "house_mouth_on_air": lambda *a, **k: False, "user_id_from_mode": lambda: "krista",
             "user_voice_prints": lambda u: 3, "resume_pending": lambda now=None: False,
             "is_oracle_feed": lambda t: False, "is_spoken_via": lambda t: True,
             "clear_session_board": lambda: None, "listening_off": lambda why: None,
             "schedule_dispatch": lambda u, m: sent.append(u),
             "speak_blocking": lambda line, *a, **k: None,
             "pa_yield_for_hear": lambda *a, **k: None, "pending_phase": lambda: "",
             "render_skips_crissa": lambda: False, "ear_still_hearing": lambda *a, **k: False,
             "wake_match": lambda text: {"hit": "Krista" in text},
             "_job_near": lambda now=None: False, "SESSION_SEC": session_sec,
             "PA_PLAY": tmp_path / "announce-play.json", "POLL": 0.01, "FLUSH_FAST": 0.0, "SEED_WAIT_S": 5.0,
             "_speaking": False, "_speak_proc": None, "_dispatch_busy": False}
    for k, v in stubs.items():
        monkeypatch.setattr(eb, k, v)
    monkeypatch.setattr(eb.own_voice, "mode", lambda: "off")
    monkeypatch.setenv("EAR_BRIDGE_OWN_VOICE", "off")
    with pytest.raises(_Stop):
        eb.main()
    return events, sent


def _n(ev, name, **kw):
    return [e for e in ev if e.get("event") == name and all(e.get(k) == v for k, v in kw.items())]


def _skipped_paused(ev):
    return [e for e in ev if e.get("event") in ("crissa_skip", "crissa_skip") and e.get("why") == "paused"]


LINE = "Please read Genesis one for me."


def test_a_first_line_after_timeout_reaches_the_after_end_judgement(monkeypatch, tmp_path):
    ev, sent = _loop(monkeypatch, tmp_path, LINE, started_in_window=False)
    names = [e.get("event") for e in ev]
    assert len(_n(ev, "after_end_window", why="timeout")) == 1
    assert len(_n(ev, "session_end")) == 1
    # the end is declared BEFORE the line is judged; the judgement asks once (the line itself is held by the window)
    assert names.index("after_end_window") < names.index("after_end")
    assert _n(ev, "after_end", act="ask") and _n(ev, "session_check")
    assert not _n(ev, "after_end", act="close", lines=0)


def test_b_a_line_begun_in_the_window_is_a_session_turn(monkeypatch, tmp_path):
    ev, sent = _loop(monkeypatch, tmp_path, LINE, started_in_window=True)
    assert _n(ev, "line_in_window")
    assert not _skipped_paused(ev)
    assert not _n(ev, "after_end_window")
    assert any(LINE in s for s in sent), sent


def test_c_switch_off_is_todays_road(monkeypatch, tmp_path):
    monkeypatch.setenv(A.SWITCH_ENV, "0")
    ev, sent = _loop(monkeypatch, tmp_path, LINE, started_in_window=True)
    assert not _n(ev, "line_in_window")
    assert not _n(ev, "after_end_window")
    assert not any(LINE in s for s in sent)
    assert len(_n(ev, "session_end")) == 1          # still declared once, at the end of the pass, as before
    # the order is today's: the line is gated before the end is declared
    names = [e.get("event") for e in ev]
    gate_i = max(i for i, n in enumerate(names) if n == "hear_gate")
    assert gate_i < names.index("session_end")
    assert _skipped_paused(ev)


WEATHER = "and now the weather for the weekend"


def test_d_other_voices_one_after_another_never_hold_the_session_open(monkeypatch, tmp_path):
    """Three lines of another voice, 0.3 s apart, the first begun inside the window: none is taken, the clock never moves, the
    end is declared once, in the pass that heard the first one."""
    chain = [[("rain on saturday", "ada", -0.25)], [("and sun on sunday", "ada", -0.25)]]
    ev, sent = _loop(monkeypatch, tmp_path, WEATHER, started_in_window=True, who="ada", more=chain)
    assert len(_n(ev, "line_in_window")) == 1                  # the later ones began after the window
    assert not sent
    assert len(_n(ev, "session_end")) == 1
    names = [e.get("event") for e in ev]
    heard = [i for i, n in enumerate(names) if n == "heard"]
    assert names.index("session_end") < heard[-2]              # ended before the second line of the other voice was heard
    assert not _n(ev, "session_kept")


def test_e_a_second_line_of_the_same_poll_is_judged_by_its_own_start(monkeypatch, tmp_path):
    """Another voice begun inside the window, then the User's line begun after it, both in one poll: the User's goes to the
    after-end judgement, it does not ride in on the first."""
    ev, sent = _loop(monkeypatch, tmp_path, WEATHER, started_in_window=True, who="ada", same_batch=[(LINE, "krista", -0.1)])
    assert len(_n(ev, "line_in_window")) == 1
    assert len(_n(ev, "after_end_window", why="timeout")) == 1
    assert not any(LINE in s for s in sent), sent


def test_f_report_changes_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv(A.SWITCH_ENV, "report")
    ev, sent = _loop(monkeypatch, tmp_path, LINE, started_in_window=True)
    assert not _n(ev, "line_in_window")
    assert not any(LINE in s for s in sent)
    names = [e.get("event") for e in ev]
    assert max(i for i, n in enumerate(names) if n == "hear_gate") < names.index("session_end")


def test_g_her_voice_just_ended_keeps_the_session_for_the_line(monkeypatch, tmp_path):
    """A callout ended a moment ago: the window counts from its end (EAR_BRIDGE_IDLE_FROM_VOICE), so the line is a session turn."""
    real = A.keep_until
    monkeypatch.setattr(A, "keep_until", lambda until, end, idle, **k: real(until, time.time() - 0.05, idle, **k))
    ev, sent = _loop(monkeypatch, tmp_path, LINE, started_in_window=False)
    assert _n(ev, "session_kept", why="voice_end")
    assert any(LINE in s for s in sent), sent
