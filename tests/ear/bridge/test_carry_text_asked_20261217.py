"""b30 12-17 (EAR_BRIDGE_CARRY_TEXT_ASKED): the text she showed rides her next turn's carry note only when that turn asks her to
read (or goes on with a reading). 12:14:30 'I was just reading the book.' carried 4,717 characters because any turn with 'read'
in it counted. Invented turns; no network."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as B  # noqa: E402
from crissa_bridge import todo_carry as T  # noqa: E402

SHOWN = "In the beginning the sky and the sea were new. " * 80        # ~3,800 characters, an invented shown text


def _carry(monkeypatch):
    monkeypatch.setenv(T.CARRY_ENV, "1")
    c = T.Carry()
    c.turn_start()
    c.note_ran([{"name": "display", "args": json.dumps({"what": "text", "title": "The Book", "text": SHOWN}), "result": "shown"}])
    c.end_turn("Put The Book on the screen.", "It is up.", now=10.0)
    return c


def _note(c, text, read_note=""):
    """The bridge's own call (dispatch): the whole text on an ask to read or a go-on, else the opening."""
    read_turn = B.reading_turn(text)[0] or bool(read_note)
    asked = T.asked_to_read(text, also=B.read_aloud_ask)
    cap = None if (asked or read_note or not T.text_asked_on()) else T.MENTION_TEXT_CHARS
    return c.note_for(text, reading=bool(read_turn or asked), now=11.0, text_chars=cap)


def test_default_on_and_kill(monkeypatch):
    monkeypatch.delenv(T.TEXT_ASKED_ENV, raising=False)
    assert T.text_asked_on() is True
    assert T.text_asked_on({T.TEXT_ASKED_ENV: "0"}) is False


def test_a_remark_with_read_in_it_carries_no_text(monkeypatch):
    monkeypatch.delenv(T.TEXT_ASKED_ENV, raising=False)
    c = _carry(monkeypatch)
    line = "I was just reading the book."
    assert B.reading_turn(line)[0]                            # the broad rule still calls it a reading turn
    note = _note(c, line)
    assert "The text you showed, word for word" not in note and "The opening of the text you showed" in note
    assert len(note) < 1700 and len(SHOWN) > 3500


def test_an_ask_to_read_still_carries_the_text(monkeypatch):
    monkeypatch.delenv(T.TEXT_ASKED_ENV, raising=False)
    c = _carry(monkeypatch)
    for line in ("Can you start reading from it?", "Read it to me.", "Read from the top."):
        note = _note(c, line)
        assert "The text you showed, word for word" in note and SHOWN.strip()[-40:] in note, line


def test_a_go_on_carries_the_text(monkeypatch):
    monkeypatch.delenv(T.TEXT_ASKED_ENV, raising=False)
    c = _carry(monkeypatch)
    note = _note(c, "Go on.", read_note=" You were reading aloud ...")
    assert "The text you showed, word for word" in note


def test_off_is_today(monkeypatch):
    monkeypatch.setenv(T.TEXT_ASKED_ENV, "0")
    c = _carry(monkeypatch)
    assert "The text you showed, word for word" in _note(c, "I was just reading the book.")


def test_a_turn_with_no_reading_in_it_carries_no_text(monkeypatch):
    monkeypatch.delenv(T.TEXT_ASKED_ENV, raising=False)
    c = _carry(monkeypatch)
    assert "text you showed" not in _note(c, "What time is it?")


def test_the_bridge_wires_it():
    src = open(B.__file__).read()
    assert "todo_carry.text_asked_on()" in src and "todo_carry.MENTION_TEXT_CHARS" in src
