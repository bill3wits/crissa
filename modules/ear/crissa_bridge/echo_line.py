"""CRISSA'S OWN SOUND COMING BACK: the fact and the principle the judge of words said over a line is given (build 31, 12-24,
job M3; EAR_BRIDGE_OVER_LINE_ECHO = report (default) | 1 | 0).

Measured on the shipped judge text: when no voice was matched to anyone (the voice fact absent, "matched nobody", "too short to
tell"), words Crissa herself was speaking, picked up by the microphone, were answered PAUSE where IGNORE is right. The over-line
ask already carries the line on the air (`said`, the end of what was spoken, and `next_sentence`); what it lacked is the plain
statement that the heard words ARE part of that line, and what that means in a voice nobody matched.

Pure functions, no I/O:

  sentences(base, words, where) -> list   [] where the voice is matched (or may be the person's): nothing is added. Otherwise
                                          the fact and the principle, both ONLY when the heard words are a run of
                                          words of the line on the air; else nothing is added.
  line(base, words, where) -> str         the facts line with those sentences added.

  report  the judge reads what it read before, byte for byte; its row gains `would_echo_line`.
  1       the judge's facts line carries the sentences (only where EAR_BRIDGE_OVER_LINE_FACTS = 1 already tells a facts line).
  0       nothing is built.

The fact is a measurement of the words against the line (a run of whole words, in order); it never decides what the pickup is:
the judge reads it with the principle. No list of phrases. A voice matched to a person is never touched.
"""
from __future__ import annotations

import os
import re

ENV = "EAR_BRIDGE_OVER_LINE_ECHO"

S_PART = "The words heard are part of the line you are speaking now."
PRINCIPLE = ("Words that are part of the line you are speaking, heard in a voice that is not matched to anyone, are your own "
             "sound coming back, not a person: answer OWN.")

# the facts line's own sentences that say the voice IS (or may be) a person: a test pins them to judge_facts / who_addressed
_MATCHED = ("The voice matched the person you are talking with.",
            "The voice matched another person you know, not the person you are talking with.",
            "The voice may be the person you are talking with")


def mode(env=None) -> str:
    """report (default; also any value not understood) | 1 | 0. Read per call."""
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()   # Crissa's own sound coming back: report = the line that would be told, on the judge's row only; 1 = the judge is told (needs EAR_BRIDGE_OVER_LINE_FACTS=1); 0 = off
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "report"


def voice_open(base: str) -> bool:
    """The facts line says nothing that makes the voice a person (absent, matched nobody, too short to tell)."""
    b = str(base or "")
    return not any(s in b for s in _MATCHED)


def _words(text) -> list:
    return re.findall(r"[a-z0-9]+", str(text or "").lower().replace("\u2019", "'").replace("'", ""))


def part_of_line(words: str, where) -> bool:
    """The heard words are a run of whole words, in order, of the line on the air (what was said, then the sentence in or next)."""
    w = _words(words)
    if not w or not isinstance(where, dict):
        return False
    line = _words(where.get("said")) + _words(where.get("next_sentence"))
    n = len(w)
    return any(line[i:i + n] == w for i in range(len(line) - n + 1))


def sentences(base: str, words: str, where) -> list:
    if not voice_open(base):
        return []
    # (the foreman, 12-24, after the judge bench) the principle goes ONLY with the fact: told on its own it made the judge ignore a
    # real "Wait" or "Let me think" said in a voice nobody matched (hold group 39 to 41 of 45 against 45 of 45 without it).
    return [S_PART, PRINCIPLE] if part_of_line(words, where) else []


def line(base: str, words: str, where) -> str:
    b = " ".join(str(base or "").split())
    add = sentences(b, words, where)
    return " ".join(x for x in ([b] if b else []) + add)
