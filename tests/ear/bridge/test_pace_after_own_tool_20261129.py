"""HER BRAIN PACED AFTER HER OWN TOOLS (house-rails-77 for foreman 84, the record gate of kit 1.0.23, 2026-11-29).

read10 at 03:48:37 ("Please read me Genesis chapters one, two, and three"): her first ask made three web_reads, her lead-in
was said, and the ask after them (03:48:38) wrote the whole reading in ONE stream on the card for 29.7 s. The first reading
piece (r41892-0-p3) was promoted with no picture drawn and drew at 1.158 s per 1.12 s chunk under that write; it fell
behind and the rest of it went to her tiles.

Pacing (pace.py, EAR_BRIDGE_PACE) existed dark, but _display_round paced only an ask with `calls is None`. After her OWN
tools the next ask keeps the tools (`again`), so that ask was never paced, even with EAR_BRIDGE_PACE=1 and
EAR_BRIDGE_PACE_TOOLS=1. Fix: that ask is paced too (EAR_BRIDGE_PACE_AFTER_OWN_TOOL, default 1, acts only with both pace
switches on). Model-free: the brain is a fake stream with the real contract; her voice is a fake reader."""
from __future__ import annotations

import json

import pytest

from crissa_bridge import connect
from crissa_bridge import display_call
from crissa_bridge import ear_bridge as B
from crissa_bridge import own_tools
from crissa_bridge import pace

URL = "http://127.0.0.1:8000/v1/chat/completions"
GW = {"url": URL, "key": "", "profile": "crissa"}
WEB = {"type": "function", "function": {"name": "web_read", "parameters": {"type": "object"}}}
WORDS = ["Verse%d" % i + ("." if i % 9 == 8 else "") for i in range(900)]
TOKENS = [(" " if i else "") + w for i, w in enumerate(WORDS)]
FULL = "".join(TOKENS)
LOG: list = []
LEAD_IN = "Pulling up Genesis chapters one through three for you."


class Brain:
    """The ask after the web_reads: writes the reading token by token; a continuation goes on from its own words."""

    def __init__(self):
        self.asks = []

    def __call__(self, url, body, *, stop=None, meta=None, on_delta=None, calls=None, **kw):
        self.asks.append(json.loads(json.dumps(body)))
        prefix = body["messages"][-1]["content"] if body.get("continue_final_message") else ""
        assert FULL.startswith(prefix)
        i, acc_all = 0, ""
        while i < len(TOKENS) and len(acc_all) < len(prefix):
            acc_all += TOKENS[i]
            i += 1
        cap, n, acc = body.get("max_tokens"), 0, ""
        while i < len(TOKENS):
            if stop is not None and stop():
                if meta is not None:
                    meta["abandoned"] = True
                return acc
            if cap is not None and n >= cap:
                meta["finish_reason"] = "length"
                return acc
            acc += TOKENS[i]
            i, n = i + 1, n + 1
            if on_delta:
                on_delta(acc)
        meta["finish_reason"] = "stop"
        return acc


class Voice:
    """The reader: written-but-unsaid characters; each poll of the pace's wait lets her say a little more. engage_at: the
    reader engages only once that much is written (None before: the lead-in is still being said)."""

    def __init__(self, engage_at=0):
        self.written, self.said, self.engage_at = 0, 0, engage_at

    def __call__(self):
        if self.written < self.engage_at:
            return None
        return self.written - self.said


