"""b31 S74 (CRISSA_FIX_ROWS_FIX_LINE, 0 | 1, code default 0): the checker's FIX LINE of a held row reaches the row-fix ask.

The checker writes, for every hold, a reason (what is wrong: `says`, `where`) and a fix line (what would put it right). The row-fix ask
(job_chain.fix_rows_ask) printed only the reason; the fix line stayed in the record (last_fixes) and went to the User's status sentence. A held row
whose reason alone gave the brain nothing to act on (a Not stated row that 'names nothing') came back unchanged in 3 of 3 fix rounds.

At 1 the checker keeps each fix line on its own reason (key `fix`; the pairing is made where the line is written, never guessed from the words)
and the row's block in the ask carries it under the reason, once, with its label LABEL. WHICH hold kinds show their line is data: SHOWN, one flag per
kind, a kind nobody decided is NOT shown. A line is shown only when it states facts and what would prove the row (class a); a line that tells
the brain which ANSWER to give or keep (class b) stays out until it is reworded. AUDIT holds the class of every kind and the reason."""
from __future__ import annotations

import os

SWITCH = "CRISSA_FIX_ROWS_FIX_LINE"
LABEL = "To put it right:"

# kind (the reason's own `kind`) -> shown in the row-fix ask at 1. Class a = states facts and what would prove the row; class b = names the answer
# to give or keep, or is addressed to something other than the row (a typed field, a tool, the whole list). Default for a kind not listed: not shown.
# The kinds whose shown line is the `ask_fix` of the reason (fix_line_facts), never the old `fix`: a record that has no `ask_fix` shows nothing.
REWORDED = ("PERIOD JOIN VERDICT CONTRADICTION", "PERIOD JOIN CHECK MISSING", "PERIOD JOIN COUNT MISMATCH", "PERIOD JOIN FIGURE MISMATCH",
            "PERIOD JOIN WRONG COUNT", "PERIOD JOIN MISSING", "LIMIT VERDICT CONTRADICTION", "STRUCK CLAUSE CANNOT MEET",
            "STRUCK CLAUSE UNREPORTED CHANGE", "STANDARD MET BY NUMBER", "CHANGE CELL NOT TRACED", "DATE NOT TRACED")

SHOWN = {
    "MISQUOTE": True,
    "QUOTE NOT AT THE CITED CLAUSE": True,
    "QUOTE OF TEXT NOT READ": True,
    "NO QUOTE": True,
    "QUOTE NOT IN FORCE": True,
    "NOT PROVED SILENT": True,
    "ABSENCE CLAIM": True,
    "COPIED": True,
    # a (facts + what proves) but written for the calculator / the tool loop: the row-fix ask has no tool; reword first. NOT TRACED, MISMATCH and
    # OCR ONLY stay hidden in S78: one kind carries eight forms of line (a clause reference, a starred figure, a rounder figure, an unmarked figure,
    # a figure in text, a mismatch with its cascade ...), the reason keeps no mark of which form it is, and most of the 440 stored ones are the
    # refill lists of a talk turn.
    "NOT TRACED": False,
    "MISMATCH": False,
    "OCR ONLY": False,
    # S78: these kinds were b (or tool talk); each now has a second line in the fact form (fix_line_facts), kept on the reason as `ask_fix`
    "DATE NOT TRACED": True,
    "STANDARD MET BY NUMBER": True,
    "CHANGE CELL NOT TRACED": True,
    # S78 ruling: the row never enters the row-fix ask and its line asks the brain nothing; its reworded text stays in fix_line_facts
    "LIMIT CONTRADICTED": False,
    "CLAUSE COLUMN": False,
    "QUOTATION PROOF NOT RUN": False,
    "PERIOD JOIN VERDICT CONTRADICTION": True,
    "PERIOD JOIN CHECK MISSING": True,
    "PERIOD JOIN COUNT MISMATCH": True,
    "PERIOD JOIN FIGURE MISMATCH": True,
    "PERIOD JOIN WRONG COUNT": True,
    "PERIOD JOIN MISSING": True,
    "LIMIT VERDICT CONTRADICTION": True,
    "STRUCK CLAUSE CANNOT MEET": True,
    "STRUCK CLAUSE UNREPORTED CHANGE": True,
    "LIMIT DIRECTION SECOND CHECK FAILED": False,
    "LIMIT DIRECTION SECOND CHECK MISSING": False,
    "LIMIT DIRECTION SECOND CHECK INVALID": False,
    "LIMIT DIRECTION MISMATCH VS INDEPENDENT": False,
    "PLACEHOLDER left": False,
    "TOTAL": False,
    "CHECK NOT MADE": False,
}


def mode(env=None) -> str:
    e = os.environ if env is None else env
    return "1" if str(e.get(SWITCH, "0")).strip().lower() in ("1", "true", "yes", "on") else "0"


def shown(kind) -> bool:
    return SHOWN.get(str(kind or ""), False) is True


class PairedFixes(list):
    """The checker's list of fix lines. Where a hold is registered (`seen(msg)`) and its fix line is appended next, the line is kept on that hold's
    reason as `fix` (only when `on`): the pairing is made where the line is written. To everything that reads it, a plain list."""

    def __init__(self, why: dict, on: bool = False):
        super().__init__()
        self._why = why
        self._on = bool(on)
        self._last = None

    def seen(self, msg) -> None:
        self._last = msg

    def append(self, line, ask=None) -> None:
        """`ask` (S78) is the same hold's line in the fact form (fix_line_facts); it is kept as `ask_fix` beside the old line, which stays."""
        super().append(line)
        if self._on and self._last is not None and isinstance(self._why.get(self._last), dict) and "fix" not in self._why[self._last]:
            self._why[self._last]["fix"] = str(line)
            if ask:
                self._why[self._last]["ask_fix"] = str(ask)
        self._last = None


# The tails a fix line carries for the whole-template fill. ONE source: the places that write a fix line (review_call, not_stated_proof,
# absence_claims) put AGAIN_TAIL at the end of the line they compose, review_call.row_fix_words turns AGAIN_OLD into AGAIN_NEW, and line_text
# cuts exactly these.
AGAIN_OLD = ("fill_template again under a new name", "fill again under a new name")
AGAIN_NEW = ("fill_template for this template again (only the rows named here are rewritten; every other row is kept as it is)",
             "ask for this template to be filled again (only the rows named here are rewritten; every other row is kept as it is)")
AGAIN_HEAD = "; then fill again"
AGAIN_TAIL = AGAIN_HEAD + " under a new name"


def line_text(fix: str) -> str:
    """The fix line as the checker wrote it, without the tail that sends a caller back to fill the whole template again (the row-fix ask is that
    fill)."""
    out = str(fix or "").strip()
    for t in [AGAIN_TAIL] + ["; then " + x for x in AGAIN_OLD + AGAIN_NEW]:
        if out.endswith(t):
            out = out[: -len(t)]
    return out.strip()


def ask_line(reason: dict) -> str:
    """The row block's fix line ('' when the record has none or the kind is not marked shown); the caller checks the switch."""
    if not isinstance(reason, dict) or not shown(reason.get("kind")):
        return ""
    text = line_text(reason.get("ask_fix") if str(reason.get("kind")) in REWORDED else reason.get("fix"))
    return ("  %s %s" % (LABEL, text)) if text else ""
