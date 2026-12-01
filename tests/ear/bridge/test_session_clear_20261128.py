"""11-28 (the User: "the displayed doc shou dbe cleared when the conversation ends. If I request it stays up the it can be
kept there but Crissa should keep the desktop cleared. It is her display"). With EAR_BRIDGE_SESSION_CLEAR=1 the pause's
clear uses the display tool's own clear (no title-only card left: 11-28 01:36 "Genesis 3" stayed up for hours), a keep
lasts one more conversation, a keep asked with a page survives that page, and "don't take it down" is a keep. Off = the
10-30 rule as before."""
from __future__ import annotations

import threading

from crissa_bridge import display_call
from crissa_bridge import ear_bridge as B


def _fake(monkeypatch, on: bool, after=0.05):
    cleared = []
    if on:
        monkeypatch.setenv("EAR_BRIDGE_SESSION_CLEAR", "1")
    else:
        monkeypatch.delenv("EAR_BRIDGE_SESSION_CLEAR", raising=False)
    monkeypatch.setattr(B, "SESSION_CLEAR", False)
    monkeypatch.setattr(B, "BOARD_CLEAR_AFTER_S", after)
    monkeypatch.setattr(B, "clear_session_board", lambda: cleared.append(1))
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    B.board_pin(False)
    return cleared


def _settle():
    for t in threading.enumerate():
        if t.name == "board-clear-later":
            t.join(2)


def _end(cleared):
    B.clear_session_board_later()
    _settle()
    return len(cleared)


def test_off_a_keep_holds_every_conversation_as_before(monkeypatch):
    cleared = _fake(monkeypatch, on=False)
    B.board_pin(True)
    assert _end(cleared) == 0
    assert _end(cleared) == 0, "today: kept until something new is shown"
    assert "title" not in B.session_board_fields()


def test_on_a_keep_lasts_one_more_conversation(monkeypatch):
    cleared = _fake(monkeypatch, on=True)
    assert _end(cleared) == 1, "no keep: cleared at the end"
    B.board_pin(True)                       # "leave it up" in this conversation
    assert _end(cleared) == 1, "this conversation's end keeps it"
    assert _end(cleared) == 2, "the next conversation's end clears it (he did not ask again)"
    B.board_pin(True)
    assert _end(cleared) == 2
    B.board_pin(True)                       # asked again in the next conversation
    assert _end(cleared) == 2
    assert _end(cleared) == 3


def test_on_a_keep_heard_during_the_wait_still_keeps(monkeypatch):
    cleared = _fake(monkeypatch, on=True)
    B.board_pin(True)
    assert _end(cleared) == 0
    monkeypatch.setattr(B.time, "sleep", lambda s: B.board_pin(True))   # he says "keep it there" inside the 30 s
    assert _end(cleared) == 0


def test_a_keep_asked_with_the_page_survives_it_and_a_clear_drops_it(monkeypatch):
    _fake(monkeypatch, on=True)
    B.board_pin(True)                                    # "show Genesis 3 and leave it up"
    B.board_pin_new_page('{"what": "document", "text": "x"}')
    assert B._board_pin["on"] is True
    B.board_pin_new_page('{"what": "clear"}')
    assert B._board_pin["on"] is False
    B.board_pin(True)
    B._board_pin["at"] -= B.KEEP_CARRY_S + 1             # asked long before: the keep was for the page up then
    B.board_pin_new_page('{"what": "document"}')
    assert B._board_pin["on"] is False


def test_off_a_new_page_drops_the_keep_as_before(monkeypatch):
    _fake(monkeypatch, on=False)
    B.board_pin(True)
    B.board_pin_new_page('{"what": "document"}')
    assert B._board_pin["on"] is False