@pytest.fixture()
def road(monkeypatch):
    for k in ("EAR_BRIDGE_PACE", "EAR_BRIDGE_PACE_TOOLS", "EAR_BRIDGE_READ_FROM_SHOWN", "EAR_BRIDGE_SHOWN_READ_ASKED",
              "EAR_BRIDGE_AFTER_TOOL_TODO", "EAR_BRIDGE_CARRY_TODO"):
        monkeypatch.delenv(k, raising=False)
    LOG.clear()
    monkeypatch.setattr(B, "_log", lambda ev: LOG.append(ev))
    monkeypatch.setattr(B, "OWN_TOOL_GUARD", False)
    monkeypatch.setattr(B, "board_pin_new_page", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(own_tools, "handles", lambda name: name in ("web_read", "recall"))
    monkeypatch.setattr(own_tools, "note_ran", lambda ran: None)
    monkeypatch.setattr(connect, "session_header", lambda *a, **k: "")
    done = {"n": 0}

    def run_calls(calls, url, **kw):
        if done["n"]:
            return []
        done["n"] += 1
        return [{"id": "w%d" % i, "name": "web_read", "args": '{"url": "https://bible-api.com/genesis%%20%d"}' % i,
                 "result": 'page text (the first 6000 characters):\n{"reference":"Genesis %d"}' % i} for i in (1, 2, 3)]

    monkeypatch.setattr(display_call, "run", run_calls)
    brain, voice = Brain(), Voice()
    monkeypatch.setattr(B, "_stream_chat_text", brain)
    real_settings = pace.settings

    def settings(env=None, read_chunk=760):                 # the real dials and switches, with a test clock's waits
        return dict(real_settings(env, read_chunk=read_chunk), ahead_chars=985, resume_chars=160, burst_tokens=40,
                    poll_s=0.0, stall_s=1e9, wait_max_s=1e9)
    monkeypatch.setattr(pace, "settings", settings)

    def sleep(dt):
        voice.said = min(voice.written, voice.said + 25)     # her voice moves on while the brain waits

    real = pace.paced_stream
    monkeypatch.setattr(pace, "paced_stream", lambda *a, **kw: real(*a, sleep=sleep, **kw))

    def go(pace_ahead=True, engage_at=0):
        voice.engage_at = engage_at
        payload = {"model": "ops", "max_tokens": 4096, "tools": [WEB],
                   "messages": [{"role": "system", "content": "You are her."},
                                {"role": "user", "content": "Please read me Genesis chapters one, two, and three"}]}
        calls = display_call.Calls()
        calls.calls[0] = {"id": "w1", "name": "web_read", "args": "{}"}
        seen = []

        def on_delta(acc):
            seen.append(acc)
            voice.written = max(0, len(acc) - len(LEAD_IN) - 1)

        out = B._display_round(payload, LEAD_IN, calls, GW, "s1", {}, lambda: False, on_delta,
                               pace_ahead=voice if pace_ahead else None)
        return out, brain.asks, seen
    return go


def _ev(name):
    return [e for e in LOG if e.get("event") == name]


def test_the_ask_after_her_own_web_reads_is_paced(road, monkeypatch):
    """TONIGHT'S SHAPE: three web_reads, then the reading written while the reader is engaged. Paced: written in bursts a
    margin ahead of her voice, never one 30 s stream (on 1c37f193a: ONE ask, no pace event)."""
    monkeypatch.setenv("EAR_BRIDGE_PACE", "1")
    monkeypatch.setenv("EAR_BRIDGE_PACE_TOOLS", "1")
    out, asks, _ = road()
    assert _ev("pace_on") and _ev("pace_on")[0]["road"] == "after_own_tool"
    assert len(asks) > 3, "one stream: the record's 29.7 s write"
    first, rest = asks[0], asks[1:]
    assert first.get("tools") and first.get("tool_choice") != "none"     # she may still reach for a tool before the margin
    assert all(a.get("continue_final_message") and a.get("tool_choice") == "none" for a in rest)
    assert all(a.get("max_tokens", 10 ** 6) <= 4096 for a in rest)
    assert out == LEAD_IN + " " + FULL                                  # her words exactly, nothing lost or doubled
    done = _ev("pace_done")
    assert done and done[-1]["road"] == "after_own_tool" and done[-1]["bursts"] >= 2 and done[-1]["chars"] == len(FULL)
    assert _ev("pace_cut") and all(e["road"] == "after_own_tool" for e in _ev("pace_cut"))


def test_with_pace_tools_off_it_is_one_ask_and_says_why(road, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PACE", "1")
    out, asks, _ = road()
    assert len(asks) == 1 and out == LEAD_IN + " " + FULL
    sk = _ev("pace_skip")
    assert sk and sk[0]["road"] == "after_own_tool" and "tools offered" in sk[0]["why"]


def test_pace_off_is_one_ask_and_no_pace_event(road):
    out, asks, _ = road(pace_ahead=False)
    assert len(asks) == 1 and out == LEAD_IN + " " + FULL
    assert not [e for e in LOG if str(e.get("event", "")).startswith("pace")]


def test_its_own_kill_switch_is_one_ask_as_before(road, monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_PACE", "1")
    monkeypatch.setenv("EAR_BRIDGE_PACE_TOOLS", "1")
    monkeypatch.setattr(B, "PACE_AFTER_OWN_TOOL", False)
    out, asks, _ = road()
    assert len(asks) == 1 and out == LEAD_IN + " " + FULL
    assert not [e for e in LOG if str(e.get("event", "")).startswith("pace")]


def test_the_switch_defaults_on_but_acts_only_with_both_pace_switches():
    import os
    if "EAR_BRIDGE_PACE_AFTER_OWN_TOOL" not in os.environ:
        assert B.PACE_AFTER_OWN_TOOL is True
    assert pace.on(env={}) is False                                      # the code default stays off


def test_engaged_mid_stream_the_first_ask_is_ended_at_once(road, monkeypatch):
    """THE RECORD'S TIMING (e4's review): the ask after the web_reads began at 03:48:38 and streamed freely while the
    lead-in was said; the reader engaged at 03:48:44 with 2488 characters written, already past the margin (985). Paced,
    that first ask ends at the next clean point after the reader engages (not at the end of the reading, 03:49:06), and
    the rest comes in bursts."""
    monkeypatch.setenv("EAR_BRIDGE_PACE", "1")
    monkeypatch.setenv("EAR_BRIDGE_PACE_TOOLS", "1")
    out, asks, seen = road(engage_at=2488)
    assert out == LEAD_IN + " " + FULL
    cut = _ev("pace_cut")
    assert cut and cut[0]["road"] == "after_own_tool"
    assert 2488 <= cut[0]["chars"] <= 2488 + 40, cut[0]                 # ended at the first clean point once engaged
    assert cut[0]["ahead"] >= 985                                        # it was already past the margin
    assert len(asks) > 3 and all(a.get("continue_final_message") for a in asks[1:])
