"""speech_wins_work: under Priority SPEECH his words win over work in hand, with no line; the one exception is the showing step
(build 30, Priority stage 1 job 4, 2026-12-23).

His words (12-23): "Any tool call should be interrupted if on Speech over Tasks ... For Speech over Tasks AND if running an
explicitly requested tool for the demo, she can use the one sec script we use for Tasks priority."

EAR_BRIDGE_SPEECH_WINS_WORK = report (the shipped default) | 1 | 0. It ACTS only with EAR_BRIDGE_PRIORITY_LINE=1 and Priority
speech; in every other setting today's road runs, byte for byte (plus, in report, the row `speech_wins_work`).
In the WORKING case only (a round open, the lead-in said, nothing on the air, his words by session_follow_ok, not a listener's
word), for words that are neither the name nor a stop word (those cut at once, as today, in every case):
  1. THE SHOWING STEP, a FACT (never a word test, never a judgement): the open round's call is the display tool, or a template
     was written in this turn. Then the Tasks line LINE_NEARLY is said ONCE, at once, and job 1's listening wait and endings run.
  2. Otherwise, with EAR_BRIDGE_WORDS_OVER_WORK=1, the "to me?" verdict first; a NOT keeps the work.
  3. Otherwise the work is cut (abort_mouth("speech_wins_work"): job 3 marks it on the to-do) and his words are dispatched at once.
Row `speech_wins_work`: {mode, would ("cut" | "line: showing" | "keep: not to me" | in report "ask first: to me?"), fact ("display" | "fill written" | ""), rounds, text[:80]}.
"""
from __future__ import annotations

import os

SWITCH = "EAR_BRIDGE_SPEECH_WINS_WORK"
ASK_FIRST = "ask first: to me?"   # a report row's `would` when words-over-work is 1: the verdict would be asked before the cut (never asked in report)
SHOWING_TOOL = "display"          # the one tool name that puts work on the screen (display_call's `name == "display"`)


def mode(env=None) -> str:
    """'report' (default; anything unknown) | '1' | '0'."""
    env = os.environ if env is None else env
    v = str(env.get(SWITCH, "report")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    if v in ("0", "false", "no", "off"):
        return "0"
    return "report"


def fact(names, fill_written: bool) -> str:
    """The showing step's fact: 'display' | 'fill written' | '' (a fact of the desk, never of his words)."""
    if SHOWING_TOOL in tuple(names or ()):
        return "display"
    if fill_written:
        return "fill written"
    return ""


def would(fact_: str, verdict: str = "") -> str:
    if fact_:
        return "line: showing"
    return "keep: not to me" if verdict == "NOT" else "cut"


def row(*, mode_: str, would_: str, fact_: str, rounds: int, text: str) -> dict:
    return {"event": "speech_wins_work", "mode": mode_, "would": would_, "fact": fact_, "rounds": int(rounds),
            "text": str(text)[:80]}
