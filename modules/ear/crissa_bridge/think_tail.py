"""think_tail: an answer written twice around a stray '</think>' is said once (2026-12-03, build 25, foreman 02's order).

WHAT HAPPENS. With thinking off, her brain sometimes writes a plain answer, then a closing think mark, then the same answer
again, word for word (turn 0023 'I was trying to pronounce it': the served path, streamed, 2 of 30 and 3 of 31 on the
no-explain template; the raw path, the old house template, 1 of 30). The bridge took out only the mark
(ear_bridge's final clean; speakable.strip_thinking), and a spoken turn is said as it streams, so she said the answer
twice.

WHAT THIS DOES. While her reply streams, the first '</think>' that comes after at least HEAD_MIN_WORDS words (and with no
'<think>' opened before it) is a seam. What follows it is held, not spoken, until N_WORDS words of it have come:
  - the tail's words repeat the head's opening (at least MATCH of the first N, place for place): the reply ends at the
    mark. The copy is dropped, and the drop is logged;
  - anything else (new words, the 09:19 'lead-in, mark, real answer' shape): it goes on and is spoken as before.
A tool call after the mark comes as its own stream frames and is never touched. A stream that ends while the tail is still
short: dropped if its words are the head's opening, else spoken (a lone mark is left to the tag strip).

Switch: EAR_BRIDGE_THINK_TAIL_DOUBLE (code default off; ON in the shipped defaults of build 25; 0 = off: the reply as before,
byte for byte). Imports no process or network library."""
from __future__ import annotations

import os
import re

ON_ENV = "EAR_BRIDGE_THINK_TAIL_DOUBLE"
MARK = "</think>"
HEAD_MIN_WORDS = 4
N_WORDS = 6
MATCH = 0.8
_WORD = re.compile(r"[a-z0-9']+")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ON_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _words(s: str) -> list:
    return _WORD.findall(str(s or "").lower())


def _seam(acc: str) -> int:
    """Where the stray mark is, or -1 (none, an opened think block before it, or too few words before it)."""
    low = acc.lower()
    m = low.find(MARK)
    if m < 0 or "<think>" in low[:m]:
        return -1
    if len(_words(acc[:m])) < HEAD_MIN_WORDS:
        return -1
    return m


def check(acc: str, done: bool = False):
    """None (nothing to do), ("hold", m) (speak only up to m for now) or ("cut", m) (the reply ends at m)."""
    m = _seam(acc)
    if m < 0:
        return None
    hw = _words(acc[:m])
    tw = _words(acc[m + len(MARK):])
    n = min(N_WORDS, len(hw))
    if len(tw) < n:
        if not done:
            return ("hold", m)
        if tw and tw == hw[:len(tw)]:
            return ("cut", m)                    # a short copy of the opening at the very end
        return None                              # nothing or new words after the mark: as before (the tag strip
                                                 # takes a lone mark; a tool call comes as its own frames)
    same = sum(1 for a, b in zip(tw[:n], hw[:n]) if a == b) / float(n)
    return ("cut", m) if same >= MATCH else None


def speakable_prefix(acc: str) -> str:
    r = check(acc)
    return acc[:r[1]] if r else acc
