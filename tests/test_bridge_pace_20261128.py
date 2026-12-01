"""(way 2 A, opus 11-28) HER BRAIN PACED TO HER VOICE (modules/ear/crissa_bridge/pace.py, EAR_BRIDGE_PACE, dark): while the
answer is read as it streams, the written text stays a margin ahead of what her voice has said; past it the rest comes in
short continued bursts. Model-free: a fake stream with the real _stream_chat_text contract (stop() between pieces, max_tokens
in tokens, meta finish_reason / abandoned, on_delta with everything so far). Pinned: off = one call as today; the words are
exactly the model's (no loss, no doubling at a seam); the first ask runs unpaced until the reader says it is ahead; the
caller's stop ends it inside a wait; a stall / no reader = no more waiting; tool turns are not paced unless switched, and a
tool call that began is never cut; only her own engine on this machine; her token budget is kept; the reader's estimate."""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import pace  # noqa: E402

URL = "http://127.0.0.1:8000/v1/chat/completions"
WORDS = ["Word%d" % i + ("." if i % 9 == 8 else "") for i in range(300)]
TOKENS = [(" " if i else "") + w for i, w in enumerate(WORDS)]    # one token = one word piece, like a model's stream
FULL = "".join(TOKENS)


class FakeBrain:
    """The model: writes TOKENS in order; a continuation goes on from the assistant prefix it is given."""

    def __init__(self, tokens=TOKENS, tool_at=None):
        self.tokens, self.calls, self.tool_at = tokens, [], tool_at

    def __call__(self, url, body, *, stop=None, meta=None, on_delta=None, calls=None, **kw):
        self.calls.append(body)
        prefix = ""
        if body.get("continue_final_message"):
            prefix = body["messages"][-1]["content"]
        start = len(prefix)
        # where the prefix ends in the full text (it must be a prefix of it: the words are never re-written)
        assert FULL.startswith(prefix), "the continuation was not asked from her own words"
        i, n = 0, 0
        acc_all = ""
        for t in self.tokens:
            if len(acc_all) >= start:
                break
            acc_all += t
            i += 1
        cap = body.get("max_tokens")
        acc = ""
        while i < len(self.tokens):
            if stop is not None and stop():
                if meta is not None:
                    meta["abandoned"] = True
                return acc
            if cap is not None and n >= cap:
                meta["finish_reason"] = "length"
                return acc
            if self.tool_at is not None and calls is not None and i == self.tool_at:
                calls.calls[0] = {"id": "c1", "name": "display", "args": "{"}
            acc += self.tokens[i]
            i += 1
            n += 1
            if on_delta:
                on_delta(acc)
        meta["finish_reason"] = "stop"
        return acc


class Voice:
    """Her voice's progress as the reader reports it: unsaid = written - said (said moves by hand in the tests)."""

    def __init__(self):
        self.written, self.said, self.engaged = 0, 0, True

    def __call__(self):
        return (self.written - self.said) if self.engaged else None


def _cfg(**kw):
    c = pace.settings(env={}, read_chunk=760)
    c.update({"ahead_chars": 200, "resume_chars": 40, "first_tokens": 60, "burst_tokens": 10, "stall_s": 5.0,
              "wait_max_s": 60.0, "poll_s": 0.0})
    c.update(kw)
    return c


def _run(voice, brain, payload=None, stop=None, cfg=None, calls=None, advance=40):
    """paced_stream with a fake clock: each wait poll moves her voice `advance` characters."""
    clock = {"t": 0.0}
    seen = []

    def on_delta(acc):
        seen.append(acc)
        voice.written = len(acc)

    def sleep(dt):
        clock["t"] += 0.5
        voice.said = min(voice.written, voice.said + advance)

    meta = {}
    body = payload or {"model": "ops", "messages": [{"role": "user", "content": "read"}], "max_tokens": 4096}
    out = pace.paced_stream(brain, URL, body, ahead_fn=voice, stop=stop, meta=meta, on_delta=on_delta, calls=calls,
                            cfg=cfg or _cfg(), clock=lambda: clock["t"], sleep=sleep)
    return out, meta, seen


def test_off_by_default_and_the_margin_is_one_piece_plus_fifteen_seconds():
    assert pace.on(env={}) is False and pace.on(env={"EAR_BRIDGE_PACE": "1"}) is True
    c = pace.settings(env={}, read_chunk=760)
    assert c["ahead_chars"] == 760 + 15 * 15 and c["burst_tokens"] == 40 and c["tools"] is False
    assert pace.settings(env={"EAR_BRIDGE_PACE_AHEAD_CHARS": "500"})["ahead_chars"] == 500


def test_the_words_are_exactly_hers_and_they_come_in_bursts():
    brain, voice = FakeBrain(), Voice()
    out, meta, seen = _run(voice, brain)
    assert out == FULL and meta["finish_reason"] == "stop" and "abandoned" not in meta
    assert len(brain.calls) > 3                                    # the first ask, then bursts
    assert all(c.get("continue_final_message") for c in brain.calls[1:])
    assert all(c["messages"][-1]["role"] == "assistant" for c in brain.calls[1:])
    for a, b in zip(seen, seen[1:]):
        assert b.startswith(a) or a.startswith(b[:len(a)])          # what she was handed only grows
    assert seen[-1] == FULL


