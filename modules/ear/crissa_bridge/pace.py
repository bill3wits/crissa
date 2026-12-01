"""HER BRAIN PACED TO HER VOICE (way 2 A, opus 11-28, dark; his word "try both solutions").

WHY. Her drawn head (the FlashHead service), her brain (her own engine on this machine) and her voice share one card. While
her brain writes, the full decoder draws a chunk of 1.12 s in about 1.2-1.5 s (slower than real time); with her brain quiet
in about 0.82 s. She writes far faster than she speaks (measured 11-27: about 52 tokens a second continuous, about 14x her
speaking rate of ~15 characters a second), so a long answer or a reading keeps the card busy for its whole first line and
then sits idle. Measured on scratch (share TEST-20261127-4d-opening-in-hand.md, "Pacing her brain"): the same 12 s line on
the full decoder went from 1.19-1.21x real time (writing continuously) to a mean 0.88x (40-token bursts with gaps, the
written text continued with continue_final_message).

WHAT. While the reply is being READ ALOUD AS IT STREAMS (the stream reader, ear_bridge.StreamReader, engaged), the written
text is kept at most AHEAD_CHARS characters past what her voice has said (estimated from the piece on the air and her
speaking rate). The first ask is capped at FIRST_TOKENS (a turn that offers tools is not capped: a tool call must never be
cut; it is ended at a clean point once past the margin, which costs her engine about 2 s more writing before it drops the
request); the rest is asked for in short bursts (BURST_TOKENS, continue_final_message: the words written so far are the
start of her answer, never re-written), each sent only once her voice has caught up by RESUME_CHARS. Nothing else changes:
- her first clause is never delayed: nothing waits before the reader is engaged (that comes after the clause is said);
- the words are hers as written: each burst continues the text exactly (a doubled space at a seam is dropped);
- a stop, a barge-in or his further words (the caller's stop()) end it at once, between or inside a burst;
- a stall (her voice not moving for STALL_S) or the reader gone = no more waiting (the rest is asked for at once);
- tool turns: a first ask that offers tools is never cut once a tool call has begun streaming, and is paced only with
  EAR_BRIDGE_PACE_TOOLS=1 (its continuations then carry tool_choice "none": no tool after the paced point);
- only her own engine on this machine (a loopback URL, no session header): an agent gateway keeps its own loop.

AHEAD_CHARS defaults to one reading piece (READ_CHUNK, 760) + LEAD_S (15 s) of speech: the stream reader arms the NEXT
piece for prespeak only once that whole piece is written, and it must be armed well before the piece on the air ends.
So pacing touches only text more than ~1,000 characters past her first clause: readings and very long answers.

Switch: EAR_BRIDGE_PACE=1 (default 0 = today, byte for byte). Dials: EAR_BRIDGE_PACE_AHEAD_CHARS, _LEAD_S (15),
_RATE (15 chars/s), _RESUME_CHARS (160), _FIRST_TOKENS (400), _BURST_TOKENS (40), _STALL_S (20), _WAIT_MAX_S (120),
_TOOLS (0)."""
from __future__ import annotations

import math
import os
import time
import urllib.parse
from typing import Any, Callable


def _f(env, key: str, default: float) -> float:
    try:
        v = str(env.get(key, "") or "").strip()
        return float(v) if v else float(default)
    except ValueError:
        return float(default)


def _on(v) -> bool:
    return str(v or "").strip().lower() in ("1", "true", "on", "yes")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return _on(e.get("EAR_BRIDGE_PACE", "0"))


def settings(env=None, read_chunk: int = 760) -> dict:
    e = os.environ if env is None else env
    rate = max(1.0, _f(e, "EAR_BRIDGE_PACE_RATE", 15.0))
    lead_s = max(0.0, _f(e, "EAR_BRIDGE_PACE_LEAD_S", 15.0))
    ahead = _f(e, "EAR_BRIDGE_PACE_AHEAD_CHARS", 0.0)
    if ahead <= 0:
        ahead = int(read_chunk) + lead_s * rate
    return {"rate": rate, "ahead_chars": int(ahead),
            "resume_chars": int(max(1.0, _f(e, "EAR_BRIDGE_PACE_RESUME_CHARS", 160.0))),
            "first_tokens": int(max(1.0, _f(e, "EAR_BRIDGE_PACE_FIRST_TOKENS", 400.0))),
            "burst_tokens": int(max(1.0, _f(e, "EAR_BRIDGE_PACE_BURST_TOKENS", 40.0))),
            "stall_s": max(0.5, _f(e, "EAR_BRIDGE_PACE_STALL_S", 20.0)),
            "wait_max_s": max(1.0, _f(e, "EAR_BRIDGE_PACE_WAIT_MAX_S", 120.0)),
            "tools": _on(e.get("EAR_BRIDGE_PACE_TOOLS", "0")), "poll_s": 0.1}


