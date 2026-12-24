"""b30 12-22: his guidance said over an ANSWER acts at once (the reading-keep word rule is for readings).
Rows from 12-22 15:21 (his 'I think they just caught the ship.', own verdict HIS 0.555, model STOP) and 13:58 ('Yeah.', UNMATCHED 0.137).
The verdict travels on meta (own_class, own_sim) from the per-turn loop to _over_line_run. No audio, no model, no network."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from crissa_bridge import ear_bridge as eb
from crissa_bridge import reading_keep as K

SW = "EAR_BRIDGE_READING_KEEPS_ANSWER"
SHIP = "I think they just caught the ship."
BOOK = "oh it is just crissa reading the book"


def _rig(monkeypatch, model="STOP", explicit=False):
    rows, sent, aborts = [], [], []
    monkeypatch.setenv(K.ENV, "1")
    monkeypatch.setattr(eb, "_log", rows.append)
    monkeypatch.setattr(eb.held_act, "reading_now", lambda token: True)
    monkeypatch.setattr(eb.held_act, "reading_turn", lambda token: explicit)
    monkeypatch.setattr(eb.over_line, "decide", lambda *a, **k: {"action": model, "say": "", "by": "model"})
    monkeypatch.setattr(eb, "abort_mouth", lambda reason="": aborts.append(reason))
    monkeypatch.setattr(eb, "schedule_dispatch", lambda u, m: sent.append(u))
    monkeypatch.setattr(eb, "speak_blocking", lambda *a, **k: None)
    monkeypatch.setattr(eb, "_speaking", True)
    monkeypatch.setattr(eb, "_dispatch_busy", False)
    monkeypatch.setattr(eb.heard_roll, "note", lambda *a, **k: None)
    return rows, sent, aborts


def _act(rows):
    return [r for r in rows if r.get("event") == "over_line"][-1]["action"]


def _ev(rows, name):
    return [r for r in rows if r.get("event") == name]


HIS = {"own_class": "HIS", "own_sim": 0.555}


@pytest.mark.parametrize("model", ["STOP", "PAUSE"])
def test_answer_his_voice_model_verdict_stands(monkeypatch, model):
    rows, sent, aborts = _rig(monkeypatch, model)
    eb._over_line_run(SHIP, dict(HIS))
    assert _act(rows) == model
    assert aborts and _ev(rows, "answer_yielded") and not _ev(rows, "answer_kept") and not _ev(rows, "over_line_queued")
    r = _ev(rows, "answer_yielded")[0]
    assert r["own"] == "HIS" and r["sim_person"] == 0.555 and r["model"] == model and r["mode"] == "his" and r["why"]


@pytest.mark.parametrize("meta", [{"own_class": "UNMATCHED", "own_sim": 0.137}, {"own_class": "NOBODY", "own_sim": 0.05}, {}])
def test_answer_other_or_no_verdict_is_kept(monkeypatch, meta):
    rows, sent, aborts = _rig(monkeypatch)
    eb._over_line_run("Yeah.", dict(meta))
    assert _act(rows) == "CONTINUE" and not aborts and _ev(rows, "answer_kept") and not _ev(rows, "answer_yielded")


def test_reading_turn_his_voice_is_kept_as_today(monkeypatch):
    rows, sent, aborts = _rig(monkeypatch, explicit=True)
    eb._over_line_run(BOOK, dict(HIS))
    assert _act(rows) == "CONTINUE" and not aborts and _ev(rows, "reading_kept") and not _ev(rows, "answer_kept")


def test_reading_turn_by_turn_reading_flag(monkeypatch):
    rows, sent, aborts = _rig(monkeypatch)
    monkeypatch.setattr(eb, "_cancel_token", 7)
    monkeypatch.setitem(eb._TURN_READING, "token", 7)
    monkeypatch.setitem(eb._TURN_READING, "on", True)
    eb._over_line_run(BOOK, dict(HIS))
    assert _act(rows) == "CONTINUE" and _ev(rows, "reading_kept")


@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("line", ["Stop.", "Hold on, wait.", "Crissa, stop reading.", "What time is it?", "That's not what I asked for."])
def test_stop_name_question_unchanged(monkeypatch, line, explicit):
    rows, sent, aborts = _rig(monkeypatch, explicit=explicit)
    eb._over_line_run(line, dict(HIS))
    assert _act(rows) == "STOP" and not _ev(rows, "answer_kept") and not _ev(rows, "answer_yielded")


def test_switch_1_is_today(monkeypatch):
    monkeypatch.setenv(SW, "1")
    rows, sent, aborts = _rig(monkeypatch)
    eb._over_line_run(SHIP, dict(HIS))
    assert _act(rows) == "CONTINUE" and not aborts and _ev(rows, "reading_kept") and not _ev(rows, "answer_yielded")
    assert _ev(rows, "answer_kept")[0]["mode"] == "1"


@pytest.mark.parametrize("meta", [dict(HIS), {"own_class": "UNMATCHED", "own_sim": 0.137}, {}])
def test_switch_0_every_answer_yields(monkeypatch, meta):
    monkeypatch.setenv(SW, "0")
    rows, sent, aborts = _rig(monkeypatch)
    eb._over_line_run("Yeah.", dict(meta))
    assert _act(rows) == "STOP" and aborts and _ev(rows, "answer_yielded")


def test_switch_0_does_not_touch_a_reading_turn(monkeypatch):
    monkeypatch.setenv(SW, "0")
    rows, sent, aborts = _rig(monkeypatch, explicit=True)
    eb._over_line_run(BOOK, dict(HIS))
    assert _act(rows) == "CONTINUE"


def test_reading_keep_off_or_report_changes_nothing(monkeypatch):
    for v in ("report", "0"):
        rows, sent, aborts = _rig(monkeypatch)
        monkeypatch.setenv(K.ENV, v)
        eb._over_line_run(SHIP, dict(HIS))
        assert _act(rows) == "STOP" and not _ev(rows, "answer_yielded")


def test_verdict_rides_the_meta_in_the_source():
    src = Path(eb.__file__).read_text(encoding="utf-8")
    assert re.search(r'_ov = own_verdict\.read\(t\) if own_verdict\.mode\(\) != "0" else None', src)
    assert '"own_class": _ov.get("class")' in src
    assert '_reading_keeps(user, "over_line", str(got.get("action")), meta)' in src
