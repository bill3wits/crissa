"""A reply that repeats itself is cut at its first copy (2026-12-03: asked 'do you know what your lightboard skill is?' her brain wrote
'Hey, let me look that up for you.' 343 times, 11,666 characters, no tool call; the reading path spoke it in 747-character pieces
until he said stop. Only the reply's token budget stood in the way).

While her reply streams, its finished sentences are compared. When the same block of one to three sentences (at least MIN_CHARS
letters) comes COPIES times in a row, the stream is ended and the reply keeps its text up to the end of the block's FIRST copy.
A sentence said twice is never cut (COPIES is at least 3). Kill / arm: EAR_BRIDGE_RUNAWAY_GUARD (default off, built dark);
EAR_BRIDGE_RUNAWAY_COPIES (default 3).

A TOOL CALL WRITTEN AS TEXT in brackets ('[Tool: recall: "light board"]', '[call_tool recall {...}]', '[tool_result recall]')
ends the stream the same way, at the start of that line (measured 12-03 on her brain, the 03:40 turn under the house chat
template: three of 30 replies wrote such lines over and over with the query changing a little each time, which no copy
count catches, and one wrote a made-up tool round and its 'result'). tool_markup.py catches only the <tool_call> form.

THE TURN IS FINISHED (foreman 02, 12-03): after a cut the bridge asks ONCE more for the same turn, the kept text as her
words and NOTE (or NOTE_LEAD when the kept text is only a promise to look something up) as the next ask; if that ask runs
away too, or comes back empty or fails, she says GIVE_UP and the turn ends. Kill the retry: EAR_BRIDGE_RUNAWAY_RETRY=0
(the cut alone, as before)."""
from __future__ import annotations

import os
import re

_SENT = re.compile(r"[^.!?\n]*?[A-Za-z0-9][^.!?\n]*?(?:[.!?]+[\"')\]]*|\n)")
MIN_CHARS = 12
MAX_BLOCK = 3


_WRITTEN_TOOL = re.compile(r"(?im)^[ \t]*\[\s*(?:tool\s*:|(?:call[ _]tool|tool[ _](?:call|result|use)|function[ _]call)\b)")
_LOOK = re.compile(r"\b(?:let me|i'll|i will|i'm going to|gonna)\b[^.!?]*\b(?:look|check|pull|find|search|recall|see)\b", re.I)
NOTE = ("Your answer just now began to repeat itself and was cut off. Answer the same question again, once, without "
        "repeating any sentence. If you need a tool, call it now; do not write a tool call as text.")
NOTE_LEAD = ("You said you would look that up but called no tool. Call the tool now, or if no tool can answer it, answer "
             "in plain words in one or two sentences. Do not repeat that line and do not write a tool call as text.")
GIVE_UP = "Sorry, I couldn't get that answer just now."


def on() -> bool:
    return os.environ.get("EAR_BRIDGE_RUNAWAY_GUARD", "0").strip().lower() in ("1", "on", "true", "yes")


def retry_on() -> bool:
    return os.environ.get("EAR_BRIDGE_RUNAWAY_RETRY", "1").strip().lower() not in ("0", "off", "false", "no")


def copies() -> int:
    try:
        return max(3, int(os.environ.get("EAR_BRIDGE_RUNAWAY_COPIES", "3")))
    except ValueError:
        return 3


def _key(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", s.lower()))


def _sentences(text: str) -> list[tuple[str, int]]:
    """(key, end offset) of each finished sentence."""
    out = []
    for m in _SENT.finditer(text or ""):
        k = _key(m.group(0))
        if k:
            out.append((k, m.end()))
    return out


def cut_at(text: str, n_copies: int | None = None) -> int | None:
    """The offset to cut `text` at when it ends in a run of repeated blocks, else None."""
    c = n_copies or copies()
    s = _sentences(text)
    for n in range(1, MAX_BLOCK + 1):
        if len(s) < n * c:
            continue
        block = [k for k, _ in s[-n:]]
        if sum(len(k) for k in block) < MIN_CHARS:
            continue
        reps, i = 1, len(s) - n
        while i - n >= 0 and [k for k, _ in s[i - n:i]] == block:
            reps += 1
            i -= n
        if reps >= c:
            return s[i + n - 1][1]                  # the end of the run's first copy
    return None


def written_tool_at(text: str) -> int | None:
    """The offset of the first line that is a tool call written as bracketed text, else None."""
    m = _WRITTEN_TOOL.search(text or "")
    return m.start() if m else None


def check(text: str) -> tuple[int, str] | None:
    """(offset to cut at, why) for a reply that runs away: 'repeat' or 'written_tool'; None when it does not."""
    c = cut_at(text)
    w = written_tool_at(text)
    if w is not None and (c is None or w < c):
        return w, "written_tool"
    return (c, "repeat") if c is not None else None


def lead_in_only(kept: str) -> bool:
    """Is the kept text no more than a promise to look something up ('Hey, let me look that up for you.')?"""
    k = (kept or "").strip()
    return bool(k) and len(k) <= 160 and bool(_LOOK.search(k)) and len(_sentences(k)) <= 2


_OPEN_BRACKET_LINE = re.compile(r"(?:^|\n)[ \t]*\[[^\]\n]{0,40}$")


def speakable_prefix(text: str) -> str:
    """While the guard is on, a line that has opened a bracket and not closed it ('[T', '[Tool: rec') is held back from her
    voice until it is known not to be a tool call written as text (its ']' comes, or the line passes 40 characters)."""
    m = _OPEN_BRACKET_LINE.search(text or "")
    return text[:m.start()] if m else text