def _loopback(url: str) -> bool:
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return False
    return host in ("127.0.0.1", "localhost", "::1")


def tools_offered(payload: dict) -> bool:
    return bool(payload.get("tools")) and payload.get("tool_choice") != "none"


def eligible(url: str, payload: dict, session_header: str = "", cfg: dict | None = None) -> tuple[bool, str]:
    """(ok, why not). Her own engine only (loopback, no session header), a plain messages list, tools only by the switch."""
    cfg = cfg or settings()
    if not _loopback(url):
        return False, "not her own engine on this machine"
    if session_header:
        return False, "an agent that keeps its own conversation"
    if not isinstance(payload.get("messages"), list) or not payload["messages"]:
        return False, "no messages"
    if tools_offered(payload) and not cfg["tools"]:
        return False, "tools offered (EAR_BRIDGE_PACE_TOOLS off)"
    return True, ""


def clean_end(text: str) -> bool:
    """A point to stop writing at: after a word, a space or punctuation (never inside a tool-markup tag)."""
    t = text or ""
    if not t:
        return False
    if "<" in t[-200:]:
        return False
    return t[-1].isspace() or t[-1] in ".,;:!?)\"'"


def join(head: str, more: str) -> str:
    """The text so far + a continuation: exactly, except a doubled space at the seam."""
    if head and more and head[-1].isspace() and more[0].isspace():
        return head + more.lstrip()
    return head + more


def est_tokens(text: str, deltas: int = 0) -> int:
    return max(int(deltas), int(math.ceil(len(text or "") / 4.0)))


class Gate:
    """When to stop writing and when to write again, from ahead_fn() = characters written but not yet said (None = not
    being read as it streams: never wait)."""

    def __init__(self, ahead_fn: Callable[[], Any], cfg: dict, clock=time.time, sleep=time.sleep, log=None) -> None:
        self.ahead_fn, self.cfg, self.clock, self.sleep = ahead_fn, cfg, clock, sleep
        self.log = log or (lambda d: None)
        self.paused_s = 0.0
        self.pauses = 0

    def ahead(self):
        try:
            a = self.ahead_fn()
        except Exception:  # noqa: BLE001 - no reading: never wait
            return None
        return None if a is None else int(a)

    def full(self, text: str) -> bool:
        a = self.ahead()
        return a is not None and a >= self.cfg["ahead_chars"] and clean_end(text)

    def wait(self, stop=None) -> str:
        """Block until her voice has caught up RESUME_CHARS below the margin. 'go' | 'stop' | 'stall' | 'gone' | 'cap'."""
        a = self.ahead()
        if a is None or a < self.cfg["ahead_chars"]:
            return "go"
        t0 = self.clock()
        last, moved_at = a, t0
        self.pauses += 1
        why = "go"
        while True:
            if stop is not None and stop():
                why = "stop"
                break
            a = self.ahead()
            now = self.clock()
            if a is None:
                why = "gone"
                break
            if a <= self.cfg["ahead_chars"] - self.cfg["resume_chars"]:
                why = "go"
                break
            if a != last:
                last, moved_at = a, now
            elif now - moved_at >= self.cfg["stall_s"]:
                why = "stall"
                break
            if now - t0 >= self.cfg["wait_max_s"]:
                why = "cap"
                break
            self.sleep(self.cfg["poll_s"])
        waited = self.clock() - t0
        self.paused_s += waited
        if why != "go":
            self.log({"event": "pace_wait_end", "why": why, "waited_s": round(waited, 2)})
        return why


