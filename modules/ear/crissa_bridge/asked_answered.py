"""A SHORT REPLY RIGHT AFTER CRISSA'S OWN QUESTION IS THE ANSWER TO IT (build 31, 12-24, job K1;
EAR_BRIDGE_ASKED_ANSWERED = report (default) | 1 | 0).

The owner's try of 12-24 02:26: Crissa ended a reply with "Want me to pull it up on the screen?", he said "Sure." two to three
seconds later, and the bridge skipped it (row `session_skip_short`): a fixed list of listener's words dropped any one-word
in-session turn and never looked at whether Crissa had just asked something. 45 seconds later: "I didn't hear an answer."

What is kept here is a FACT, not a list: "the last line Crissa spoke ended with a question to the listener, N seconds ago".
Every line that leaves the air replaces it (the bridge calls `KEPT.line_ended`); a turn sent to the brain closes it
(`KEPT.answered`). A reading's own text is not a question to the listener; a line that was cut is not a question asked; while a
line is on the air the last line has not ended.

  report  the bridge writes one `asked_answered` row for each turn the old list skips (what WOULD be decided and why); the skip
          stands, nothing else changes.
  1       inside the window the turn is NOT skipped: it goes to the brain as an ordinary turn, with one note that states the
          fact (the question, the seconds). The brain reads the words and judges; nothing here reads them.
  0       nothing is kept, nothing is written: the list decides as before build 31.

The window is the bridge's own wait for an answer (its question wait, 45 s as shipped), read from the caller, never a second
copy; EAR_BRIDGE_ASKED_ANSWERED_S sets another. EAR_BRIDGE_ASKED_ANSWERED_NOTE=0 holds the note back (the turn still goes on).
Pure: no I/O, no clock of its own beyond the default of `line_ended`.
"""
from __future__ import annotations

import os
import re
import threading
import time

ENV = "EAR_BRIDGE_ASKED_ANSWERED"
WINDOW_ENV = "EAR_BRIDGE_ASKED_ANSWERED_S"
NOTE_ENV = "EAR_BRIDGE_ASKED_ANSWERED_NOTE"
DEFAULT_WINDOW_S = 45.0
# a later line end the keeper was not told of (a cut, a line shown as text): more than this after the kept line = not the last line
LATER_LINE_S = 0.25
_CLOSERS = " \t\r\n\"')]\u201d\u2019"

NOTE = (' Your last spoken line ended with a question to the person you are talking with: "%s". The words of this turn were '
        'heard %d second%s after it. Take them as the answer to that question when they fit it.')


def mode(env=None) -> str:
    """report (default; also any value not understood) | 1 | 0. Read per call."""
    e = os.environ if env is None else env
    v = str(e.get(ENV, "report")).strip().lower()   # a short reply right after Crissa's own question: report = a row only, the old skip stands; 1 = it goes to the brain as the answer; 0 = off
    if v in ("1", "on", "true", "yes"):
        return "1"
    if v in ("0", "off", "false", "no"):
        return "0"
    return "report"


def window_s(default: float = DEFAULT_WINDOW_S, env=None) -> float:
    """The seconds after the question in which a reply is its answer: the caller's own wait for an answer (`default`), unless
    EAR_BRIDGE_ASKED_ANSWERED_S names another. A wait of 0 (switched off) falls back to DEFAULT_WINDOW_S."""
    e = os.environ if env is None else env
    try:
        d = float(default)
    except (TypeError, ValueError):
        d = 0.0
    if d <= 0:
        d = DEFAULT_WINDOW_S
    raw = str(e.get(WINDOW_ENV, "")).strip()   # seconds after Crissa's question in which a short reply is its answer; unset = the bridge's own wait for an answer (45 s as shipped)
    if not raw:
        return d
    try:
        v = float(raw)
    except ValueError:
        return d
    return v if v > 0 else d


