"""b30 12-17 reading_keep (EAR_BRIDGE_READING_KEEPS): a remark over a READING never stops it; a stop word, her name, a
question or request to her, a correction still do. Both roads: the over-line model's STOP / PAUSE and heard_over's act.
Invented lines plus the shapes of the ones logged 12-17 12:14-12:16; no network (stubs)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import reading_keep as K  # noqa: E402

REMARKS = ["Yes.", "Yeah.", "Okay.", "I was just reading the book.", "failed, but we're fixing it.",
           "Oh, it is just the assistant reading the book.", "What a long chapter.", "Fair enough.", "No idea.",
           "That's good.", "No. Right.", "Interrupt wasn't working. Now it seems to be working.",
           "Okay. Continue where you left off.", "Please continue from where you left off in Genesis."]
STOPS = [("Wait.", "stop"), ("Stop.", "stop"), ("Hold on a second. I want to ask you something.", "stop"),
         ("Pause.", "stop"), ("That's enough.", "stop"), ("Okay, that's it.", "stop"), ("That's good. Thank you.", "stop"),
         ("No, no, no.", "stop"), ("Wait. That is not what I asked for.", "stop"),
         ("That is not what I asked for.", "correction"), ("Wrong chapter.", "correction"),
         ("You skipped a verse.", "correction"), ("What time is it?", "question"), ("Did you see that?", "question"),
         ("What's a fair offer on this?", "question"), ("How big is the fund? Let's say.", "question"),
         ("Could you read Genesis for me?", "question"), ("You can pull it down.", "request"),
         ("Let me try that again. Read Genesis one.", "request"), ("Chapter Two, please.", "request"),
         ("Just give me an opinion then.", "request"), ("Do a comparison.", "request"), ("Hello. Hello.", "call")]


@pytest.mark.parametrize("line", REMARKS)
def test_remarks_keep_the_reading(line):
    assert K.may_stop(line) == (False, "remark")


@pytest.mark.parametrize("line,why", STOPS)
def test_stops_still_stop(line, why):
    assert K.may_stop(line) == (True, why)


def test_her_name_stops():
    assert K.may_stop("I was reading too", named=True) == (True, "name")


def test_mode_default_on_report_off():
    assert K.mode({}) == "on"
    assert K.mode({K.ENV: "report"}) == "report"
    assert K.mode({K.ENV: "0"}) == "off"


def _rig(monkeypatch, reading=True, model="STOP"):
    rows, sent, aborts = [], [], []
    monkeypatch.setattr(eb, "_log", rows.append)
    monkeypatch.setattr(eb.held_act, "reading_now", lambda token: reading)
    monkeypatch.setattr(eb.over_line, "decide", lambda *a, **k: {"action": model, "say": "Oh, nice.", "by": "model"})
    monkeypatch.setattr(eb, "abort_mouth", lambda reason="": aborts.append(reason))
    monkeypatch.setattr(eb, "schedule_dispatch", lambda u, m: sent.append(u))
    monkeypatch.setattr(eb, "speak_blocking", lambda *a, **k: None)
    monkeypatch.setattr(eb, "_speaking", True)
    monkeypatch.setattr(eb, "_dispatch_busy", False)
    monkeypatch.setattr(eb.heard_roll, "note", lambda *a, **k: None)
    return rows, sent, aborts


def test_over_line_stop_on_a_remark_is_kept(monkeypatch):
    monkeypatch.setenv(K.ENV, "1")
    rows, sent, aborts = _rig(monkeypatch)
    eb._over_line_run("I was just reading the book.", {})
    ol = [r for r in rows if r.get("event") == "over_line"][0]
    assert ol["action"] == "CONTINUE" and aborts == []
    kept = [r for r in rows if r.get("event") == "reading_kept"][0]
    assert kept["road"] == "over_line" and kept["model"] == "STOP" and kept["kept"] is True
    assert sent == ["I was just reading the book."]       # answered after her line, never dropped


@pytest.mark.parametrize("line", ["Wait.", "What time is it?"])
def test_over_line_stop_on_a_real_stop_stands(monkeypatch, line):
    monkeypatch.setenv(K.ENV, "1")
    rows, _sent, aborts = _rig(monkeypatch)
    eb._over_line_run(line, {})
    assert [r for r in rows if r.get("event") == "over_line"][0]["action"] == "STOP"
    assert aborts == ["over_line_stop"]
    assert not [r for r in rows if r.get("event") == "reading_kept"]


def test_report_mode_logs_and_stops_as_today(monkeypatch):
    monkeypatch.setenv(K.ENV, "report")
    rows, _sent, aborts = _rig(monkeypatch)
    eb._over_line_run("failed, but we're fixing it.", {})
    assert aborts == ["over_line_stop"]
    assert [r for r in rows if r.get("event") == "reading_kept"][0]["kept"] is False


def test_off_is_today_no_row(monkeypatch):
    monkeypatch.setenv(K.ENV, "0")
    rows, _sent, aborts = _rig(monkeypatch)
    eb._over_line_run("failed, but we're fixing it.", {})
    assert aborts == ["over_line_stop"] and not [r for r in rows if r.get("event") == "reading_kept"]


def test_not_reading_is_today(monkeypatch):
    monkeypatch.setenv(K.ENV, "1")
    rows, _sent, aborts = _rig(monkeypatch, reading=False)
    eb._over_line_run("I was just reading the book.", {})
    assert aborts == ["over_line_stop"]


def test_heard_over_act_skips_a_remark(monkeypatch):
    monkeypatch.setenv(K.ENV, "1")
    _rig(monkeypatch)
    monkeypatch.setattr(eb.held_act, "on", lambda: True)
    monkeypatch.setattr(eb, "hear_session_open", lambda: True)
    assert eb._held_act_wanted("Yes.") == (False, "reading_kept")
    assert eb._held_act_wanted("Did you skip a verse?") == (True, "reading")
    monkeypatch.setenv(K.ENV, "0")
    assert eb._held_act_wanted("Yes.") == (True, "reading")


# -- his name rule 12-17 12:2x: 'This is subject/object. If [about her] then no interrupt. If her name alone, stop. If to her
# not about her then stop'
ABOUT = ["Oh it is just Crissa reading the book.", "I told Crissa about it.", "Crissa reads well.", "Ask Crissa.",
         "I was reading with Crissa.", "Good. Crissa is reading Genesis."]
ALONE = ["Crissa.", "Crissa?", "Hey Crissa.", "Thanks, Crissa.", "Stop, Crissa."]
TO_HER = ["Crissa, wait.", "Crissa, could you continue?", "Okay Crissa that is good.", "Crissa what time is it",
          "Crissa read the next one", "Are you there Crissa?", "Okay, Crissa, read the next one.", "Crissa is that right?"]


@pytest.mark.parametrize("line", ABOUT)
def test_name_about_her_keeps(line):
    assert K.name_role(line) == "about"
    assert K.may_stop(line, named=True) == (False, "remark")


@pytest.mark.parametrize("line", ALONE)
def test_name_alone_stops(line):
    assert K.name_role(line) == "alone"
    assert K.may_stop(line, named=True)[0] is True


@pytest.mark.parametrize("line", TO_HER)
def test_name_to_her_stops(line):
    assert K.name_role(line) == "to_her"
    assert K.may_stop(line, named=True)[0] is True


def test_name_about_her_off_is_today(monkeypatch):
    monkeypatch.setenv(K.ABOUT_ENV, "0")
    assert K.may_stop("Crissa reads well.", named=True) == (True, "name")


def test_name_interrupt_skips_talk_about_her(monkeypatch):
    rows = []
    monkeypatch.setattr(eb, "_log", rows.append)
    monkeypatch.setenv(K.ABOUT_ENV, "1")
    assert eb.name_interrupt_hit("Crissa is reading Genesis.", speaking=True, busy=False) is False
    assert [r for r in rows if r.get("event") == "name_about_her"][0]["kept"] is True
    assert eb.name_interrupt_hit("Crissa, wait.", speaking=True, busy=False) is True
    monkeypatch.setenv(K.ABOUT_ENV, "0")
    assert eb.name_interrupt_hit("Crissa is reading Genesis.", speaking=True, busy=False) is True


def test_stop_by_name_rule_skips_talk_about_her(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_STOP_BY_NAME", "1")
    monkeypatch.setenv(K.ABOUT_ENV, "1")
    asked = []
    got = eb.over_line.decide("Oh it is just Crissa reading the book.", {}, lambda m: asked.append(1) or "IGNORE")
    assert got["action"] == "IGNORE" and asked                     # not STOP by rule: the model was asked
    got = eb.over_line.decide("Crissa, that's enough.", {}, lambda m: "CONTINUE")
    assert got["action"] == "STOP"


def test_over_line_about_her_over_an_answer_continues(monkeypatch):
    monkeypatch.setenv(K.ENV, "1")
    monkeypatch.setenv(K.ABOUT_ENV, "1")
    rows, sent, aborts = _rig(monkeypatch, reading=False)
    eb._over_line_run("It is just Crissa reading the book.", {})
    assert aborts == [] and [r for r in rows if r.get("event") == "reading_kept"][0]["road"] == "over_line_about_her"


# -- his backchannel rule 12-17 12:2x: 'my small replies get posted but ignored ... a pause then keep going after agree yeah'
BACK = ["Yeah.", "I see.", "Okay, got it.", "Mm-hm, right.", "Uh-huh.", "That makes sense.", "Sure.", "Okay. Okay."]
NOT_BACK = ["Thank you.", "No.", "Wait.", "Yeah, and you can react like that.", "Right, so what about chapter two?"]


@pytest.mark.parametrize("line", BACK)
def test_backchannel(line):
    assert K.backchannel(line) is True


@pytest.mark.parametrize("line", NOT_BACK)
def test_not_backchannel(line):
    assert K.backchannel(line) is False


def test_over_line_backchannel_is_ignored_by_rule(monkeypatch):
    monkeypatch.setenv(K.BACKCHANNEL_ENV, "1")
    got = eb.over_line.decide("I see.", {}, lambda m: "STOP")
    assert got == {"action": "IGNORE", "say": "", "by": "a backchannel"}
    monkeypatch.setenv(K.BACKCHANNEL_ENV, "0")
    assert eb.over_line.decide("I see.", {}, lambda m: "STOP")["action"] == "STOP"


def test_heard_over_backchannel_is_posted_not_held(monkeypatch):
    rows, notes, held = [], [], []
    monkeypatch.setattr(eb, "_log", rows.append)
    monkeypatch.setattr(eb.heard_roll, "note", lambda *a, **k: notes.append(a))
    monkeypatch.setattr(eb.held_over, "note", lambda *a, **k: held.append(a) or None)
    monkeypatch.setenv(K.BACKCHANNEL_ENV, "1")
    got = eb.barge_from_ear({"phase": "heard_over", "text": "Yeah.", "person_id": "u"})
    assert got["why"] == "backchannel" and not held and notes
    assert [r for r in rows if r.get("event") == "backchannel"][0]["kept"] is True
    monkeypatch.setenv(K.BACKCHANNEL_ENV, "report")
    eb.barge_from_ear({"phase": "heard_over", "text": "Yeah.", "person_id": "u"})
    assert held                                                   # report: today's road, and a row