def paced_stream(stream: Callable[..., str], url: str, payload: dict, *, ahead_fn, stop=None, meta: dict | None = None,
                 on_delta=None, calls=None, log=None, cfg: dict | None = None, clock=time.time, sleep=time.sleep,
                 **kw) -> str:
    """`stream` (ear_bridge._stream_chat_text) called in bursts so the written text stays a margin ahead of her voice.
    Same contract as one call: returns everything written; on_delta sees the whole text so far; meta gets the LAST
    finish_reason ("stop", or "length" when her token budget ran out) and "abandoned" only for the caller's own stop."""
    cfg = cfg or settings()
    log = log or (lambda d: None)
    meta = meta if meta is not None else {}
    gate = Gate(ahead_fn, cfg, clock=clock, sleep=sleep, log=log)
    budget = payload.get("max_tokens") or None
    tools = tools_offered(payload)
    own = {"cut": False, "seen": "", "deltas": 0}

    def _stop_user() -> bool:
        return bool(stop is not None and stop())

    def _first_stop() -> bool:
        if _stop_user():
            return True
        if calls is not None and getattr(calls, "calls", None):
            return False                                   # a tool call has begun: never cut it
        if meta.get("tool_markup") or capped:
            return False                                   # a capped first ask ends on its own cap (no wasted tokens)
        if gate.full(own["seen"]):
            own["cut"] = True
            return True
        return False

    def _seen(acc: str) -> None:
        own["seen"] = acc
        own["deltas"] += 1
        if on_delta is not None:
            on_delta(acc)

    first = dict(payload)
    capped = False
    if not tools:
        cap = min(int(budget), cfg["first_tokens"]) if budget else cfg["first_tokens"]
        capped = (not budget) or cap < int(budget)
        first["max_tokens"] = cap
    text = stream(url, first, stop=_first_stop, meta=meta, on_delta=_seen, calls=calls, **kw)
    used = est_tokens(text, own["deltas"])
    bursts, done_why, paced_off = 0, "", False
    if own["cut"] and not _stop_user():
        meta.pop("abandoned", None)                        # ended by the pace, not by him
        log({"event": "pace_cut", "chars": len(text), "ahead": gate.ahead()})
    while True:
        fr = meta.get("finish_reason")
        if _stop_user():
            meta["abandoned"] = True
            done_why = "stop"
            break
        if (calls is not None and getattr(calls, "calls", None)) or meta.get("tool_markup"):
            done_why = "tool"
            break
        ended_by_us = own["cut"] or (capped and fr == "length")
        if not ended_by_us:
            done_why = str(fr or "end")
            break
        if budget and used >= int(budget):
            meta["finish_reason"] = "length"
            done_why = "budget"
            break
        w = gate.wait(_stop_user)
        if w == "stop":
            meta["abandoned"] = True
            done_why = "stop"
            break
        a = gate.ahead()
        if w in ("stall", "gone", "cap") or a is None or paced_off:
            paced_off = True                               # not being read as it streams (or stuck): the rest at once
            burst = (int(budget) - used) if budget else 0
        else:
            room = cfg["ahead_chars"] - a
            burst = max(cfg["burst_tokens"], int(math.ceil(room / 4.0)))
            if budget:
                burst = min(burst, int(budget) - used)
        capped = (burst > 0) and ((not budget) or burst < int(budget) - used)
        head = text
        body = dict(payload, messages=list(payload["messages"]) + [{"role": "assistant", "content": head}],
                    continue_final_message=True, add_generation_prompt=False)
        if burst > 0:
            body["max_tokens"] = int(burst)
        else:
            body.pop("max_tokens", None)                   # no budget of hers and no pacing left: the rest uncapped
        if tools:
            body["tool_choice"] = "none"                   # (EAR_BRIDGE_PACE_TOOLS) no tool after the paced point
        own["cut"], own["deltas"] = False, 0
        meta.pop("finish_reason", None)

        def _more(acc2: str, _h=head) -> None:
            own["deltas"] += 1
            if on_delta is not None:
                on_delta(join(_h, acc2))
        try:
            more = stream(url, body, stop=_stop_user, meta=meta, on_delta=_more, calls=None,
                          **{k: v for k, v in kw.items() if k not in ("on_tool", "on_tool_info")})
        except Exception as e:  # noqa: BLE001 - a failed burst ends the answer here; the reader drops its unfinished tail
            log({"event": "pace_burst_error", "error": str(e)[:200], "chars": len(text)})
            meta["finish_reason"] = "length"
            done_why = "error"
            break
        bursts += 1
        text = join(head, more)
        used += est_tokens(more, own["deltas"])
        if not more:
            done_why = str(meta.get("finish_reason") or "empty")
            break
    log({"event": "pace_done", "why": done_why, "bursts": bursts, "chars": len(text), "paused_s": round(gate.paused_s, 2),
         "pauses": gate.pauses, "finish_reason": meta.get("finish_reason")})
    return text
