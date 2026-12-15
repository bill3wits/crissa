"""THE READING STUB (14 Dec, the owner's live drill 13:12-13:20): a short spoken reply that echoes a sentence was filed as a
READING because his sentence held the word 'read' (_READ_ASK), then the next unrelated turn rewrote it in her history as
'[I was reading ... aloud; that reading is closed.]', so the brain was told twice the activity had ended. Cure: a reading is filed
(and its text dropped for a stub) only when it was long enough to be worth dropping, or was stopped, or continues a reading.
EAR_BRIDGE_READING_MIN_CHARS (default 300; 0 = as before)."""
from __future__ import annotations

import pytest

from crissa_bridge import ear_bridge as B

DRILL = [
    ("Repeat after me: I read the lease yesterday.", "Got it, repeating back, I read the lease yesterday."),
    ("Repeat after me: She will read it tomorrow.", "She will read it tomorrow."),
    ("Repeat after me: They read the page twice.", "They read the page twice."),
]
LONG = ("Call me Ishmael. Some years ago, never mind how long precisely, having little or no money in my purse, and nothing "
        "particular to interest me on shore, I thought I would sail about a little and see the watery part of the world. " * 3)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_READING_MIN_CHARS", raising=False)
    monkeypatch.setattr(B, "READING_CLOSE", True)
    B._READING_STATE.update(closed_at=0.0, why="")
    B._READING_STATE.pop("drop_note", None)
    yield


def _file(mem, user, said, *, stopped=False, note=""):
    rt, rn = B.reading_turn(user)
    rt = rt or bool(note)
    flag = B.file_as_reading(rt, said, stopped=stopped, continuing=bool(note or rn))
    mem.add(user, said, reading=flag, stopped=stopped, opening=B._opening(said))
    return flag


def test_the_drill_words_do_hit_the_read_pattern():
    """The cause: his sentence held 'read', so the bridge called the turn a reading turn."""
    assert all(B.reading_turn(u)[0] for u, _ in DRILL)


def test_the_six_sentence_drill_keeps_her_exact_words_after_a_new_subject_closes_the_reading(monkeypatch):
    mem = B.ConvoMemory(turns=12, idle_s=999, msg_chars=300)
    monkeypatch.setattr(B, "_CONVO", mem)
    said = []
    for u, a in DRILL * 2:
        assert _file(mem, u, a) is False
        said.append(a)
    B.close_reading("new_subject")                      # the next turn, 'Is it live or recorded?', is another subject
    msgs = mem.messages()
    assert [m["content"] for m in msgs[1::2]] == said
    assert not any("that reading is closed" in m["content"] or "I was reading" in m["content"] for m in msgs)
    assert mem.has_reading() is False and B.reading_record(mem) is None


def test_a_real_long_reading_is_still_filed_and_stubbed_when_closed(monkeypatch):
    mem = B.ConvoMemory(turns=6, idle_s=999, msg_chars=300)
    assert _file(mem, "Please read me the first page of Moby Dick.", LONG) is True
    assert "[read aloud:" in mem.messages()[1]["content"] and mem.has_reading()
    mem.close_reading()
    assert mem.messages()[1]["content"].startswith("[I was reading ") and "that reading is closed" in mem.messages()[1]["content"]


def test_a_long_answer_of_her_own_is_filed_with_or_without_the_word_read():
    mem = B.ConvoMemory(turns=6, idle_s=999, msg_chars=300)
    big = "word " * (max(B.READ_CHUNK, 300) + 50)
    assert B.file_as_reading(False, big, stopped=False, continuing=False) is True


def test_an_interrupted_short_reading_is_still_filed_as_today():
    mem = B.ConvoMemory(turns=6, idle_s=999, msg_chars=300)
    assert _file(mem, "Read me the opening.", "Call me Ishmael. Some years ago", stopped=True) is True
    assert mem.last_reading() and mem.last_reading()["stopped"] is True


def test_a_go_on_continuing_a_reading_is_filed_even_when_short():
    assert B.file_as_reading(True, "And so it went.", stopped=False, continuing=True) is True


def test_a_reply_with_no_read_word_is_never_filed_unless_long():
    assert B.file_as_reading(False, "Sure, that is right.", stopped=False, continuing=False) is False
    assert B.file_as_reading(False, "Sure, that is right.", stopped=True, continuing=False) is False


def test_the_dial_and_off_is_today(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_READING_MIN_CHARS", "0")
    assert B.file_as_reading(True, "I read the lease yesterday.", stopped=False, continuing=False) is True      # as before
    monkeypatch.setenv("EAR_BRIDGE_READING_MIN_CHARS", "30")
    assert B.file_as_reading(True, "x" * 29, stopped=False, continuing=False) is False
    assert B.file_as_reading(True, "x" * 30, stopped=False, continuing=False) is True
    monkeypatch.setenv("EAR_BRIDGE_READING_MIN_CHARS", "junk")
    assert B.file_as_reading(True, "I read the lease yesterday.", stopped=False, continuing=False) is False      # the default 300


def test_the_stub_wording_for_a_real_closed_reading_is_unchanged():
    mem = B.ConvoMemory(turns=6, idle_s=999, msg_chars=300)
    mem.add("Read me the page.", LONG, reading=True, opening="Call me Ishmael.")
    mem.close_reading()
    assert mem.messages()[1]["content"] == "[I was reading Call me Ishmael. aloud; that reading is closed.]"