def note_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(NOTE_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")   # 1 = the answered turn carries one note naming the question and the seconds; 0 = the turn goes on without the note


def ends_with_question(line: str) -> bool:
    """The line's last mark is a question mark (closing quotes and brackets after it do not hide it)."""
    return str(line or "").rstrip(_CLOSERS).endswith("?")


def last_sentence(line: str) -> str:
    """The line's last sentence (the question itself), one line, at most 200 characters."""
    t = " ".join(str(line or "").split()).rstrip(_CLOSERS)
    parts = [p.strip() for p in re.split(r"(?<=[.!?\u2026])\s+", t) if p.strip()]
    return (parts[-1] if parts else t)[-200:]


class Kept:
    """The one fact: how the last line Crissa spoke ended, and when."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._row: dict | None = None

    def reset(self) -> None:
        with self._lock:
            self._row = None

    def line_ended(self, text: str, *, said: bool = True, reading: bool = False, at: float | None = None) -> None:
        """A line left the air. `said` False = it was cut or never aired; `reading` = the text of a reading asked for."""
        at = time.time() if at is None else float(at)
        q = ends_with_question(text)
        row = {"at": at, "question": last_sentence(text) if q else "", "ends_q": bool(q), "said": bool(said),
               "reading": bool(reading), "answered": False}
        with self._lock:
            self._row = row

    def answered(self) -> None:
        """A turn was sent to the brain: whatever was asked has its answer."""
        with self._lock:
            if self._row is not None:
                self._row["answered"] = True

    def fact(self, now: float | None = None, *, speaking: bool = False, line_end: float | None = None) -> dict:
        """{"asked", "age_s", "question", "why"}: asked = the last line ended with a question to the listener that no turn has
        answered. `speaking` = a line is on the air now; `line_end` = the bridge's own clock of the last line end."""
        now = time.time() if now is None else float(now)
        with self._lock:
            r = dict(self._row) if self._row is not None else None
        if r is None:
            return {"asked": False, "age_s": None, "question": "", "why": "no line has ended yet"}
        age = round(max(0.0, now - float(r["at"])), 1)
        out = {"asked": False, "age_s": age, "question": r["question"], "why": ""}
        if speaking:
            out["why"] = "a line is on the air"
        elif line_end is not None and float(line_end) > float(r["at"]) + LATER_LINE_S:
            out["why"] = "a later line ended (cut or shown as text)"
        elif not r["said"]:
            out["why"] = "the last line was cut"
        elif not r["ends_q"]:
            out["why"] = "the last line did not end with a question"
        elif r["reading"]:
            out["why"] = "the last line was a reading's own text"
        elif r["answered"]:
            out["why"] = "the question was answered already"
        else:
            out["asked"] = True
            out["why"] = "the last line ended with a question"
        return out


KEPT = Kept()


def decide(fact, window) -> tuple[str, str]:
    """("answer" | "skip", why) from the kept fact and the clock alone. The reply's words are not an input."""
    f = fact if isinstance(fact, dict) else {}
    if not f.get("asked"):
        return "skip", str(f.get("why") or "no question open")
    age = f.get("age_s")
    try:
        w = float(window)
    except (TypeError, ValueError):
        w = DEFAULT_WINDOW_S
    if age is None or float(age) > w:
        return "skip", "the question is past the window (%s s of %s)" % (age, round(w, 1))
    return "answer", "a question to the listener, %s s ago" % age


def note(fact) -> str:
    """The one note a turn carries in mode 1 ("" when there is no question to name). The brain reads the turn's words."""
    f = fact if isinstance(fact, dict) else {}
    q = " ".join(str(f.get("question") or "").split()).replace('"', "'")
    if not q:
        return ""
    try:
        n = max(1, int(round(float(f.get("age_s") or 0.0))))
    except (TypeError, ValueError):
        n = 1
    return NOTE % (q[:200], n, "" if n == 1 else "s")
