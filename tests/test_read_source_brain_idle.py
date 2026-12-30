"""EAR_BRIDGE_READ_SOURCE in the bridge (2026-12-05): a found text is shown and read by the read-from-shown road; the
brain is asked EXACTLY ONCE, for a short lead-in, with no tools; nothing found = one line, nothing recited; memory only
on his word; no grant = the 'see you' line unless NO_GRANT=fetch (the web only). The (H1) catch: a long first answer
written with no tool call is never spoken as the reading. Lane, web, screen and brain are stubs."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402
from crissa_bridge import own_tools, todo_carry  # noqa: E402

rs = pytest.importorskip("crissa_bridge.reading_source")

GEN = ("Genesis 1\n\n1 In the beginning, God created the heavens and the earth.\n2 The earth was formless and empty. "
       "Darkness was on the surface of the deep and God’s Spirit was hovering over the surface of the waters.\n"
       + "\n".join("%d And God said, let there be light in the firmament number %d, and it was so." % (i, i)
                   for i in range(3, 20)))
RECITAL = ("In the beginning, God created the heavens and the earth. The earth was formless and empty. Darkness was on the "
           "surface of the deep and God's Spirit was hovering over the surface of the waters. ") * 8
TOOLS = [{"type": "function", "function": {"name": n, "description": "Does %s." % n}} for n in ("display", "web_read")]


def _runs(text: str, n: int = 8) -> set:
    w = re.findall(r"[a-z']+", text.lower())
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


@pytest.fixture
def rig(monkeypatch):
    st = {"asks": [], "logs": [], "shown": [], "web": [], "lane": {}, "reply": "Here is Genesis one, from the web."}

    def brain(url, payload, **kw):
        st["asks"].append(payload)
        out = st["reply"](payload) if callable(st["reply"]) else st["reply"]
        if kw.get("on_delta"):
            kw["on_delta"](out)
        return out
    monkeypatch.setattr(eb, "_stream_chat_text_raw", brain)
    monkeypatch.setattr(eb, "_log", st["logs"].append)
    monkeypatch.setattr(eb.display_call, "tools", lambda url: TOOLS)
    monkeypatch.setattr(eb, "_gateway", lambda p: {"profile": "crissa", "url": "http://127.0.0.1:9/v1", "key": "",
                                                   "model": "m", "voice": "crissa", "session_header": ""})
    monkeypatch.setattr(eb.display_call, "_post_tool",
                        lambda url, body, timeout=0, post=None: (st["shown"].append(body), "shown document")[1])
    monkeypatch.setattr(eb, "board_pin_new_page", lambda *a, **k: None)

    def web_doc(url, find="", title=""):
        st["web"].append(url)
        if "bible-api.com/genesis" in url and st.get("web_ok", True):
            return "", {"title": "Genesis 1", "text": GEN}
        return "NOT DONE: the page answered 404", None
    monkeypatch.setattr(own_tools, "web_read_doc", web_doc)
    monkeypatch.setattr(own_tools, "_fetch", lambda url: (st["web"].append(url), "NOT DONE: the page answered 404")[1])
    monkeypatch.setattr(own_tools, "search_url", lambda env=None: "")
    monkeypatch.setattr(own_tools, "_lane_get", lambda path, timeout=0, opener=None: {"ok": True, "hits": []})
    monkeypatch.setattr(own_tools, "DOCS", Path("/nonexistent-reading-source-docs"))
    monkeypatch.setenv("EAR_BRIDGE_READ_SOURCE", "1")
    monkeypatch.delenv("EAR_BRIDGE_READ_SOURCE_NO_GRANT", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_DEBUG_DUMP", raising=False)
    rs.recital_clear()
    return st


def _turn(ask: str, user_voice: bool = True, note: str | None = None):
    rm: dict = {}
    more: list = []
    out = eb.crissa_reply(ask, person_id="u", presence={"headcount": 1, "people": []}, level="bau",
                        user_voice=user_voice, reply_meta=rm, on_more=lambda b, s: more.append(b),
                        system_note=(eb.READ_ASK_NOTE + eb.READ_SCRIPTURE_NOTE) if note is None else note)
    return out, rm, more


def _events(st, name):
    return [e for e in st["logs"] if e.get("event") == name]


def test_found_one_brain_ask_no_tools_and_the_whole_text_reaches_the_voice(rig, monkeypatch):
    monkeypatch.setenv("CRISSA_SPEAKABLE_TEXT_FIX", "1")          # (rr): "God’s" stays "God's" on this road too
    out, rm, _ = _turn("Could you read from Genesis?")
    assert len(rig["asks"]) == 1
    ask = rig["asks"][0]
    assert not ask.get("tools") and (ask.get("max_tokens") or 0) <= 40
    assert rig["shown"] and rig["shown"][0]["arguments"]["text"] == GEN
    voice, _n = todo_carry.text_for_voice(GEN, "Genesis 1")
    assert " ".join(out.split()) == " ".join(("Here is Genesis one, from the web. " + voice.replace("\u2019", "'")).split())
    assert rm.get("read_from_shown") is True
    # the reading pieces, joined, are the whole stored text
    pieces, pos = [], 0
    while True:
        piece, pos = eb.next_reading_piece(voice, pos, target=eb.READ_CHUNK // 2, chunk=eb.READ_CHUNK, done=True)
        if piece is None:
            break
        pieces.append(piece)
    assert len(pieces) > 1 and " ".join(" ".join(pieces).split()) == " ".join(voice.split())
    ev = _events(rig, "reading_source")
    assert ev and ev[-1]["step"] == "web" and ev[-1]["brain_asks"] == 1


def test_a_lead_in_that_recites_is_replaced(rig):
    rig["reply"] = "In the beginning, God created the heavens and the earth. The earth was formless."
    out, _rm, _ = _turn("Could you read from Genesis?")
    assert out.startswith("Here is Genesis 1, from the web page bible-api.com. In the beginning")


MEMO = "From memory, here it is. " + RECITAL


def test_not_found_a_recital_without_opener_is_dropped(rig):
    rig["web_ok"] = False
    rig["reply"] = RECITAL
    out, rm, more = _turn("Could you read from Genesis?")
    assert "could not find Genesis" in out and "I looked in" in out
    assert not (_runs(out) & _runs(GEN)) and not (_runs(" ".join(more)) & _runs(GEN))
    assert len(rig["asks"]) == 1 and rig["shown"] == []
    assert rs.NOT_FOUND_NOTE.split("%s")[0].strip() in rig["asks"][0]["messages"][0]["content"]
    assert not rig["asks"][0].get("tools")
    assert not _events(rig, "read_from_shown") and not rm.get("read_from_shown")
    assert _events(rig, "reading_source")[-1]["step"] == "none" and _events(rig, "read_memory_caught")


def test_not_found_a_recital_that_opens_from_memory_is_read(rig):
    rig["web_ok"] = False
    rig["reply"] = MEMO
    out, _rm, _ = _turn("Could you read from Genesis?")
    assert out.startswith("From memory") and "In the beginning" in out
    assert rs.pull_taken("no, please pull it") == "Genesis"


def test_his_pull_it_after_a_recital_takes_the_source_road(rig):
    rs.note_recital("Genesis")
    assert rs.pull_taken("no, please pull it up") == "Genesis"
    out, rm, _ = _turn("no, please pull it up", note=eb.READ_ASK_NOTE + eb.READ_OFFER_NOTE % "Genesis")
    assert rig["shown"] and rm.get("read_from_shown") and "In the beginning" in out
    assert rs.pull_taken("no, please pull it") == ""                 # used once


def test_from_memory_in_the_ask_skips_the_lookup(rig):
    rig["reply"] = MEMO
    out, _rm, _ = _turn("read Genesis from memory")
    assert rig["web"] == [] and rig["shown"] == []
    assert out.startswith("From memory")
    assert _events(rig, "reading_source")[-1]["step"] == "memory"
    assert rs.MEMORY_INSTINCT.strip() in rig["asks"][0]["messages"][0]["content"]


def test_no_grant_fetches_the_public_text_only(rig, monkeypatch):
    lane: list = []
    monkeypatch.setattr(own_tools, "_lane_get", lambda path, timeout=0, opener=None: (lane.append(path), None)[1])
    out, rm, _ = _turn("Could you read from Genesis?", user_voice=False)          # NO_GRANT default: fetch
    assert lane == [] and rig["web"] and rm.get("read_from_shown")
    assert len(rig["asks"]) == 1 and not rig["asks"][0].get("tools")


def test_no_grant_see_says_the_line(rig, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_READ_SOURCE_NO_GRANT", "see")
    out, _rm, _ = _turn("Could you read from Genesis?", user_voice=False)
    assert out == "I need to see your face at the camera before I do that."
    assert rig["asks"] == [] and rig["web"] == []


def test_a_guest_reading_is_public_only(rig, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")
    lane: list = []
    monkeypatch.setattr(own_tools, "_lane_get", lambda path, timeout=0, opener=None: (lane.append(path), None)[1])
    out = eb.crissa_reply("Could you read from Genesis?", person_id=None, presence={"headcount": 1, "people": []},
                        level="guest")
    assert lane == [] and rig["shown"] and out.startswith("Here is Genesis 1, from the web page bible-api.com.")
    assert rig["asks"] == []                                          # a guest's lead-in is fixed words


def test_off_is_today(rig, monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_READ_SOURCE", raising=False)
    rig["reply"] = RECITAL
    out, _rm, _ = _turn("Could you read from Genesis?")
    assert rig["web"] == [] and rig["shown"] == [] and "In the beginning" in out
    assert rs.MEMORY_INSTINCT.strip() not in rig["asks"][0]["messages"][0]["content"]


# (H1) A LONG READING WITH NO SOURCE AND NO FROM-MEMORY OPENER ---------------------------------------------------------
@pytest.fixture
def h1(rig, monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_READ_SOURCE", raising=False)
    monkeypatch.setenv("EAR_BRIDGE_READ_MEMORY_CATCH", "1")
    return rig


def test_h1_off_a_long_recital_is_read(rig, monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_READ_SOURCE", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_READ_MEMORY_CATCH", raising=False)
    rig["reply"] = RECITAL
    out, _rm, more = _turn("Could you read from Genesis?")
    assert len(rig["asks"]) == 1 and out.startswith("In the beginning") and more


def test_h1_a_recital_that_opens_from_memory_passes(h1):
    h1["reply"] = MEMO
    out, _rm, more = _turn("Could you read from Genesis?")
    assert len(h1["asks"]) == 1 and out.startswith("From memory") and more
    assert not _events(h1, "read_memory_caught")


def test_h1_no_opener_gets_one_say_or_fetch_retry(h1):
    h1["reply"] = lambda p: MEMO if p["messages"][-1]["content"] == rs.SAY_OR_FETCH else RECITAL
    out, _rm, more = _turn("Could you read from Genesis?")
    assert len(h1["asks"]) == 2 and h1["asks"][1]["messages"][-1]["content"] == rs.SAY_OR_FETCH
    assert h1["asks"][1].get("tools")                                 # it may fetch
    assert out.startswith("From memory")
    assert all(m.startswith("From memory") for m in more)             # the first recital never reached the voice


def test_h1_never_a_silent_recital(h1):
    h1["reply"] = RECITAL
    out, _rm, more = _turn("Could you read from Genesis?")
    assert len(h1["asks"]) == 2
    assert not (_runs(out) & _runs(GEN)) and not (_runs(" ".join(more)) & _runs(GEN))
    assert "read Genesis" in out and "couldn't find that" in out
