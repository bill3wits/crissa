"""The 14:07 replay (2026-12-05): "Could you read from Genesis?" on a held session (tools_ok false, so no tools in the
payload). Today READ_RETRY_NOTE ("fetch it with web_read first") goes to a brain with no tools and its recitation from
memory is read. EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS=1: the brain is not asked at all; the NO_GRANT road (dial
EAR_BRIDGE_READ_SOURCE_NO_GRANT, default "see") says the established ID-only line. No model, network service or sound."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(os.environ.get("HOUSE_TEST_BRIDGE_ROOT") or Path(__file__).resolve().parents[1])
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import ear_bridge as eb  # noqa: E402

ASK = "Could you read from Genesis?"
SHORT = ("Here is the opening of Genesis, the first book of the Bible. It tells of creation over six days and the rest on "
         "the seventh. " * 4)[:491]
RECITAL = ("In the beginning, God created the heavens and the earth. The earth was formless and empty. Darkness was on the "
           "surface of the deep and God's Spirit was hovering over the surface of the waters. ") * 16
TOOLS = [{"type": "function", "function": {"name": n, "description": "Does %s." % n}} for n in ("display", "web_read")]


def _rig(monkeypatch):
    asks: list[dict] = []
    logs: list[dict] = []

    def brain(url, payload, **kw):
        asks.append(payload)
        out = SHORT if len(asks) == 1 else RECITAL
        if kw.get("on_delta"):
            kw["on_delta"](out)
        return out
    monkeypatch.setattr(eb, "_stream_chat_text_raw", brain)
    monkeypatch.setattr(eb, "_log", logs.append)
    monkeypatch.setattr(eb.display_call, "tools", lambda url: TOOLS)
    monkeypatch.setattr(eb, "_gateway", lambda p: {"profile": "crissa", "url": "http://127.0.0.1:9/v1", "key": "",
                                                   "model": "m", "voice": "crissa", "session_header": ""})
    monkeypatch.delenv("EAR_BRIDGE_DEBUG_DUMP", raising=False)
    return asks, logs


def _turn(user_voice: bool) -> tuple[str, dict]:
    rm: dict = {}
    out = eb.crissa_reply(ASK, person_id="u", presence={"headcount": 1, "people": []}, level="bau",
                        user_voice=user_voice, system_note=eb.READ_ASK_NOTE + eb.READ_SCRIPTURE_NOTE, reply_meta=rm)
    return out, rm


def _retry_sent_without_tools(asks):
    return [a for a in asks if (a.get("messages") or [{}])[-1].get("content") == eb.READ_RETRY_NOTE and not a.get("tools")]


def test_1407_off_is_today(monkeypatch):
    """Pinned: with the switch off the toolless brain gets the retry note and its recital is the reading."""
    monkeypatch.delenv("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", raising=False)
    asks, _ = _rig(monkeypatch)
    out, _ = _turn(user_voice=False)
    assert len(asks) == 2 and _retry_sent_without_tools(asks)
    assert "In the beginning" in out


@pytest.mark.parametrize("dial", ["", "see", "fetch", "nonsense"])
def test_1407_on_no_tools_never_asks_the_brain(monkeypatch, dial):
    monkeypatch.setenv("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", "1")
    monkeypatch.delenv("EAR_BRIDGE_READ_SOURCE", raising=False)          # "fetch" needs the bridge's own fetch (part 2)
    if dial:
        monkeypatch.setenv("EAR_BRIDGE_READ_SOURCE_NO_GRANT", dial)
    else:
        monkeypatch.delenv("EAR_BRIDGE_READ_SOURCE_NO_GRANT", raising=False)
    asks, logs = _rig(monkeypatch)
    out, rm = _turn(user_voice=False)
    assert asks == []                                                     # no fetch note, no recital
    assert out == "I need to see your face at the camera before I do that."
    assert "beginning" not in out.lower()
    assert rm.get("read_no_grant") == "see"
    assert any(e.get("event") == "read_no_grant" for e in logs)


def test_on_with_tools_keeps_todays_road(monkeypatch):
    """A granted turn: the brain is asked with tools, and the retry (with its tools) still runs."""
    monkeypatch.setenv("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", "1")
    asks, logs = _rig(monkeypatch)
    out, _ = _turn(user_voice=True)
    assert asks and all(a.get("tools") for a in asks)
    assert not _retry_sent_without_tools(asks)
    assert any(e.get("event") == "read_short_retry" for e in logs)
    assert not any(e.get("event") == "read_no_grant" for e in logs)


def test_not_a_read_ask_is_untouched(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", "1")
    asks, logs = _rig(monkeypatch)
    eb.crissa_reply("How are you today?", person_id="u", presence={"headcount": 1, "people": []}, level="bau",
                  user_voice=False, system_note="")
    assert len(asks) == 1
    assert not any(e.get("event") == "read_no_grant" for e in logs)


# HIS RULING 14:40 (public for a non-User): EAR_BRIDGE_PUBLIC_FOR_NON_USER=1 with the dial at its default "fetch"
TOOLS_ALL = [{"type": "function", "function": {"name": n, "description": "Does %s." % n}}
             for n in ("display", "web_read", "web_search", "recall", "read_source", "remember", "add_document")]


def test_no_grant_public_gets_only_the_public_tools(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", "1")
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")
    monkeypatch.delenv("EAR_BRIDGE_READ_SOURCE_NO_GRANT", raising=False)          # default: fetch
    asks, logs = _rig(monkeypatch)
    monkeypatch.setattr(eb.display_call, "tools", lambda url: TOOLS_ALL)
    _turn(user_voice=False)
    assert asks, "the brain is asked"
    for a in asks:
        assert sorted(t["function"]["name"] for t in a.get("tools") or []) == ["web_read", "web_search"]
        assert a.get("tool_choice") != "none"
    assert not _retry_sent_without_tools(asks)
    assert any(e.get("event") == "public_only_tools" for e in logs)


def test_no_grant_public_dial_see_says_the_line(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_READ_RETRY_NEEDS_TOOLS", "1")
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")
    monkeypatch.setenv("EAR_BRIDGE_READ_SOURCE_NO_GRANT", "see")
    asks, _ = _rig(monkeypatch)
    out, _ = _turn(user_voice=False)
    assert asks == [] and out == "I need to see your face at the camera before I do that."


def test_the_user_keeps_every_tool(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PUBLIC_FOR_NON_USER", "1")
    asks, _ = _rig(monkeypatch)
    monkeypatch.setattr(eb.display_call, "tools", lambda url: TOOLS_ALL)
    _turn(user_voice=True)
    assert sorted(t["function"]["name"] for t in asks[0]["tools"]) == sorted(t["function"]["name"] for t in TOOLS_ALL)