def test_on_the_end_clears_with_the_display_tools_own_clear(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SESSION_CLEAR", "1")
    calls, posts = [], []
    monkeypatch.setattr(display_call, "take_down", lambda url, **k: (calls.append(url), (True, "cleared: the sheet is down"))[1])
    monkeypatch.setattr(B, "_post_json", lambda url, body, timeout=0: (posts.append((url, body)), {"ok": True})[1])
    monkeypatch.setattr(B, "WALL_HOME", False)
    monkeypatch.setattr(B, "DOC_WINDOW", B.Path("/nonexistent/doc-window.sh"))
    B.clear_session_board()
    assert calls == [B.DISPLAY_TOOL_URL]
    screen = [b for u, b in posts if u == B.SCREEN_URL][0]
    assert "title" in screen["clear"] and "doc" in screen["clear"], "no title-only card left behind"
    assert [u for u, _ in posts][1:] == [B.CONDUCTOR_HOME, B.CONDUCTOR_COMMS], "her render home, comms off, as before"


def test_off_the_end_is_todays_posts(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_SESSION_CLEAR", raising=False)
    monkeypatch.setattr(B, "SESSION_CLEAR", False)
    calls, posts = [], []
    monkeypatch.setattr(display_call, "take_down", lambda url, **k: (calls.append(url), (True, ""))[1])
    monkeypatch.setattr(B, "_post_json", lambda url, body, timeout=0: (posts.append((url, body)), {"ok": True})[1])
    monkeypatch.setattr(B, "WALL_HOME", False)
    monkeypatch.setattr(B, "DOC_WINDOW", B.Path("/nonexistent/doc-window.sh"))
    B.clear_session_board()
    assert calls == []
    assert posts[0] == (B.SCREEN_URL, {"clear": ["notes", "notes_title", "doc", "doc_title", "art"],
                                       "mood": "resting", "focus": "none"})


def test_a_page_left_up_before_the_start_is_cleared_like_a_pause(monkeypatch):
    cleared = _fake(monkeypatch, on=True)
    up = {"ok": True, "screen": {"title": "Genesis 3", "up": True}}
    assert B.clear_left_board_at_start(get=lambda url, timeout=0: up) is True
    _settle()
    assert cleared == [1]
    assert B.clear_left_board_at_start(get=lambda url, timeout=0: {"screen": {"up": False}}) is False
    assert B.clear_left_board_at_start(get=lambda url, timeout=0: 1 / 0) is False
    monkeypatch.delenv("EAR_BRIDGE_SESSION_CLEAR")
    assert B.clear_left_board_at_start(get=lambda url, timeout=0: up) is False


KEEPS = ["leave it up", "keep it there", "Keep it there please.", "leave that for me", "keep the document around",
         "leave it on display", "don't take it down", "do not clear the screen", "Leave it.", "keep it", "okay, keep that",
         "keep it up for now", "please don't close it", "no need to take that down"]
NOT_KEEPS = ["take it down", "keep it short", "keep going", "leave me alone", "keep reading", "can you keep it brief",
             "what does it say", "clear the screen"]


def test_his_words_for_a_keep(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SESSION_CLEAR", "1")
    for t in KEEPS:
        assert display_call.keep_heard(t), t
    for t in NOT_KEEPS:
        assert not display_call.keep_heard(t), t


def test_dont_take_it_down_is_never_a_take_down(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_SESSION_CLEAR", raising=False)
    assert display_call.take_down_heard("don't take it down"), "today's fault: the words inside it are heard"
    monkeypatch.setenv("EAR_BRIDGE_SESSION_CLEAR", "1")
    assert not display_call.take_down_heard("don't take it down")
    assert not display_call.take_down_heard("please do not clear the screen")
    assert display_call.take_down_heard("take it down")
    assert display_call.take_down_heard("clear the screen")


def test_off_only_todays_keep_words(monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_SESSION_CLEAR", raising=False)
    assert display_call.keep_heard("leave it up")
    assert not display_call.keep_heard("keep it")
    assert not display_call.keep_heard("leave that for me")
