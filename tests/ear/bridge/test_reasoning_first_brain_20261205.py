"""A reasoning-first brain (build 26): the side-ask prefix switch and the main-turn reasoning cap, both DARK.
Nothing here reaches a server: the brain is a stub. See modules/ear/crissa_bridge/reasoning_first.py."""
from __future__ import annotations

import json
import time
import urllib.error
from pathlib import Path

import pytest

from crissa_bridge import consider, display_call
from crissa_bridge import ear_bridge as B
from crissa_bridge import reasoning_first as RF

FIX = json.loads((Path(__file__).parent / "fixtures" / "side_asks_20261205.json").read_text())
LOCAL = "http://127.0.0.1:1/v1/chat/completions"
JSON_LINE = '"done": true, "meant": "read Genesis", "to_me": true, "tone": "calm", "tag": "", "unclear": false}'


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    for k in ("EAR_BRIDGE_SIDE_ASK_PREFIX", "EAR_BRIDGE_THINK_CAP", "EAR_BRIDGE_THINK_CAP_FILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(RF, "_cfg", lambda key: None)
    RF.reset()
    B_LOG.clear()
    monkeypatch.setattr(B, "_log", lambda ev: B_LOG.append(ev))
    monkeypatch.setattr(B, "_gateway", lambda p="crissa": {"url": LOCAL, "key": "", "model": "ops", "profile": p})


B_LOG: list = []


def _http(code):
    return urllib.error.HTTPError(LOCAL, code, "x", {}, None)


def _brain(posted, empty_plain=True, refuse=None, tail=JSON_LINE):
    """A stub brain: empty without the prefix, JSON (after the brace) with it."""
    def fake(url, payload, **kw):
        posted.append(json.loads(json.dumps(payload)))
        if payload.get("continue_final_message"):
            if refuse:
                raise _http(refuse)
            return tail if payload["messages"][-1]["content"] == "{" else "Looking up that page for you."
        return "" if empty_plain else "{" + tail
    return fake


# ---- the turn reading (consider) -------------------------------------------------------------------------------
RECORDED_BODY = {"model": "ops", "messages": consider.messages("keep reading Genesis, please", "Hey."), "max_tokens": 80,
                 "temperature": 0.0, "chat_template_kwargs": {"enable_thinking": False}}


def test_switch_0_the_consider_body_is_today_byte_for_byte(monkeypatch):
    posted = []
    monkeypatch.setattr(B, "_stream_chat_text", _brain(posted))
    B._consider_ask(consider.messages("keep reading Genesis, please", "Hey."))
    assert len(posted) == 1
    assert json.dumps(posted[0], sort_keys=True) == json.dumps(RECORDED_BODY, sort_keys=True)
    assert [e["shape"] for e in B_LOG if e.get("event") == "side_ask_shape"] == ["plain"]


def test_switch_1_the_consider_ask_is_prefixed_and_the_brace_goes_back(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SIDE_ASK_PREFIX", "1")
    posted = []
    monkeypatch.setattr(B, "_stream_chat_text", _brain(posted))
    raw = B._consider_ask(consider.messages("keep reading Genesis, please", "Hey."))
    assert len(posted) == 1
    assert posted[0]["messages"][-1] == {"role": "assistant", "content": "{"} and posted[0]["continue_final_message"] is True
    assert posted[0]["messages"][:-1] == RECORDED_BODY["messages"]
    assert raw == "{" + JSON_LINE and consider.parse(raw)["done"] is True
    assert [e["shape"] for e in B_LOG if e.get("event") == "side_ask_shape"] == ["prefix"]


def test_switch_auto_empty_then_one_prefixed_reask_then_prefix_from_then_on(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SIDE_ASK_PREFIX", "auto")
    posted = []
    monkeypatch.setattr(B, "_stream_chat_text", _brain(posted))
    msgs = consider.messages("keep reading Genesis, please", "Hey.")
    assert consider.parse(B._consider_ask(msgs))["done"] is True
    assert [bool(p.get("continue_final_message")) for p in posted] == [False, True]
    posted.clear()
    B._consider_ask(msgs)
    assert [bool(p.get("continue_final_message")) for p in posted] == [True]          # from then on: prefix first


def test_switch_auto_stays_plain_while_plain_answers(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SIDE_ASK_PREFIX", "auto")
    posted = []
    monkeypatch.setattr(B, "_stream_chat_text", _brain(posted, empty_plain=False))
    raw = B._consider_ask(consider.messages("hi", ""))
    assert consider.parse(raw) and len(posted) == 1 and "continue_final_message" not in posted[0]


@pytest.mark.parametrize("mode", ["1", "auto"])
def test_a_4xx_on_the_prefixed_shape_goes_back_to_plain_for_good(monkeypatch, mode):
    monkeypatch.setenv("EAR_BRIDGE_SIDE_ASK_PREFIX", mode)
    posted = []
    monkeypatch.setattr(B, "_stream_chat_text", _brain(posted, refuse=422))
    msgs = consider.messages("keep reading Genesis, please", "Hey.")
    assert B._consider_ask(msgs) == ""                       # plain is empty on this stub: no crash, no text
    posted.clear()
    B._consider_ask(msgs)
    assert posted and not any(p.get("continue_final_message") for p in posted)
    refused = [e for e in B_LOG if e.get("event") == "side_ask_shape" and e.get("refused")]
    assert len(refused) == 1 and refused[0]["refused"] == 422


def test_no_word_inkling_in_shipped_code_or_logs():
    for f in ("reasoning_first.py", "reasoning_first_budget.json"):
        txt = (Path(RF.__file__).parent / f).read_text()
        body = txt
        assert "inkling" not in body.lower(), f


# ---- her line before a look-up (display_call.TOOL_INTRO_ASK) --------------------------------------------------------
def _intro_ask_payload():
    return {"model": "ops", "messages": [{"role": "system", "content": "You are her."}, {"role": "user", "content": "look up genesis"},
                                          {"role": "user", "content": display_call.TOOL_INTRO_ASK}], "max_tokens": 40, "stream": True}


def test_switch_0_the_intro_ask_is_today(monkeypatch):
    sent = []
    p = _intro_ask_payload()
    out = RF.side_ask(lambda b: sent.append(b) or "Looking up Genesis one for you.", p, "", ask="tool_intro", log=B._log)
    assert sent == [p] and sent[0] is p and out.startswith("Looking")


def test_switch_1_the_intro_ask_has_an_empty_prefix_and_takes_text_on_finish_length(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SIDE_ASK_PREFIX", "1")
    posted = []
    monkeypatch.setattr(B, "_stream_chat_text", _brain(posted))
    # the call site: stream_chat_text returns the text whatever finish_reason says (meta is not consulted)
    line = display_call.clean_intro(RF.side_ask(lambda b: B._stream_chat_text(LOCAL, b, meta={"finish_reason": "length"}),
                                                _intro_ask_payload(), "", ask="tool_intro", log=B._log))
    assert posted[0]["messages"][-1] == {"role": "assistant", "content": ""} and posted[0]["continue_final_message"] is True
    assert line == "Looking up that page for you."


TOOL = {"type": "function", "function": {"name": "web_read", "parameters": {"type": "object"}}}


def _agent(tmp_path, monkeypatch):
    from crissa_bridge import connect, own_tools
    (tmp_path / "agent.json").write_text(json.dumps({"url": "https://api.x.ai/v1", "model": "grok-x", "key": "k"}))
    monkeypatch.setattr(connect.A, "path", lambda home=None: tmp_path / "agent.json")
    monkeypatch.delenv("RAIL_VOICE_LLM", raising=False)
    monkeypatch.delenv("EAR_BRIDGE_OPS", raising=False)
    monkeypatch.setattr(B, "_crissa_soul", lambda: "You are her.")
    monkeypatch.setattr(display_call, "tools", lambda url="": [TOOL])
    monkeypatch.setattr(B, "OWN_TOOL_GUARD", False)
    monkeypatch.setattr(own_tools, "handles", lambda n: n in ("recall", "web_read"))
    monkeypatch.setattr(display_call, "run", lambda calls, url, **k: [dict(c, result="ok") for c in calls.done()])
    monkeypatch.setenv("EAR_BRIDGE_TOOL_INTRO", "1")
    monkeypatch.setattr(B, "_gateway", lambda p="crissa": {"url": "https://api.x.ai/v1/chat/completions", "key": "k", "model": "grok-x",
                                                          "profile": p, "session_header": ""})


def _turn_stub(posted, cap_refuse=None):
    def fake(url, payload, **kw):
        posted.append(json.loads(json.dumps(payload)))
        msgs = payload.get("messages") or []
        if "tools" not in payload and msgs and msgs[-1].get("content") in (display_call.TOOL_INTRO_ASK,) or \
                (payload.get("continue_final_message") and "tools" not in payload):
            time.sleep(0.0)
            return "Looking that page up for you."
        if cap_refuse and "custom_logit_processor" in payload:
            raise _http(cap_refuse)
        calls = kw.get("calls")
        if payload.get("tools") and calls is not None and not any(m.get("role") == "tool" for m in msgs):
            calls.fold([{"index": 0, "id": "c1", "function": {"name": "web_read", "arguments": ""}}])
            calls.fold([{"index": 0, "function": {"arguments": '{"url": "https://bible-api.com/genesis%201"}'}}])
            return ""
        if kw.get("on_delta"):
            kw["on_delta"]("It is up.")
        return "It is up."
    return fake


def _turn(monkeypatch, posted, **kw):
    monkeypatch.setattr(B, "_stream_chat_text", _turn_stub(posted, **kw))
    return B.crissa_reply("look up genesis one", person_id="u1", presence={"headcount": 1}, level="bau", user_voice=True,
                        on_first_clause=lambda c: None)


def test_the_intro_call_site_sends_the_prefix_and_never_the_cap(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    monkeypatch.setenv("EAR_BRIDGE_SIDE_ASK_PREFIX", "1")
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP", "64")
    posted = []
    _turn(monkeypatch, posted)
    side = [p for p in posted if "tools" not in p]
    assert len(side) == 1 and side[0]["continue_final_message"] is True and side[0]["max_tokens"] == 40
    assert "custom_logit_processor" not in side[0] and "custom_params" not in side[0]
    main = [p for p in posted if "tools" in p]
    assert main and all(p["custom_params"] == {"thinking_budget": 64} and isinstance(p["custom_logit_processor"], str) for p in main)
    assert not any(p.get("continue_final_message") for p in main)                         # no trick on a main turn


def test_cap_off_main_bodies_have_no_cap_fields_and_no_prefix(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    posted = []
    _turn(monkeypatch, posted)
    for p in posted:
        assert "custom_logit_processor" not in p and "custom_params" not in p and "continue_final_message" not in p


def test_a_4xx_on_the_cap_drops_it_for_good_and_she_still_answers(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP", "64")
    posted = []
    out = _turn(monkeypatch, posted, cap_refuse=400)
    assert "It is up." in out
    main = [p for p in posted if "tools" in p]
    assert "custom_logit_processor" in main[0] and "custom_logit_processor" not in main[-1]
    posted.clear()
    _turn(monkeypatch, posted)
    assert not any("custom_logit_processor" in p for p in posted)
    assert len([e for e in B_LOG if e.get("event") == "think_cap_off"]) == 1


def test_a_missing_budget_file_means_cap_off_and_one_log_line(tmp_path, monkeypatch):
    _agent(tmp_path, monkeypatch)
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP", "64")
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP_FILE", str(tmp_path / "nope.json"))
    posted = []
    out = _turn(monkeypatch, posted)
    _turn(monkeypatch, posted)
    assert "It is up." in out and not any("custom_logit_processor" in p for p in posted)
    assert len([e for e in B_LOG if e.get("event") == "think_cap_off"]) == 1


def test_the_shipped_budget_file_reads(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP", "128")
    p = {"messages": [], "tools": [TOOL]}
    assert RF.apply_cap(p, B._log) is True
    assert p["custom_params"] == {"thinking_budget": 128} and "callable" in p["custom_logit_processor"]


# ---- the settings travel with the brain choice ---------------------------------------------------------------------
def test_the_agent_file_carries_the_values_and_the_environment_wins(monkeypatch):
    monkeypatch.setattr(RF, "_cfg", lambda key: {"side_ask_prefix": "auto", "think_cap": 64}.get(key))
    assert RF.side_mode() == "auto" and RF.think_cap() == 64
    monkeypatch.setenv("EAR_BRIDGE_SIDE_ASK_PREFIX", "0")
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP", "0")
    assert RF.side_mode() == "0" and RF.think_cap() == 0


# ---- tonight's 20 recorded side asks against a stub brain -----------------------------------------------------------
def test_replay_of_the_20_recorded_side_asks(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_SIDE_ASK_PREFIX", "auto")

    def brain(url, payload, **kw):                   # empty without the prefix; with it, the recorded Qwen answer
        if not payload.get("continue_final_message"):
            return ""
        last = payload["messages"][-1]["content"]
        kind = "b" if payload["messages"][-2]["content"] == display_call.TOOL_INTRO_ASK else "a"
        rec = next(r for r in FIX if r["kind"] == kind and r["user"] in json.dumps(payload["messages"], ensure_ascii=False))
        return rec["qwen_reply"][1:] if last == "{" else rec["qwen_reply"]
    monkeypatch.setattr(B, "_stream_chat_text", brain)
    assert len(FIX) == 20
    ok = 0
    for r in FIX:
        if r["kind"] == "a":
            got = consider.parse(B._consider_ask(consider.messages(r["user"], r["her_last"])))
            assert got is not None and got["done"] == r["qwen_done"] and got["to_me"] == r["qwen_to_me"]
        else:
            p = _intro_ask_payload()
            p["messages"][1] = {"role": "user", "content": r["user"]}
            txt = RF.side_ask(lambda b: B._stream_chat_text(LOCAL, b), p, "", ask="tool_intro", log=B._log)
            assert txt.strip() == r["qwen_reply"].strip()
        ok += 1
    assert ok == 20
    assert len([e for e in B_LOG if e.get("event") == "side_ask_auto_on"]) == 1       # one empty reply, then the prefix for all


# ---- the revise path (the rest of her reply after he added words): a main-style ask with no tools --------------------
def _revise(monkeypatch, posted, refuse=None):
    def fake(url, payload, **kw):
        posted.append(json.loads(json.dumps(payload)))
        if refuse and "custom_logit_processor" in payload:
            raise _http(refuse)
        return "and the rest of it."
    monkeypatch.setattr(B, "_stream_chat_text", fake)
    return B.crissa_revise_remainder(spoken="Sure.", extra="and more", draft_rest="old rest")


def test_revise_off_has_no_cap_fields(monkeypatch):
    posted = []
    assert _revise(monkeypatch, posted) == "and the rest of it."
    assert "custom_logit_processor" not in posted[0] and "custom_params" not in posted[0] and "continue_final_message" not in posted[0]


def test_revise_carries_the_cap_when_on(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP", "64")
    posted = []
    _revise(monkeypatch, posted)
    assert posted[0]["custom_params"] == {"thinking_budget": 64} and "tools" not in posted[0]


def test_revise_4xx_drops_the_cap_and_asks_again(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_THINK_CAP", "64")
    posted = []
    assert _revise(monkeypatch, posted, refuse=400) == "and the rest of it."
    assert len(posted) == 2 and "custom_logit_processor" not in posted[1]
