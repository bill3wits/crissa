"""b31 12-27 (CRISSA_CUT_TOOL_CALL_NOT_RUN, CRISSA_BRAIN_FINISH_LOG; S100 part B): A CUT OR UNPARSEABLE TOOL CALL IS NEVER RUN.

His live legal-demo try 12-27 10:35: the brain's 42-value fill_template call came back cut short. The kit parsed it as {}, ran the tool
with nothing ('read_document needs a file path.'), and sent the broken string back as the call's arguments, so the brain server refused the
next request with a 400 ('Assistant tool call function.arguments must be valid JSON.') and she said 'I couldn't finish that.'
Now: the tool is not run, the brain gets one plain fact line as the result, the history carries a well-formed call, a row logs the facts,
and every brain answer logs its finish reason. The good paths are byte-equal. Fake tools, no network, no port."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
os.environ.setdefault("CRISSA_HOME", tempfile.mkdtemp(prefix="crissa-ear-tests-"))
os.environ.setdefault("RAIL_STT_TURN_JSONL", "0")
os.environ["HOUSE_VOICE_CACHE_URL"] = ""
os.environ["HOUSE_HEAR_HEALTH_URL"] = ""

from crissa_bridge import display_call as DC  # noqa: E402
from crissa_bridge import local_docs, template_fill  # noqa: E402

CUT = '{"template_path": "Projects/Lantern Wharf/template_issue_list.xlsx", "output_name": "x", "values": {"clause_1": "Lease s. 2, the term is thirty-s'


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for k in (DC.CUT_ENV, DC.FINISH_LOG_ENV):
        monkeypatch.delenv(k, raising=False)
    rows = []
    monkeypatch.setitem(DC._JWLOG, "fn", rows.append)
    monkeypatch.setenv(local_docs.SWITCH_ENV, "1")
    monkeypatch.setenv(template_fill.SWITCH_ENV, "1")
    local_docs.note_asker("bau", True)
    template_fill.note_asker("bau", True)
    yield rows


def calls_of(name, args, cid="call_1"):
    c = DC.Calls()
    c.fold([{"index": 0, "id": cid, "function": {"name": name, "arguments": args}}])
    return c


def boom(*a, **k):
    raise AssertionError("the tool was run")


def test_a_cut_call_is_not_run_and_the_brain_gets_one_fact(monkeypatch, fresh):
    monkeypatch.setattr(template_fill, "run", boom)
    monkeypatch.setattr(local_docs, "run", boom)
    ran = DC.run(calls_of("fill_template", CUT), "http://127.0.0.1:1")
    assert len(ran) == 1 and ran[0].get("cut_call") is True
    r = ran[0]["result"]
    assert "fill_template" in r and str(len(CUT)) in r and "not run" in r and "nothing was changed" in r
    assert "read_document" not in r and "needs a file path" not in r                   # the old answer named the wrong tool
    for w in ("should", "must", "try again", "call it again", "use "):                 # a fact, never the answer
        assert w not in r.lower(), w
    assert fresh and fresh[0]["event"] == "tool_call_cut" and fresh[0]["args_chars"] == len(CUT) and fresh[0]["name"] == "fill_template"


def test_the_history_carries_a_well_formed_call_so_the_server_never_refuses_it(monkeypatch):
    monkeypatch.setattr(template_fill, "run", boom)
    ran = DC.run(calls_of("fill_template", CUT), "http://127.0.0.1:1")
    msgs = DC.follow_up([{"role": "user", "content": "fill it"}], "", ran)
    asst = msgs[1]
    assert asst["role"] == "assistant" and asst["tool_calls"][0]["function"]["name"] == "fill_template"
    json.loads(asst["tool_calls"][0]["function"]["arguments"])                          # valid JSON: no 400 on the next ask
    assert msgs[2]["role"] == "tool" and msgs[2]["tool_call_id"] == "call_1" and "not run" in msgs[2]["content"]
    for m in msgs:
        for tc in m.get("tool_calls") or []:
            json.loads(tc["function"]["arguments"])


def test_the_finish_reason_is_in_the_line_when_it_is_known(monkeypatch):
    monkeypatch.setattr(template_fill, "run", boom)
    c = calls_of("fill_template", CUT)
    c.finish_reason = "length"
    r = DC.run(c, "http://127.0.0.1:1")[0]["result"]
    assert 'finish reason "length"' in r


def test_a_cut_call_among_good_ones_leaves_the_good_ones_alone(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(local_docs, "run", lambda name, args, **k: (seen.append((name, args)), "read ok")[1])
    c = DC.Calls()
    c.fold([{"index": 0, "id": "a", "function": {"name": "read_document", "arguments": '{"path": "x.docx"}'}},
            {"index": 1, "id": "b", "function": {"name": "fill_template", "arguments": CUT}}])
    monkeypatch.setattr(template_fill, "run", boom)
    ran = DC.run(c, "http://127.0.0.1:1")
    assert [r["id"] for r in ran] == ["a", "b"]
    assert seen == [("read_document", {"path": "x.docx"})] and ran[0]["result"] == "read ok" and ran[1].get("cut_call")


def test_the_switch_at_0_is_the_old_road(monkeypatch):
    monkeypatch.setenv(DC.CUT_ENV, "0")
    got = []
    monkeypatch.setattr(template_fill, "run", lambda name, args, **k: (got.append(args), "old result")[1])
    ran = DC.run(calls_of("fill_template", CUT), "http://127.0.0.1:1")
    assert got == [{}] and ran[0]["result"] == "old result" and ran[0]["args"] == CUT and not ran[0].get("cut_call")


def test_good_calls_are_byte_equal_on_and_off(monkeypatch):
    monkeypatch.setattr(local_docs, "run", lambda name, args, **k: "R:" + json.dumps(args, sort_keys=True))
    outs = {}
    for v in ("1", "0"):
        monkeypatch.setenv(DC.CUT_ENV, v)
        for name, args in (("read_document", '{"path": "a.docx", "part": 2}'), ("read_document", ""), ("read_document", "{}"),
                           ("list_documents", '{"query": "checklist"}')):
            ran = DC.run(calls_of(name, args), "http://127.0.0.1:1")
            outs.setdefault((name, args), []).append((ran, DC.follow_up([{"role": "user", "content": "x"}], "", ran)))
    for k, (a, b) in outs.items():
        assert a == b, k


def test_every_brain_answer_logs_its_finish_reason(monkeypatch, fresh):
    from crissa_bridge import ear_bridge as B

    def fake(url, payload, **kw):
        kw["meta"]["finish_reason"] = "length"
        kw["calls"].fold([{"index": 0, "id": "z", "function": {"name": "fill_template", "arguments": CUT}}])
        return "words"
    monkeypatch.setattr(B, "_stream_chat_text_dumped", fake)
    meta, calls = {}, DC.Calls()
    assert B._stream_chat_text("http://127.0.0.1:1/v1", {"max_tokens": 4096, "chat_template_kwargs": {"enable_thinking": True}},
                               meta=meta, calls=calls) == "words"
    row = [r for r in fresh if r.get("event") == "brain_answer"][0]
    assert row["finish"] == "length" and row["max_tokens"] == 4096 and row["chars"] == 5 and row["thinking"] is True
    assert row["tools"] == [{"name": "fill_template", "args_chars": len(CUT)}]
    assert calls.finish_reason == "length"                                             # the cut-call line reads it from here


def test_an_answer_that_raises_is_logged_and_raised_as_before(monkeypatch, fresh):
    from crissa_bridge import ear_bridge as B

    def fake(url, payload, **kw):
        raise RuntimeError("HTTP 400 must be valid JSON")
    monkeypatch.setattr(B, "_stream_chat_text_dumped", fake)
    with pytest.raises(RuntimeError):
        B._stream_chat_text("http://127.0.0.1:1/v1", {"max_tokens": 10}, meta={})
    row = [r for r in fresh if r.get("event") == "brain_answer"][0]
    assert "RuntimeError" in row["error"]


def test_the_finish_row_off_switch(monkeypatch, fresh):
    from crissa_bridge import ear_bridge as B
    monkeypatch.setenv(DC.FINISH_LOG_ENV, "0")
    monkeypatch.setattr(B, "_stream_chat_text_dumped", lambda url, payload, **kw: "x")
    assert B._stream_chat_text("http://127.0.0.1:1/v1", {}, meta={}) == "x"
    assert not [r for r in fresh if r.get("event") == "brain_answer"]


def test_shipped_values():
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"]["CRISSA_CUT_TOOL_CALL_NOT_RUN"] == "1" and cfg["env"]["CRISSA_BRAIN_FINISH_LOG"] == "1"
    assert "CRISSA_CUT_TOOL_CALL_NOT_RUN" in cfg["why"] and "CRISSA_BRAIN_FINISH_LOG" in cfg["why"]
