"""Conversation mechanics step 2, barge rights (the User 2026-11-12): her name with a stray sound, his words over her line
reach her model for his whole held conversation, a pause in other words stands, a listener's word never stops her, and
words over her last words open his next turn."""
from __future__ import annotations

import importlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "lib"))

NAMES = ("crissa", "chrissa", "chrisa", "krisa", "chris", "krista")


def _barge():
    return importlib.import_module("crissa_ear.barge")


def _ol():
    return importlib.import_module("crissa_bridge.over_line")


def _eb():
    return importlib.import_module("crissa_bridge.ear_bridge")


# ---- her name with a stray sound (11-12 04:57:43 "Ecrissa.") -----------------------------------------------------------
def test_ecrissa_is_her_name():
    b = _barge()
    assert b.near_name(["ecrissa"], NAMES) == "ecrissa"
    assert b.near_name(["i", "said", "ecrissa"], NAMES) == "ecrissa"
    assert b.near_name(["hey", "crissah", "look"], NAMES) == "crissah"


def test_near_name_is_narrow():
    b = _barge()
    assert b.near_name(["christ", "thats", "a", "crisis"], NAMES) is None      # "chris" never grows
    assert b.near_name(["merry", "christmas"], NAMES) is None
    assert b.near_name(["the", "ecrissa", "thing", "here"], NAMES) is None     # not a vocative place
    assert b.near_name(["ecrissa"], NAMES, hset={"ecrissa"}) is None          # she is saying it


def test_near_name_kill(monkeypatch):
    monkeypatch.setenv("CRISSA_BARGE_NEAR_NAME", "0")
    assert _barge().near_name(["ecrissa"], NAMES) is None


def test_judge_cuts_on_ecrissa(monkeypatch):
    b = _barge()
    monkeypatch.setattr(b, "her_names", lambda cfg=None: NAMES)
    monkeypatch.setattr(b, "barge_settings", lambda: {"name": True, "words": ["stop", "wait"]})
    v = b.judge_interrupt(["ecrissa"], "Ecrissa.", [], [False], {"words": ["ecrissa"]})
    assert v["strength"] == 2 and v["why"] == "named_near"


def test_round18_set_has_no_new_cut(monkeypatch):
    """Every look of round 18's bench (side talk, typing, her echo, interrupts: 2,113) judged with and without the rule:
    identical verdicts, none named_near."""
    b = _barge()
    monkeypatch.setattr(b, "words_only_on", lambda: True)
    res = ROOT / "docs/checkpoints/round18-barge-words-20261013/results"
    n = 0
    for f in sorted(res.glob("*.json")):
        if f.name == "summary.json":
            continue
        for row in json.loads(f.read_text()):
            for lk in row.get("looks") or []:
                t = lk.get("text") or ""
                monkeypatch.setenv("CRISSA_BARGE_NEAR_NAME", "1")
                on = b.judge_words(t, "")
                monkeypatch.setenv("CRISSA_BARGE_NEAR_NAME", "0")
                off = b.judge_words(t, "")
                assert on["strength"] == off["strength"] and on.get("why") != "named_near", t
                n += 1
    assert n == 2113


# ---- over her line: a pause in other words, a listener's word, a request -----------------------------------------------
def _decide(user, reply, monkeypatch=None):
    o = _ol()
    asked = []

    def ask(msgs):
        asked.append(msgs)
        return reply
    got = o.decide(user, {"said": "x"}, ask, request="r", stop_only=lambda t: False)
    return got, asked


def test_pause_in_other_words_stands():
    got, _ = _decide("That's not what I asked.", "PAUSE")
    assert got["action"] == "PAUSE" and "other words" in got["by"]


def test_a_request_still_takes_round_28():
    got, _ = _decide("Could you display on the screen?", "PAUSE")
    assert got["action"] == "STOP"
    got, _ = _decide("Print it up.", "PAUSE")
    assert got["action"] == "STOP"


