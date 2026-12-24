"""(b30 12-17) READ FROM HERE: the letter sheet's 'Read from here' button (lib/crissa_doc_follow.read_request, the player's
/v1/doc-read) sends her a typed turn 'Read from here: "<the paragraph's first words>" (the page on screen: <title>)'.
Before: the turn went to her brain like any other and she read the shown document from its top. Now the bridge reads the
document on the Wall FROM THAT SPOT itself (the read-from-shown road; no brain ask): the quoted words are found in the shown
text (case, spacing and punctuation free) and the reading starts at the line that holds them. Not on the Wall, or the
words not found: today's road. EAR_BRIDGE_READ_FROM_HERE, default 1 (0 = today)."""
from __future__ import annotations

import os
import re

PREFIX = re.compile(r'^\s*read from here:\s*["“](?P<words>[^"”]{1,400})["”]', re.I)


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_READ_FROM_HERE", "1")).strip().lower() not in ("0", "off", "false", "no", "")


def stops_on(env=None) -> bool:
    """(b30 12-18, his 09:59 'Maybe it should cue her to stop and start from new spot') READ FROM HERE IS A COMMAND: a click
    while she speaks or reads stops her at once (the stop a spoken 'stop' makes), then the reading starts at that spot by this
    module's road (no brain ask). Before: the typed road answered 409 'She is answering' and the click was lost, unlogged.
    EAR_BRIDGE_READ_HERE_STOPS, default 1 (0 = the 409 as before, now logged)."""
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_READ_HERE_STOPS", "1")).strip().lower() not in ("0", "off", "false", "no", "")


FREE_WAIT_S = 8.0       # how long a stopped turn may take to end before the click is refused (logged) as busy


def words(text: str) -> str:
    """The quoted words of a 'Read from here:' turn ('' when the turn is not one)."""
    m = PREFIX.match(str(text or ""))
    return " ".join(m.group("words").split()) if m else ""


def locate(doc: str, quoted: str) -> int | None:
    """Where the reading starts: the start of the line holding the quoted words (None when they are not in doc)."""
    toks = re.findall(r"[^\W_]+", quoted or "")
    if not toks or not doc:
        return None
    pat = re.compile(r"(?<![^\W_])" + r"[\W_]+".join(re.escape(t) for t in toks) + r"(?![^\W_])", re.I)
    m = pat.search(doc)
    if m is None:
        return None
    line = doc.rfind("\n", 0, m.start()) + 1
    if not re.search(r"[^\W_]", doc[line:m.start()]):
        return line
    s = m.start()
    while s > line and doc[s - 1] in "\"'\u201c\u2018([":
        s -= 1                                    # mid-line: from its opening quote or bracket
    return s