def test_never_waits_before_the_reader_is_engaged_one_call_when_short():
    brain, voice = FakeBrain(tokens=TOKENS[:30]), Voice()
    voice.engaged = False
    out, meta, _ = _run(voice, brain)
    assert out == "".join(TOKENS[:30]) and len(brain.calls) == 1 and meta["finish_reason"] == "stop"


def test_the_first_ask_writes_up_to_the_margin_unpaced():
    brain, voice = FakeBrain(), Voice()
    out, _, seen = _run(voice, brain)
    first_len = len(brain.calls[0] and seen[0]) if seen else 0
    assert brain.calls[0].get("max_tokens") == 60 and not brain.calls[0].get("continue_final_message")
    assert first_len > 0


def test_his_stop_ends_it_inside_a_wait():
    brain, voice = FakeBrain(), Voice()
    st = {"n": 0}

    def stop():
        st["n"] += 1
        return st["n"] > 60
    out, meta, _ = _run(voice, brain, stop=stop, advance=0)        # her voice never moves: it waits, then he stops it
    assert meta.get("abandoned") is True and FULL.startswith(out) and len(out) < len(FULL)


def test_a_stall_stops_the_waiting_and_the_rest_comes_at_once():
    brain, voice = FakeBrain(), Voice()
    out, meta, _ = _run(voice, brain, advance=0, cfg=_cfg(stall_s=2.0))
    assert out == FULL and meta["finish_reason"] == "stop"
    assert "max_tokens" in brain.calls[-1] and brain.calls[-1]["max_tokens"] > 10   # unpaced: her budget, not a burst


def test_her_budget_is_kept():
    brain, voice = FakeBrain(), Voice()
    body = {"model": "ops", "messages": [{"role": "user", "content": "read"}], "max_tokens": 120}
    out, meta, _ = _run(voice, brain, payload=body, cfg=_cfg(first_tokens=50))
    assert meta["finish_reason"] == "length" and FULL.startswith(out)
    assert len(out) <= len("".join(TOKENS[:121]))


def test_tool_turns_are_not_paced_unless_switched():
    ok, why = pace.eligible(URL, {"messages": [{"role": "user"}], "tools": [{"x": 1}]}, "", _cfg())
    assert not ok and "tools" in why
    ok, _ = pace.eligible(URL, {"messages": [{"role": "user"}], "tools": [{"x": 1}], "tool_choice": "none"}, "", _cfg())
    assert ok
    assert pace.eligible(URL, {"messages": [{"role": "user"}], "tools": [{"x": 1}]}, "", _cfg(tools=True))[0]


def test_only_her_own_engine():
    assert not pace.eligible("https://api.x.ai/v1/chat/completions", {"messages": [{"role": "user"}]}, "", _cfg())[0]
    assert not pace.eligible(URL, {"messages": [{"role": "user"}]}, "X-Session", _cfg())[0]
    assert pace.eligible(URL, {"messages": [{"role": "user"}]}, "", _cfg())[0]


class _Calls:
    def __init__(self):
        self.calls = {}


def test_a_tool_call_that_began_is_never_cut_and_ends_the_pacing():
    brain, voice = FakeBrain(tool_at=5), Voice()
    body = {"model": "ops", "messages": [{"role": "user", "content": "show"}], "tools": [{"x": 1}], "max_tokens": 4096}
    out, meta, _ = _run(voice, brain, payload=body, cfg=_cfg(tools=True), calls=_Calls())
    assert out == FULL and len(brain.calls) == 1 and "max_tokens" in brain.calls[0] and brain.calls[0]["max_tokens"] == 4096


def test_a_tool_turn_switched_on_continues_with_tool_choice_none():
    brain, voice = FakeBrain(), Voice()
    body = {"model": "ops", "messages": [{"role": "user", "content": "tell"}], "tools": [{"x": 1}], "max_tokens": 4096}
    out, meta, _ = _run(voice, brain, payload=body, cfg=_cfg(tools=True), calls=_Calls())
    assert out == FULL and brain.calls[0]["max_tokens"] == 4096                 # the first ask uncapped (a tool call may come)
    assert len(brain.calls) > 1 and all(c.get("tool_choice") == "none" for c in brain.calls[1:])


def test_seam_spaces_are_never_doubled():
    assert pace.join("one two ", " three") == "one two three"
    assert pace.join("one two", " three") == "one two three"
    assert pace.join("one tw", "o three") == "one two three"


def test_clean_end_never_inside_a_tag():
    assert pace.clean_end("Hello there. ") and pace.clean_end("Hello there.")
    assert not pace.clean_end("Hello the") and not pace.clean_end("ok <tool_call> x ")


def test_the_reader_reports_what_is_written_but_not_said(monkeypatch):
    from crissa_bridge import ear_bridge as eb
    monkeypatch.setenv("EAR_BRIDGE_PRESPEAK_PIECES", "0")
    clause = "Here is the reading."
    rest = " ".join("Sentence number %d of the reading is here." % i for i in range(40))
    gate = {"go": False}

    def speak(p):
        while not gate["go"]:
            time.sleep(0.01)
    r = eb.StreamReader(speak, lambda: True, engage=100, first=200, chunk=760, limit=16000)
    assert r.pace_unsaid() is None                                  # not engaged: never waits
    r.feed(clause + " " + rest)
    r.clause_said(clause)
    time.sleep(0.3)                                                 # the first piece is on the air
    u = r.pace_unsaid(rate=15.0)
    assert u is not None and len(rest) - 200 - 10 <= u <= len(rest) + 1
    gate["go"] = True
    r.finish(clause + " " + rest)
    r.join(10)
