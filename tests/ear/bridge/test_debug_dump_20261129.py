"""A dump of what her brain is sent (EAR_BRIDGE_DEBUG_DUMP_DIR, builder B2 for foreman ff, 2026-11-29): a debug seam for a
gate run, off by default and never in the shipped defaults. One json file per ask: the body as sent, the raw reply, the
tool calls, the meta, an error if any. The key is never written."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from crissa_bridge import display_call
from crissa_bridge import ear_bridge as B

ROOT = Path(__file__).resolve().parents[3]


def _fake_raw(reply="Once upon a time.", boom=None):
    def raw(url, payload, **kw):
        if kw.get("calls") is not None:
            kw["calls"].fold([{"index": 0, "id": "c1", "function": {"name": "web_read", "arguments": '{"url": "x"}'}}])
        if kw.get("meta") is not None:
            kw["meta"]["finish_reason"] = "stop"
        if boom:
            raise boom
        return reply
    return raw


def test_off_nothing_is_written_and_the_ask_is_todays(tmp_path, monkeypatch):
    monkeypatch.delenv("EAR_BRIDGE_DEBUG_DUMP_DIR", raising=False)
    monkeypatch.setattr(B, "_stream_chat_text_raw", _fake_raw())
    assert B._stream_chat_text("http://x/v1", {"messages": []}, key="SECRET") == "Once upon a time."
    assert not list(tmp_path.iterdir())


def test_on_one_file_per_ask_with_the_request_the_reply_the_calls_and_never_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_DEBUG_DUMP_DIR", str(tmp_path / "dump"))
    monkeypatch.setattr(B, "_stream_chat_text_raw", _fake_raw())
    calls, meta = display_call.Calls(), {}
    body = {"model": "ops", "temperature": 0.35, "messages": [{"role": "system", "content": "S"},
                                                             {"role": "user", "content": "Tell me a story"}]}
    assert B._stream_chat_text("http://x/v1", body, key="SECRET-KEY", calls=calls, meta=meta, session_id="s1") == \
        "Once upon a time."
    files = sorted((tmp_path / "dump").iterdir())
    assert len(files) == 1
    rec = json.loads(files[0].read_text())
    assert rec["request"] == body and rec["reply"] == "Once upon a time." and rec["meta"] == {"finish_reason": "stop"}
    assert rec["tool_calls"][0]["name"] == "web_read" and rec["session_id"] == "s1"
    assert "SECRET-KEY" not in files[0].read_text()


def test_on_an_error_is_written_and_still_raised(tmp_path, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_DEBUG_DUMP_DIR", str(tmp_path))
    monkeypatch.setattr(B, "_stream_chat_text_raw", _fake_raw(boom=OSError("refused")))
    with pytest.raises(OSError):
        B._stream_chat_text("http://x/v1", {"messages": []})
    rec = json.loads(next(tmp_path.iterdir()).read_text())
    assert rec["error"].startswith("OSError: refused") and "reply" not in rec


def test_never_in_the_shipped_defaults():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert "EAR_BRIDGE_DEBUG_DUMP_DIR" not in d.get("env", {})
