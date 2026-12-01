"""B3, the zero-seam start (2026-11-25, house-rails-09 with house-rails-1d): a PREPARED line is told when the bridge expects
to release it (`--expect-release-at <epoch>`), on the release's own clock, so house-speak can ask the drawing service for
the loop frame on the glass then. Dark: EAR_BRIDGE_PREPARE_RELEASE_AT=1 (off = today's argv). The guess's error is logged
at the release (prepare_used.release_late_ms)."""
from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as B  # noqa: E402
from crissa_bridge import prepare_hold as PH  # noqa: E402
from crissa_bridge import speculate as S  # noqa: E402


def _pack(monkeypatch, final=2.0, gap=0.3):
    monkeypatch.setattr(S, "on", lambda: True)
    monkeypatch.setattr(S, "final_s", lambda: final)
    monkeypatch.setattr(S, "gap", lambda default: gap)
    monkeypatch.setattr(B, "POLL", 0.2)


def test_pack_takes_his_last_heard_speech_plus_final(monkeypatch):
    _pack(monkeypatch)
    monkeypatch.setattr(B, "_last_user_speech", 1000.0)
    st = {"in_utterance": False, "decoding": False, "speech_at": 999.0}
    assert abs(B.expected_release_at(now=1000.5, status=st) - (999.0 + 2.0 + 0.1)) < 1e-6


def test_pack_gap_wins_when_his_speech_was_long_ago(monkeypatch):
    _pack(monkeypatch)
    monkeypatch.setattr(B, "_last_user_speech", 1000.0)
    st = {"speech_at": 990.0}
    assert abs(B.expected_release_at(now=1000.1, status=st) - (1000.0 + 0.3 + 0.1)) < 1e-6


def test_still_speaking_gives_now_plus_final_as_the_floor(monkeypatch):
    _pack(monkeypatch)
    monkeypatch.setattr(B, "_last_user_speech", 1000.0)
    assert abs(B.expected_release_at(now=1001.0, status={"in_utterance": True}) - (1001.0 + 2.0 + 0.1)) < 1e-6
    assert abs(B.expected_release_at(now=1001.0, status={"decoding": True}) - (1001.0 + 2.0 + 0.1)) < 1e-6


def test_house_rule_is_arrival_plus_the_quiet(monkeypatch):
    monkeypatch.setattr(S, "on", lambda: False)
    monkeypatch.setattr(S, "gap", lambda default: 2.0)
    monkeypatch.setattr(B, "_last_user_speech", 1000.0)
    assert B.expected_release_at(now=1000.4, status={}) == 1002.0
    assert B.expected_release_at(now=1003.0, status={}) == 1003.0       # never before now


class _Popen:
    calls = []

    def __init__(self, cmd, **k):
        _Popen.calls.append(cmd)
        self.pid, self.stdin = 1, io.StringIO()

    def poll(self):
        return None


def test_the_flag_rides_only_on_held_lines_and_only_when_given(monkeypatch, tmp_path):
    monkeypatch.setattr(B.subprocess, "Popen", _Popen)
    monkeypatch.setattr(B.tempfile, "mkstemp", lambda **k: (__import__("os").open(tmp_path / "t.txt", 65), str(tmp_path / "t.txt")))
    _Popen.calls.clear()
    B._spawn_speak("Hi.", "crissa", hold=True)                             # off: today's argv
    B._spawn_speak("Hi.", "crissa", hold=True, release_at=1234.56789)
    B._spawn_speak("Hi.", "crissa", release_at=1234.5)                     # not held: never
    a, b, c = _Popen.calls
    assert "--expect-release-at" not in a and a[-1] == "--prepare-hold"
    assert b[-3:] == ["--prepare-hold", "--expect-release-at", "1234.568"]
    assert "--expect-release-at" not in c


def test_the_switch_is_off_by_default_and_wired_before_the_quiet_wait():
    assert B.PREPARE_RELEASE_AT is False
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text()
    run = src.split("    def _kick_clause(clause: str) -> None:", 1)[1].split("\n    def _on_tool_info", 1)[0]
    assert run.index("_exp = expected_release_at() if PREPARE_RELEASE_AT else None") < run.index(
        "prepare_hold.PREP.start(") < run.index("if not _wait_speak_quiet(token):")
    assert "release_at=_exp" in run and "expect=_exp" in run


class _P:
    def __init__(self):
        self.pid, self.stdin = 7, io.StringIO()

    def poll(self):
        return None


def test_the_release_logs_how_late_it_came(monkeypatch):
    logs = []
    prep = PH.Prep()
    prep.start("Hello.", 3, spawn=lambda t: (_P(), None), log=logs.append, expect=100.0)
    monkeypatch.setattr(PH.time, "time", lambda: 100.25)
    assert prep.take("Hello.", 3, log=logs.append) is not None
    assert logs[0]["expect_release_at"] == 100.0 and logs[1] == {"event": "prepare_used", "chars": 6, "release_late_ms": 250}
    logs.clear()
    prep.start("Hi.", 4, spawn=lambda t: (_P(), None), log=logs.append)           # no guess: today's rows
    prep.take("Hi.", 4, log=logs.append)
    assert logs == [{"event": "prepare_started", "chars": 3}, {"event": "prepare_used", "chars": 3}]
