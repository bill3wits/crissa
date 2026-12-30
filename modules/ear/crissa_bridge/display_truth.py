"""THE DISPLAY TELLS THE TRUTH (build 31, 12-27; switch CRISSA_DISPLAY_TRUTH; share DESIGN-20261227-display-carries-the-skeleton.md, F1-F3).

The 10:20 moment of 12-27: a fetched page whose readable text was only its own title went up as a one-line "document", the brain
was told "shown and being read aloud ... say one short line, then stop" (no reading was ever decided), the bridge took its own
re-ask note for the User's words, and nothing in the brain's history said what the sheet held. Four code facts, no new sentence:

  F1  own_note()        a note the bridge itself puts in the conversation (a re-ask, a continue note, a repair note) is a str
                        subclass: the MARKER is the type, never the text. A rule that reads "what he asked" skips it.
  F2  title_only()      a fetched page with no text but its own <title> is "no text": nothing is shown, the result says so.
  F3  plain_shown_line  a kit-shown text the bridge will NOT read aloud is told to the brain as a fact (shown: title (document,
                        N lines)), never as "being read aloud"; shown_record() puts a web_read show in the turn's history.
  title               the page title of a skill answer's rest has no "her".

CRISSA_DISPLAY_TRUTH: 0 = today, byte for byte; plain (shipped) = F1, F2 (today's own "no text" line) and the title act, F3 (the unread
text's line and the web_read show's history line) is only LOGGED as what it would be; 1 = F3 acts too (after six rehearsals).
F3 at 1 changes only the false words "and being read aloud" of SHOW_LINE; its guard sentence ("Do not fetch or show anything else in
this turn. Say one short line, then stop. ...") stays word for word. A road whose own switch EAR_BRIDGE_SHORT_READ_SAID is 0 is left alone.
No list of words decides anything here: the tests are a type, an empty text, and what the bridge did.
"""
from __future__ import annotations

import os
import re

SWITCH_ENV = "CRISSA_DISPLAY_TRUTH"
SKILLS_TITLE = "From Crissa's skills"
OLD_SKILLS_TITLE = "From her skills"
PLAIN_LINE = "shown: %s (document, %d lines)"
READ_PROMISE = "shown and being read aloud"          # the start of own_tools.SHOW_LINE
FALSE_WORDS = "shown and being read aloud:"
TRUE_WORDS = "shown:"


class OwnNote(str):
    """A message the bridge wrote itself. It is a str in every way (json, ==, concatenation); only its type says whose it is."""
    __slots__ = ()


def mode(env=None) -> str:
    """0 | plain | 1. Only the exact value "1" turns F3 on; "0" / off / false / no = 0; anything else (empty, "on", "2", unknown) = plain."""
    e = os.environ if env is None else env
    v = str(e.get(SWITCH_ENV, "plain")).strip().lower()
    if v in ("0", "off", "false", "no"):
        return "0"
    return "1" if v == "1" else "plain"


def value_unknown(env=None) -> str:
    """The switch's value when it is set but not one the switch knows (it is read as plain); '' when understood or unset."""
    e = os.environ if env is None else env
    v = str(e.get(SWITCH_ENV, "plain")).strip().lower()
    return "" if v in ("0", "off", "false", "no", "1", "plain") else v[:40]


def on(env=None) -> bool:
    """F1, F2 and the title act (plain and 1)."""
    return mode(env) != "0"


def f3_acts(env=None) -> bool:
    """F3 acts (value 1 only; plain only logs)."""
    return mode(env) == "1"


def own_note(text) -> str:
    """The text as the bridge's own. Always marked (a type changes nothing the brain sees); readers honour it only when on()."""
    return OwnNote(str(text or ""))


def is_own(content) -> bool:
    return isinstance(content, OwnNote)


def skip_as_his_ask(content) -> bool:
    """True when this user-role message is the bridge's own note and must not be read as the User's ask (switch on)."""
    return on() and is_own(content)


def skills_title() -> str:
    return SKILLS_TITLE if on() else OLD_SKILLS_TITLE


def _words(t) -> list:
    return re.findall(r"[a-z0-9]+", str(t or "").lower())


def _inside(words: list, title: list) -> bool:
    """`words` is a run of the title's own words, in order (a heading, or the title with its site-name suffix cut)."""
    n = len(words)
    return n > 0 and any(title[i:i + n] == words for i in range(len(title) - n + 1))


def title_only(got: str, page_title: str) -> bool:
    """The fetched text holds nothing but the page's own title: every line is empty or a run of the title's own WORDS in order
    (the title, the same words as a heading, the title with a site-name suffix cut). Whole words are compared, never letters inside
    a word ("OK" is not inside "Booking"); no word list."""
    t = _words(page_title)
    for ln in str(got or "").splitlines():
        w = _words(ln)
        if w and not _inside(w, t):
            return False
    return True


def unread_line(old: str) -> str:
    """The unread text's tool line at F3 = 1: only the false words go; the guard sentence stays word for word."""
    return str(old).replace(FALSE_WORDS, TRUE_WORDS, 1)


def plain_shown_line(title: str, text: str) -> str:
    return PLAIN_LINE % (title, len(str(text or "").splitlines()))


def shown_record(c: dict) -> str:
    """The turn-history line of a web_read show (the display tool's own shape), or '' when this call showed nothing."""
    d = c.get("shown_doc")
    if not isinstance(d, dict):
        return ""
    return plain_shown_line(str(d.get("title") or ""), str(d.get("text") or ""))
