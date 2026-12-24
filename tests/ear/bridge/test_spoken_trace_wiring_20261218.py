"""b30 12-18 saycheck: the hook in ear_bridge (the one place a finished reply of a tool-capable turn is handed on)."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

import pytest  # noqa: E402

from crissa_bridge import ear_bridge, local_docs, review_ledger, spoken_trace as st, template_fill  # noqa: E402

MEMO = "Purchase price $9,600,000. Net operating income 552,800. Loan $6,240,000 at 6.25%."


@pytest.fixture()
def job(tmp_path, monkeypatch):
    docs = tmp_path / "documents" / "Projects" / "Deal One"
    docs.mkdir(parents=True)
    (docs / "memo.txt").write_text(MEMO, encoding="utf-8")
    monkeypatch.setattr(local_docs, "HOME", str(tmp_path))
    monkeypatch.setattr(template_fill, "HOME", str(tmp_path), raising=False)
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.delenv("CRISSA_SPOKEN_TRACE", raising=False)
    review_ledger.clear()
    st.clear()
    review_ledger.note_read({"path": str(docs / "memo.txt")}, "text")
    monkeypatch.setattr(local_docs, "_is_user", lambda: True)
    rows = []
    monkeypatch.setattr(ear_bridge, "_log", rows.append)
    yield rows
    review_ledger.clear()
    st.clear()


GW = {"url": "http://127.0.0.1:1", "key": "", "profile": "crissa"}
PAYLOAD = {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "What would change your mind?"}], "tools": []}


def test_report_mode_is_the_shipped_default_and_changes_nothing(job, monkeypatch):
    called = []
    monkeypatch.setattr(ear_bridge, "_stream_chat_text", lambda *a, **k: called.append(1) or "x")
    out = ear_bridge._spoken_trace_reply("Go below $9.4 million.", "q", PAYLOAD, GW, None, {}, None, "bau")
    assert out == "Go below $9.4 million." and not called
    assert job and job[0]["event"] == "spoken_trace" and job[0]["acted"] == "would_repair"


def test_on_asks_the_brain_once_with_its_draft_and_the_note(job, monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    seen = []

    def fake(url, payload, **kw):
        seen.append(payload)
        return "The price is $9,600,000."

    monkeypatch.setattr(ear_bridge, "_stream_chat_text", fake)
    out = ear_bridge._spoken_trace_reply("Go below $9.4 million.", "q", PAYLOAD, GW, None, {}, None, "bau")
    assert out == "The price is $9,600,000." and len(seen) == 1
    msgs = seen[0]["messages"]
    assert msgs[-2] == {"role": "assistant", "content": "Go below $9.4 million."} and "Record check by the bridge" in msgs[-1]["content"]
    assert "tool_choice" not in seen[0]


def test_a_guest_a_done_line_and_a_stopped_turn_are_never_traced(job, monkeypatch):
    monkeypatch.setenv("CRISSA_SPOKEN_TRACE", "on")
    monkeypatch.setattr(ear_bridge, "_stream_chat_text", lambda *a, **k: "never")
    for level, rm, stop in (("guest", {}, None), ("bau", {"job_done": True}, None), ("bau", {}, lambda: True)):
        assert ear_bridge._spoken_trace_reply("Go below $9.4 million.", "q", PAYLOAD, GW, None, rm, stop, level) == "Go below $9.4 million."
    assert not job


def test_the_hooks_are_where_the_brief_says():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    assert src.count("content = _spoken_trace_reply(") == 1
    assert src.count("spoken_trace.note_ran(ran)") == 1
    assert src.count("spoken_trace.hold_first_clause(clause)") == 1
    i = src.index("content = _spoken_trace_reply(")
    assert "_job_hold_reply(content" in src[i - 600:i] and "if not content:" in src[i:i + 300]