def test_pause_meaning_kill_is_round_28(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_OVER_LINE_PAUSE_MEANING", "0")
    got, _ = _decide("That's not what I asked.", "PAUSE")
    assert got["action"] == "STOP"


def test_a_listeners_word_is_never_asked():
    for u in ("Yes.", "Uh huh.", "Mm-hmm, right.", "Okay.", "Oh."):
        got, asked = _decide(u, "PAUSE")
        assert got["action"] == "IGNORE" and asked == [], u
    got, asked = _decide("Oh wow, look at that.", "IGNORE")
    assert asked                                                      # words of his own: her model decides


def test_listener_kill(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_OVER_LINE_LISTENER", "0")
    monkeypatch.setenv("CRISSA_BACKCHANNEL_QUIET", "0")      # b30 12-17's backchannel rule off: this kill alone
    got, asked = _decide("Yes.", "CONTINUE")
    assert asked and got["action"] == "CONTINUE"


def test_the_ask_names_side_talk_and_corrections():
    sys_msg = _ol().messages("x", {})[0]["content"]
    assert "Side talk is IGNORE" in sys_msg and "that's not what I asked" in sys_msg and "print it up" in sys_msg


# ---- his held conversation: his words over her line reach her model ----------------------------------------------------
def test_held_conversation_owner(monkeypatch):
    eb = _eb()
    monkeypatch.setattr(eb, "user_id_from_mode", lambda: "sam")
    monkeypatch.setattr(eb, "user_voice_prints", lambda uid: 3)
    ev = {"auth": True, "level": "guest", "session_held": True, "auth_reason": "not_user_voice:is_user_block"}
    monkeypatch.setattr(eb, "evaluate_turn", lambda *a, **k: dict(ev))
    assert eb._over_line_owner({}, {}, {}) is True
    monkeypatch.setenv("EAR_BRIDGE_OVER_LINE_HELD", "0")
    assert eb._over_line_owner({}, {}, {}) is False
    monkeypatch.delenv("EAR_BRIDGE_OVER_LINE_HELD")
    ev.update(session_held=False)
    assert eb._over_line_owner({}, {}, {}) is False                   # no held conversation: as before


# ---- the tail: his words over her last words open his next turn --------------------------------------------------------
def test_tail_needs_her_whole_reply_and_little_left(monkeypatch):
    eb = _eb()
    monkeypatch.setattr(eb, "_speaking", True)
    eb._reply_begin()
    assert eb._in_her_tail(spoken_chars=990) is False                 # her reply is still arriving
    eb._reply_done(1000)
    cps = eb.cancels.CHARS_PER_S
    assert eb._in_her_tail(spoken_chars=1000 - int(eb.TAIL_S * cps)) is True
    assert eb._in_her_tail(spoken_chars=1000 - int(eb.TAIL_S * cps) - 30) is False
    monkeypatch.setenv("EAR_BRIDGE_OVER_LINE_TAIL", "0")
    assert eb._in_her_tail(spoken_chars=1000) is False
    eb._reply_begin()


def test_tail_queues_his_next_turn_marked(monkeypatch):
    eb = _eb()
    notes = []
    monkeypatch.setattr(eb.heard_roll, "note", lambda who, text, why, **k: notes.append(why))
    monkeypatch.setattr(eb, "_dispatch_busy", True)
    monkeypatch.setattr(eb, "_pending", None)
    eb._tail_queue("Print it up.", {"person_id": "sam"})
    text, meta = eb._pending
    assert text == "Print it up." and meta["began_over_her_tail"] and meta["over_line_done"]
    assert notes == ["said over her last words: answered next"]
    monkeypatch.setattr(eb, "_pending", None)


def test_tail_wiring_in_source():
    src = (ROOT / "modules/ear/crissa_bridge/ear_bridge.py").read_text(encoding="utf-8")
    i = src.index('and not wake_match(user).get("hit") and _over_line_owner(presence, stamp, meta)):')
    assert "if _in_her_tail():" in src[i:i + 200]
    assert 'if meta.get("began_over_her_tail") and _tail_on():' in src
    assert "_reply_done(len(content" in src
