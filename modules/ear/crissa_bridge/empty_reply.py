"""THE EMPTY-REPLY LINE, CAUSE BY CAUSE (build 31, 12-24). Switch CRISSA_EMPTY_REPLY_CURES, default 1; 0 = the old line on every road;
plain = every cure except the one ask that carries new words to the brain (SAY_IT_NOTE): a table-only reply goes straight to its line.

A turn with nothing left to say ended in one stock line, "I heard you, but I have nothing useful to say.", whatever had happened.
The record of one installed Wall (11-08 to 12-24): 46 of 51 logged rows were turns the listener's own next words had already stopped
(the line was built, logged as the reply and thrown away), 4 were tool turns with no words after the tools, 1 was spoken: the brain
worked 14 s and sent no word and no call. This module holds the facts and the lines; the bridge makes the asks. Each cause is cured
where it happens:

  stopped                 the turn was stopped before a word came: nothing is owed, the turn returns '' (no line, nothing collected)
  no_output /             the brain sent no word and no call: the SAME request is asked once more (no new words to the brain);
    thinking_only         silent twice = NO_ANSWER_LINE
  planning_dropped        the planning rule ('I will' / 'I'll' / 'Let me' at a start) took every sentence. Before a tool call such a
                          sentence is a lead-in and stays dropped; the words written AFTER the last tool round, with no call after
                          them, are the answer and are spoken (after the job hold has had its own asks)
  written_form            the reply was only a table or a code block, so the display clean removed all of it: the brain is handed its
                          reply and asked once for the same answer as spoken sentences (SAY_IT_NOTE); else WRITTEN_LINE names it
  no_words_after_tools    tools ran and no words followed, also after the job hold's asks: AFTER_WORK_LINE
Anything else (a reading that was not found with its own switch off, a whole planning-shaped reply with EAR_BRIDGE_NEVER_EMPTIED off)
keeps the old line. No list of words decides anything here: the tests are emptiness, a tool that ran, and table or code syntax.
"""
from __future__ import annotations

import os
import re

SWITCH_ENV = "CRISSA_EMPTY_REPLY_CURES"
OLD_LINE = "I heard you, but I have nothing useful to say."
NO_ANSWER_LINE = "I did not get an answer out that time. Please ask me again."
AFTER_WORK_LINE = "I did the steps for that, but no answer came out. Ask me what I found."
WRITTEN_LINE = "My answer came out as %s, which I cannot say aloud. Ask me to say it in a sentence."
# read by the BRAIN (one ask, only after a reply the display clean emptied): facts and what to do
SAY_IT_NOTE = ("This turn is spoken aloud. Your answer above is written as a table or as code, which cannot be said aloud. "
               "Give the same answer now as one to three plain spoken sentences.")

_THINK_BLOCK = re.compile(r"<think>[\s\S]*?</think>", re.I)
_THINK_OPEN = re.compile(r"<think>[\s\S]*$", re.I)
_TABLE_ROW = re.compile(r"^\s*\|.*\|", re.M)


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "1")).strip().lower() not in ("0", "false", "no", "off")


def say_it_on(env=None) -> bool:
    """May the brain be asked to say a written reply in sentences (SAY_IT_NOTE)? Not with the switch at `plain` (or off)."""
    e = os.environ if env is None else env
    return on(e) and str(e.get(SWITCH_ENV, "1")).strip().lower() != "plain"


def words(text: str) -> str:
    """The reply without its think blocks (a block never closed runs to the end), on one line."""
    t = _THINK_OPEN.sub(" ", _THINK_BLOCK.sub(" ", str(text or "")))
    return re.sub(r"\s+", " ", re.sub(r"</?think>", " ", t, flags=re.I)).strip()


def no_words(text: str) -> bool:
    """True when the reply holds no letter and no digit outside a think block: nothing a voice could say."""
    return not any(ch.isalnum() for ch in words(text))


def written_kind(text: str) -> str:
    """What a reply the display clean emptied was, by its syntax: 'code' (a fenced block), 'a table' (rows between bars), else 'marks'."""
    t = str(text or "")
    if "```" in t:
        return "code"
    if _TABLE_ROW.search(t):
        return "a table"
    return "marks"


def after_tool_words(before_plan: str, *, last_round, after_tool: bool) -> str:
    """The words the brain wrote after the last tool of this turn, '' when there are none. last_round = the final ask of the bridge's
    own tool rounds (ended with no call); after_tool = the reply was already cut at a gateway's last tool event, so all of it is after
    the tool. A sentence BEFORE a call is a lead-in and is never returned."""
    if after_tool:
        return words(before_plan)
    return words(last_round) if last_round else ""


def end(cause: str, *, stopped: bool, asked_again: bool, written: str, tools: bool, tail: str) -> tuple[str, str, str]:
    """What a turn with nothing left says, from its facts: (line, cause, how). cause = the bridge's first reading of it
    (empty_reply_cause); stopped = the turn's stop is set; asked_again = the same request was already asked a second time; written =
    written_kind of a reply the display clean emptied ('' = none); tools = a tool ran this turn; tail = the cleaned words after the
    last tool. how = 'old_line' means this module changed nothing."""
    if stopped:
        return "", "stopped", "nothing_owed"
    if tail and not no_words(tail):
        return tail, cause, "after_tool_words"
    if written:
        return WRITTEN_LINE % written, "written_form", "written_line"
    if cause in ("reading_not_found", "callout_trim"):
        return OLD_LINE, cause, "old_line"
    if tools:
        return AFTER_WORK_LINE, "no_words_after_tools", "after_work_line"
    if cause in ("no_output", "thinking_only") and asked_again:
        return NO_ANSWER_LINE, cause, "no_answer_line"
    return OLD_LINE, cause, "old_line"
