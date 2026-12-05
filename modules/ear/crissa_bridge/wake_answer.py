"""Her answer to her name, as close to the metal as it can be (build 25, A1; his rules of 2026-12-04: she answers her name
at once, THE ONLY DELAY IS THE USER'S DIAL, who is speaking is checked in parallel and never delays a reply, identity limits
content only).

What this module owns, with the switch EAR_BRIDGE_WAKE_SHORT_LINE (code default off; ON in the shipped defaults of build 25;
0 = 24's behaviour: the old ack lists, a name with a request gets no ack):
  - the SHORT LINE: 'Hey.' or 'Hang on.', picked at random, never the same twice running (the last pick is kept in
    memory); her name with a request in one breath gets it too (24 skipped the ack there);
  - the ack's own window (ACK): while the short line is on the air, his words are HIS TURN: the over-line rule (which stops
    her for a request said over her line, and treats his words as a barge of an answer) does not apply to it, because the
    short line is not an answer;
  - nothing here reads an identity: no presence call, no name, no wait. The line is the same for everyone; who spoke only
    limits what the turn may do after, never when she answers.

'Hang on.' is one of the ear's stop words (own_voice.STOP_WORDS, crissa_ear/barge.STOP_WORDS). It is her own line when she
says it: the bridge learns every line it speaks (speak_blocking -> SayLog.begin) and house-speak writes the gate file with
the line's air clock, and both rules read a stop word as a stop only when it is not in her own stretch (own_voice.stops_her,
barge.judge_interrupt). tests/ear/bridge/test_wake_answer_20261204.py pins both.
"""
from __future__ import annotations

import os
import random
import threading
import time

ON_ENV = "EAR_BRIDGE_WAKE_SHORT_LINE"
LINES = ("Hey.", "Hang on.")
CUE_ASYNC_ENV = "EAR_BRIDGE_WAKE_CUE_ASYNC"
ACK_MAX_S = 8.0                 # an ack window never outlives this, whatever happens to its line

_LOCK = threading.Lock()
_LAST = {"line": ""}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ON_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def cue_async_on(env=None) -> bool:
    """The close-up cue runs beside the short line, never before it (needs the short line on; code default off)."""
    e = os.environ if env is None else env
    return on(e) and str(e.get(CUE_ASYNC_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def pick(rng=None, lines=LINES) -> str:
    """One short line, never the one picked last time (kept in memory, by the process)."""
    r = rng or random
    with _LOCK:
        options = [x for x in lines if x != _LAST["line"]] or list(lines)
        line = r.choice(options)
        _LAST["line"] = line
        return line


def forget() -> None:
    with _LOCK:
        _LAST["line"] = ""


class _Ack:
    """The short line is on the air (set by the wake path around its speech)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._since = 0.0

    def begin(self, now: float | None = None) -> None:
        with self._lock:
            self._since = time.time() if now is None else float(now)

    def end(self) -> None:
        with self._lock:
            self._since = 0.0

    def active(self, now: float | None = None) -> bool:
        now = time.time() if now is None else float(now)
        with self._lock:
            return bool(self._since) and now - self._since <= ACK_MAX_S


ACK = _Ack()
