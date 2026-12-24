"""b30 mic hold LEARNED FIRST: FAILED LIVE 12-16 15:01-15:03 (his reading: the hold stopped her on her own voice, every
verdict basis no_history, her echo's first speech frames -30.0..-36.5 dB against the -36 dB line). Now the ear learns her
echo level passively from every line she plays (p95 of the frames heard while her line is on the air, less any episode with
someone else in it), and until LEARN_LINES lines are learned the verdict is "learning": echo True for the bridge, the old
rule's answer only as would_echo. No microphone, model, network or sound; the record is a tmp file."""
from __future__ import annotations

import json

import pytest

from crissa_ear import mic_hold as MH

LIVE_ECHO_ONSETS = [-35.5, -32.9, -30.6, -36.5, -30.0]      # 15:01-15:03, her own voice (looks: her_words / no_words)


@pytest.fixture
def L(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_EAR_MIC_HOLD_LEARNED", raising=False)
    MH.METER.clear()
    yield MH.EchoLearner(path=tmp_path / "run" / "mic-hold-echo.json")
    MH.METER.clear()


def _line(L, t0, dbs, eid=None):
    for i, d in enumerate(dbs):
        L.frame(d, True, eid, now=t0 + 0.3 * i)
    L.frame(None, False, None, now=t0 + 0.3 * len(dbs) + 2.0)          # the air is off 2 s: the line closes


def _her_reading_frames(peak=-33.0):
    # her residue over a line: mostly quiet, her loud syllables up to the peak (p95 of 100 frames = the 95th)
    return [-70.0] * 60 + [-45.0] * 30 + [peak - 2.0] * 4 + [peak] * 6


def test_the_live_failure_is_report_only_until_learned(L):
    for d in LIVE_ECHO_ONSETS:
        v = MH.METER.verdict(d, learner=L)
        assert v["basis"] == "learning" and v["echo"] is True                 # the bridge can never hold on it
        assert v["would_echo"] is (d < MH.NO_FLOOR_DB)                         # what the merged rule said: -36.5 only
    assert [MH.METER.verdict(d, learner=L)["would_echo"] for d in LIVE_ECHO_ONSETS] == [False, False, False, True, False]


def test_learned_from_three_lines_and_her_live_onsets_read_as_echo(L):
    for k in range(3):
        _line(L, 1000.0 + 100 * k, _her_reading_frames(-31.0))
    st = L.state(now=1400.0)
    assert st["lines"] == 3 and st["level_db"] == -31.0
    for d in LIVE_ECHO_ONSETS:                                                # every one of them is now hers
        v = MH.METER.verdict(d, now=1400.0, learner=L)
        assert v["basis"] == "learned" and v["echo"] is True and v["floor_db"] == -31.0
    v = MH.METER.verdict(-24.0, now=1400.0, learner=L)                         # a voice 7 dB over her echo: holds
    assert v["basis"] == "learned" and v["echo"] is False


def test_a_line_with_someone_else_in_it_teaches_nothing_from_that_episode(L):
    frames = _her_reading_frames(-40.0)
    for i, d in enumerate(frames):
        L.frame(d, True, None, now=1000.0 + 0.3 * i)
    for i in range(10):                                                      # his voice over her: loud, in episode e1
        L.frame(-22.0, True, "e1", now=1030.0 + 0.3 * i)
    L.episode_done("e1", someone=True)
    L.frame(None, False, None, now=1040.0)
    assert L.state(now=1041.0)["line_p95"] == [-40.0]                        # his -22 dB frames were left out


def test_an_episode_still_open_at_the_lines_end_is_not_learned(L):
    for i, d in enumerate(_her_reading_frames(-40.0)):
        L.frame(d, True, None, now=1000.0 + 0.3 * i)
    for i in range(10):
        L.frame(-20.0, True, "e9", now=1030.0 + 0.3 * i)                    # never ended: not trusted
    L.frame(None, False, None, now=1040.0)
    assert L.state(now=1041.0)["line_p95"] == [-40.0]


def test_short_lines_and_old_lines_do_not_count(L):
    _line(L, 1000.0, [-30.0] * 10)                                            # 3 s: too short to learn from
    assert L.state(now=1100.0)["lines"] == 0
    for k in range(3):
        _line(L, 2000.0 + 100 * k, _her_reading_frames(-31.0))
    assert L.level(now=2400.0) == -31.0
    assert L.level(now=2400.0 + MH.LEARN_KEEP_S + 1000.0) is None             # two days later: learning again


def test_the_record_survives_a_restart_of_the_ear(L, tmp_path):
    for k in range(3):
        _line(L, 1000.0 + 100 * k, _her_reading_frames(-31.0))
    d = json.loads((tmp_path / "run" / "mic-hold-echo.json").read_text())
    assert len(d["lines"]) == 3
    again = MH.EchoLearner(path=tmp_path / "run" / "mic-hold-echo.json")
    assert again.level(now=1400.0) == -31.0


def test_the_switch_off_is_the_merged_rule(L, monkeypatch):
    monkeypatch.setenv("CRISSA_EAR_MIC_HOLD_LEARNED", "0")
    v = MH.METER.verdict(-30.6, learner=L)
    assert v["basis"] == "no_history" and v["echo"] is False                  # the 15:02 hold, as it happened


def test_the_body_carries_the_learning_fields(L):
    b = MH.body("b1", 1000.0, MH.METER.verdict(-30.6, learner=L), now=1000.1)
    assert b["basis"] == "learning" and b["echo"] is True and b["would_echo"] is False and b["need_lines"] == 3
