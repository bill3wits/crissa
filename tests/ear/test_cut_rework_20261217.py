"""b30 12-17 cut_rework (CRISSA_CUT_REWORK): his words cut her answer -> one to-do (her cut point + his additions in order),
carried in the turn note until a reply that carried it ends unstopped; culled when moot, late or old. Shapes of the turns logged
12-17 12:14-12:15 (invented wording); no network."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import cut_rework as R  # noqa: E402

REC = {"request": "Actually, I was testing the interrupt. And it was you as the object of a phrase.",
       "said": "Got it, so you were testing whether saying something while I'm reading would interrupt me",
       "last_sentence": "Got it, so you were testing whether saying something while I'm reading would interrupt me.",
       "next_sentence": "You wanted it to stop me right there."}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setenv(R.ENV, "1")
    R.clear()
    yield
    R.clear()


def test_his_cut_makes_a_finish_item_and_the_note_carries_his_words():
    assert R.on_cut(REC, "over_line_stop", reading=False, now=100.0)
    note, why = R.note_for("failed, but we're fixing it.", now=101.0)
    assert why == "carried"
    assert 'You were answering: "Actually, I was testing' in note
    assert '1) "failed, but we\'re fixing it."' in note
    assert "Answer the User's additions first" in note and "if you want more, let me know" in note
    assert len(note) < 1300


def test_rapid_fire_additions_are_entries_and_a_grown_turn_replaces_its_own():
    R.on_cut(REC, "mic_hold", reading=False, now=100.0)
    R.note_for("Make it shorter.", now=101.0)
    R.note_for("Make it shorter. And use the Denver one.", now=102.0)       # the same turn, restarted with more words
    R.note_for("Also the chart.", now=103.0)
    note, _ = R.note_for("Also the chart.", now=103.5)                       # asked again: no new entry
    assert '1) "Make it shorter. And use the Denver one."' in note and '2) "Also the chart."' in note and "3)" not in note


def test_at_most_four_additions():
    R.on_cut(REC, "barge_turn", reading=False, now=100.0)
    for i in range(7):
        note, _ = R.note_for("Point number %d is here." % i, now=101.0 + i)
    assert "Point number 3" in note and "Point number 6" in note and "Point number 2" not in note


def test_done_when_a_reply_that_carried_it_ends_unstopped():
    R.on_cut(REC, "over_line_stop", reading=False, now=100.0)
    assert R.turn_done(stopped=True) == ""          # the cut turn itself carried nothing
    R.note_for("failed, but we're fixing it.", now=101.0)
    assert R.turn_done(stopped=False) == "done"
    assert R.pending() is None


def test_a_cut_of_the_rework_keeps_her_first_point():
    R.on_cut(REC, "over_line_stop", reading=False, now=100.0)
    R.note_for("failed, but we're fixing it.", now=101.0)
    R.on_cut(dict(REC, request="failed, but we're fixing it."), "mic_hold", reading=False, now=105.0)
    note, _ = R.note_for("And the fix is a rule.", now=106.0)
    assert 'You were answering: "Actually, I was testing' in note
    assert '1) "failed, but' in note and '2) "And the fix is a rule."' in note


@pytest.mark.parametrize("words", ["Never mind.", "Skip it.", "Forget it.", "Stop.", "That's all, thanks."])
def test_moot_words_cull_it(words):
    R.on_cut(REC, "over_line_stop", reading=False, now=100.0)
    assert R.note_for(words, now=101.0) == ("", "moot")
    assert R.pending() is None


def test_no_turn_in_time_and_old_age():
    R.on_cut(REC, "over_line_stop", reading=False, now=100.0)
    assert R.note_for("Later words.", now=100.0 + R.START_S + 1) == ("", "no_turn_in_time")
    R.on_cut(REC, "over_line_stop", reading=False, now=200.0)
    R.note_for("first", now=201.0)
    assert R.note_for("much later", now=200.0 + R.MAX_AGE_S + 1) == ("", "aged_out")


@pytest.mark.parametrize("why,reading", [("over_line_pause", False), ("speak_timeout", False), ("job_cut", False),
                                         ("over_line_stop", True), ("heard_over_act", True)])
def test_not_for_a_reading_a_pause_or_a_cut_not_his(why, reading):
    assert R.on_cut(REC, why, reading=reading, now=100.0) is False
    assert R.pending() is None


def test_off_is_today(monkeypatch):
    monkeypatch.setenv(R.ENV, "0")
    assert R.on_cut(REC, "over_line_stop", reading=False, now=100.0) is False


def test_bridge_abort_mouth_arms_it(monkeypatch):
    from crissa_bridge import ear_bridge as eb
    rows = []
    monkeypatch.setattr(eb, "_log", rows.append)
    monkeypatch.setattr(eb.cancels, "record", lambda why, r: dict(REC, summary="s"))
    monkeypatch.setattr(eb.held_act, "reading_now", lambda token: False)
    monkeypatch.setattr(eb.heard_roll, "note", lambda *a, **k: None)
    monkeypatch.setattr(eb, "_speaking", True)
    monkeypatch.setattr(eb, "_speak_proc", None)
    try:
        eb.abort_mouth("over_line_stop")
    except Exception:  # noqa: BLE001 - the rest of the abort reaches for the voice; the record is what is tested
        pass
    assert R.pending() is not None
    assert [r for r in rows if r.get("event") == "cut_todo"][0]["act"] == "finish"
