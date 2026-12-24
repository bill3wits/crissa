"""EVERY LINE SHE SPEAKS OBEYS THE MIC (build 30, 12-21): the lines the bridge speaks by itself (a job's done line, a working
line, a hang-on, a tool callout, an offer) take the same mic rule her answer lines take, through the same roads:

  1. never STARTED while his voice is in use: held unheard until the microphone is quiet (the sentence yield's own wait and
     cap, EAR_BRIDGE_SENTENCE_YIELD_MAX_S);
  2. if his voice comes while the line is being made ready, house-speak yields before any sound (--yield-on-mic, rc 75);
  3. then: no words, or words that are not to her (the existing judge) -> the line is said again from its start; a real
     sentence -> the line leaves the air, his words go as ONE inline turn, and the line's fact rides into that turn on the
     cut to-do (cut_rework.collect_unsent), never both said again and carried.

Acts only where HOUSE_SPEAK_MIC_HOLD is '1'; in 'report' it logs one `announce_yield` row (act would) per voice and changes
nothing.
EAR_BRIDGE_MIC_ANNOUNCE_SCOPE (default 1; 0 = today's call sequence exactly): lines she speaks by herself obey the mic.
No new word list: what his words are is the existing judge's call. Pure marker here; the gate and the turn intercept are in ear_bridge.py."""
from __future__ import annotations

import os
import threading

ENV = "EAR_BRIDGE_MIC_ANNOUNCE_SCOPE"

_T = threading.local()


def scope_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


class line:
    """`with announce_yield.line(kind):` around a speak call of one of the bridge's own lines (thread-local)."""

    def __init__(self, kind: str = "announce") -> None:
        self.kind = kind

    def __enter__(self):
        self._prev = (getattr(_T, "kind", None), getattr(_T, "dropped", False))
        _T.kind, _T.dropped = self.kind, False
        return self

    def __exit__(self, *exc):
        _T.kind, _T.dropped = self._prev
        return False


def active() -> str:
    """The kind of the bridge's own line this thread is speaking ('' = an answer line or none)."""
    return str(getattr(_T, "kind", None) or "")


def mark_dropped() -> None:
    _T.dropped = True


def dropped() -> bool:
    return bool(getattr(_T, "dropped", False))
