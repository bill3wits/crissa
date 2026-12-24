"""need_now: the brain's one-word verdict on his reply to the Priority line (build 30, Priority stage 1 job 2, 2026-12-23).

After the line (job 1's or job 4's) the listening wait hears his reply. Words that are a name or a stop word are today's cut and
never reach this file. Any other reply is asked of the brain, one word:
  YES     the reply asks for attention now      -> the work is cut now; the held words plus this reply are the turn, in order said
  NO      finish the work first / nothing needed -> the reply is not held, nothing more is said, the work goes on
  UNSURE  anything else (the brain's MORE for a reply that asks for something, no answer, an error, a timeout, any other word)
          -> job 1's ending: the reply is added to the held words

EAR_BRIDGE_PRIORITY_LINE_VERDICT = report (the shipped default) | 1 | 0
  0       no ask; job 1's ending.
  report  job 1's ending, and the `priority_line_verdict` row. A report makes NO brain call during a turn (foreman 12-23: a row, not
          a call): the row's verdict reads "not asked". REPORT_ASKS = True makes a report ask and log the verdict (acting as job 1).
  1       the verdict acts as above.
Only with EAR_BRIDGE_PRIORITY_LINE=1, only in the listening wait (never while a line is on the air). Pure: no port, no brain here."""
from __future__ import annotations

import os

SWITCH = "EAR_BRIDGE_PRIORITY_LINE_VERDICT"
REPORT_ASKS = False

# 12-23 (the foreman, after the matrix on the brain: share TOOLS/NEED-NOW-MATRIX-B30-20261223): the first wording answered NO to a new
# request ('What's the weather in Denver?', 'Also add the rent roll to that.') in 5 of 48 cells, and a NO drops his words. NO is now
# only a reply that asks for nothing; a reply that asks for something gets its own word, MORE, which parse() reads as UNSURE = queued.
SYSTEM = ("You are in the middle of a piece of work. You said one short line to the person and they replied. "
          "Answer with one word. YES when the reply asks for your attention now. NO when the reply only tells you to carry on, "
          "to finish first, or that nothing is needed, and asks for nothing. MORE when the reply asks for something or adds to "
          "the work. UNSURE for anything else, such as words meant for someone else.")


def mode(env=None) -> str:
    """'report' (default; anything unknown) | '1' | '0'."""
    env = os.environ if env is None else env
    v = str(env.get(SWITCH, "report")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    if v in ("0", "false", "no", "off"):
        return "0"
    return "report"


def messages(line: str, reply: str) -> list:
    """The ask: the line that was said and the person's words (quoted as they are)."""
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": 'You said: "%s"\nThe person replied: "%s"' % (str(line or ""), str(reply or ""))}]


def parse(text) -> str:
    """YES | NO | UNSURE. The whole answer must be the one word (a full stop or spaces around it are fine); anything else is UNSURE."""
    w = str(text or "").strip().strip(".!").strip().upper()
    return w if w in ("YES", "NO") else "UNSURE"


def verdict(ask, line: str, reply: str) -> str:
    """Ask through `ask(messages) -> str | None`; no answer, an error or a timeout is UNSURE."""
    try:
        return parse(ask(messages(line, reply)))
    except Exception:  # noqa: BLE001 - UNSURE
        return "UNSURE"
