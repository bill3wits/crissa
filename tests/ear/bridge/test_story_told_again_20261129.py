"""A STORY ASKED AGAIN IS TOLD AGAIN (EAR_BRIDGE_PROMPT_CLEAN, builder B2 for foreman ff, 2026-11-29).

Candidate B's pre-check, the scratch kit's bridge.log: "Tell me a story of about two hundred words about a lighthouse keeper
and a lost ship" was told at 09:52:34 (1,441 characters) and 09:54:25 (1,496), then refused at 09:56:20 ("I'm sorry, but I
can't tell that story.", her first clause 466 ms after the ask, no tool, no second round), and the refusal repeated at
09:57:26 and 09:57:47 with it in her history. Nothing in the route differs from candidate A (no reading turn, no retry, no
mid-tool hold on a first ask); what differs is the text: her two stories sat in her history as "[read aloud: 1496
characters ...]" under the note "Earlier you read something aloud to them", beside candidate B's new rules that a text read
aloud is FETCHED (web_read show=true, recall "does not hold public texts ... books") and never typed by her. The sentences
can only be proven by the replay; this pins the text and the history label."""
from __future__ import annotations

from crissa_bridge import ear_bridge as B
from crissa_bridge import own_tools

ASK = "Tell me a story of about two hundred words about a lighthouse keeper and a lost ship."
STORY = ("The lighthouse keeper had watched the sea for thirty years, but tonight the waves were different. " * 15).strip()


def test_a_story_ask_is_not_a_reading_turn():
    assert B.reading_turn(ASK) == (False, "")


def test_off_the_texts_are_todays(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_PROMPT_CLEAN", raising=False)
    assert B.system_text() == B.SYSTEM and B.no_resume_note() == B.NO_RESUME_NOTE
    m = B.ConvoMemory(turns=4, idle_s=999, msg_chars=300)
    m.add(ASK, STORY, reading=True, opening=B._opening(STORY))
    assert "[read aloud: %d characters; she stopped here:]" % len(STORY) in m.messages()[1]["content"]


def test_on_what_she_makes_up_is_hers_to_say_every_time_and_only_an_existing_text_is_fetched(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PROMPT_CLEAN", "1")
    monkeypatch.setenv(own_tools.WEB_READ_SHOW_ENV, "1")
    t = B.system_text()
    assert ("When he asks you to tell, make up or explain something (a story, a poem, an answer), say it aloud yourself "
            "in your own words, however long it is and however often he asks, the same thing again included: it needs no "
            "page and no tool.") in t
    assert "When he asks you to read an existing text aloud (scripture, a book, an article), fetch it and show it" in t
    assert "never for a story or an answer of your own" in own_tools.WEB_READ_SHOW_DESC


def test_on_her_own_long_answer_is_said_not_read_in_her_history_and_the_note_says_tell_it_again(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PROMPT_CLEAN", "1")
    m = B.ConvoMemory(turns=4, idle_s=999, msg_chars=300)
    m.add(ASK, STORY, reading=True, opening=B._opening(STORY))
    m.add(ASK, STORY, reading=True, opening=B._opening(STORY))
    msgs = m.messages()
    assert all("[said aloud: %d characters; it ends here:]" % len(STORY) in x["content"] for x in msgs[1::2])
    assert not any("read aloud" in x["content"] for x in msgs)
    note = B.no_resume_note()
    assert "read or told something long aloud" in note and "If they ask for a story or an answer again, tell it again" in note
    assert "never simply refuse." in note
    m2 = B.ConvoMemory(turns=4, idle_s=999, msg_chars=300)
    m2.add(ASK, STORY, reading=True, stopped=True, opening=B._opening(STORY))
    assert "the User stopped her here" in m2.messages()[1]["content"]
