"""12-18 demo rehearsal, cause A: a tool call the brain writes as text is lost (turn 2 of the film: job_status, then
`<tool_call><function=list_documents>` as text, turn ends without a read).

CAUSE (read from the raw request of a bad run, accept-d0-10 + tc-base-0): the round after job_status was asked with
tool_choice "none" (the queue's own tools were not in the list of tools whose round is followed by another round that keeps the
tools), while the request still listed the tools; a model told 'no tool' that wants one writes it as markup. Then only the
display-call round folded markup into a call; the first ask and the final-answer round re-asked and lost it."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import display_call, job_hold, tool_markup  # noqa: E402
from crissa_bridge import ear_bridge as eb  # noqa: E402

LIST_DOCS = "<tool_call>\n<function=list_documents>\n</function>\n</tool_call>"
GW = {"url": "http://127.0.0.1:1/v1", "key": "", "profile": "crissa"}


def _calls(name, args="{}"):
    c = display_call.Calls()
    c.fold([{"index": 0, "id": "c0", "function": {"name": name, "arguments": args}}])
    return c


@pytest.fixture()
def rig(monkeypatch):
    for k in ("EAR_BRIDGE_TOOL_MARKUP", "EAR_BRIDGE_TOOL_MARKUP_RUN", "EAR_BRIDGE_QUEUE_TOOL_ROUNDS", "EAR_BRIDGE_JOB_HOLD"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "1")
    job_hold.reset()
    log, asked, ran_names = [], [], []
    script = []                                             # what each model ask returns: (text, markup_text or None, call or None)

    def fake_run(calls, url, **kw):
        ran = []
        for c in calls.calls.values():
            ran_names.append(c["name"])
            ran.append({"id": c["id"], "name": c["name"], "args": c["args"],
                        "result": "No background jobs." if c["name"] == "job_status" else "(5 file(s)) a.pdf"})
        return ran

    def fake_stream(url, payload, key="", timeout=0, session_id=None, on_delta=None, meta=None, stop=None, calls=None):
        asked.append({"tool_choice": payload.get("tool_choice"), "tools": bool(payload.get("tools")), "n": len(payload["messages"])})
        text, markup, call = script.pop(0)
        if markup and meta is not None:
            meta["tool_markup"], meta["tool_markup_raw"] = True, markup
        if call and calls is not None:
            calls.fold([{"index": 0, "id": "n1", "function": {"name": call, "arguments": "{}"}}])
        return text

    monkeypatch.setattr(display_call, "run", fake_run)
    monkeypatch.setattr(eb, "_stream_chat_text", fake_stream)
    monkeypatch.setattr(eb, "_log", lambda ev: log.append(ev))
    monkeypatch.setattr(eb, "OWN_TOOL_GUARD", False)
    return {"log": log, "asked": asked, "ran": ran_names, "script": script}


def _payload():
    return {"model": "ops", "tools": [{"type": "function", "function": {"name": "list_documents"}}],
            "tool_choice": "auto", "messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "Read the deal."}]}


def test_the_round_after_a_queue_tool_keeps_the_tools(rig):
    """job_status ran: the next ask may call a tool (no tool_choice none), as after every other own tool."""
    rig["script"].append(("The queue is empty.", None, None))
    eb._display_round(_payload(), "", _calls("job_status"), GW, "s", {}, None, lambda t: None)
    assert rig["asked"][0]["tool_choice"] != "none" and rig["asked"][0]["tools"]


def test_the_queue_tool_round_switch_zero_is_as_before(rig, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_QUEUE_TOOL_ROUNDS", "0")
    rig["script"].append(("The queue is empty.", None, None))
    eb._display_round(_payload(), "", _calls("job_status"), GW, "s", {}, None, lambda t: None)
    assert rig["asked"][0]["tool_choice"] == "none"


def test_a_call_written_as_text_in_a_final_answer_round_is_run(rig):
    """whatever the model does: a well-formed read-only call written as markup in a round with NO calls is run (one parser)."""
    monkeypatch_text = [("", LIST_DOCS, None), ("The folder holds five files.", None, None)]
    rig["script"].extend(monkeypatch_text)
    meta = {}
    out = eb._display_round(_payload(), "", _calls("job_status"), GW, "s", meta, None, lambda t: None)
    assert "list_documents" in rig["ran"], rig["log"]
    assert "five files" in out
    assert any(r.get("event") == "markup_call_run" for r in rig["log"])
    assert not any(r.get("event") == "tool_markup_reask" for r in rig["log"])


def test_a_malformed_call_written_as_text_still_gets_the_reask(rig):
    bad = "<tool_call>\n<function=list_documents>\n<parameter=folder>"
    rig["script"].extend([("", bad, None), ("Plain words.", None, None)])
    out = eb._display_round(_payload(), "", _calls("job_status"), GW, "s", {}, None, lambda t: None)
    assert "list_documents" not in rig["ran"]
    assert any(r.get("event") == "tool_markup_reask" for r in rig["log"]) and "Plain" in out


def test_a_call_in_the_first_ask_written_as_text_is_run_not_reasked(rig):
    rig["script"].extend([("The folder holds five files.", None, None)])
    meta = {"tool_markup": True, "tool_markup_raw": LIST_DOCS}
    ok, out = eb._markup_first_round(_payload(), "", GW, "s", meta, None, lambda t: None)
    assert ok and "list_documents" in rig["ran"] and "five files" in out
    assert any(r.get("event") == "markup_call_run" and r.get("where") == "first_ask" for r in rig["log"])


def test_first_ask_with_nothing_runnable_is_left_to_the_reask(rig):
    meta = {"tool_markup": True, "tool_markup_raw": "<tool_call><function=write_file></function></tool_call>"}
    ok, out = eb._markup_first_round(_payload(), "", GW, "s", meta, None, lambda t: None)
    assert not ok and out == "" and meta.get("tool_markup")
