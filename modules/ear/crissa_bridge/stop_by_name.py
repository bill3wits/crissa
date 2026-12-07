"""Her name over her answer stops her (fault (kk), his live test 2026-12-05 13:18; his words: "she isn't parsing a stop
command in sentence form" / "Okay Crissa that's good does not translate?").

Over her Genesis reading he said "Hi, that's good, Chris. Thank you." The ear wrote her name "Chris" in the middle of
the sentence, so neither the wake nor the barge match saw it; the line went to her model as said over her answer
(over_line.py) and the model said IGNORE: she read on for 28 s.

THE RULING (the foreman, 12-05): a line said over her answer that carries HER NAME is never IGNORE. It is
STOP by rule, before the model is asked:
  - her name + only a closing ("that's good", "thank you", "okay", "stop", "you can stop", ...): she stops, nothing is
    asked and nothing is said ("closing");
  - her name + a new request ("Crissa, stop, read Psalm 23 instead"): she stops and the request goes through.
Without her name nothing changes: the listed words and her model decide as before (his rule, 11-23: only her name or a
listed word cuts her).

Her name = the wake's own over-her-line set (wake.CRISSA_HEARD + wake.BARGE_EXTRA: Chris, Christa, Krista, Kris, ...),
anywhere in the line, as a whole word. "Christmas" (BARGE_FORM_ONLY) and "Prison" (HEY_ONLY) are never her inside a
sentence and stay out. Read only while she is on the air (the callers are the over-line ask and the name-interrupt).

Switch EAR_BRIDGE_STOP_BY_NAME: 1 = this rule; anything else (the default) = before it, byte for byte. Read per call.
"""
from __future__ import annotations

import os
import re

from .wake import BARGE_EXTRA, CRISSA_HEARD, _FILLER, _STOPS

BY_CLOSING = "her name + a closing (rule)"
BY_REQUEST = "her name + a request (rule)"


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("EAR_BRIDGE_STOP_BY_NAME", "0")).strip().lower() in ("1", "true", "on", "yes")


_NAMES = re.compile(r"(?i)\b(?:%s)\b" % "|".join(re.escape(a) for a in sorted(CRISSA_HEARD + BARGE_EXTRA, key=len,
                                                                                     reverse=True)))

# A closing: thanks, praise, an okay, "that's enough", "you can stop". Spoken to end what she is doing, not to ask.
_CLOSING = re.compile(r"(?i)\b(?:"
                      r"that(?:'?s| is| was)\s+(?:all\s+)?(?:really\s+|very\s+|so\s+|pretty\s+)?"
                      r"(?:good|great|fine|enough|perfect|plenty|lovely|nice|wonderful|awesome|excellent|it|all|"
                      r"all\s+i\s+needed|all\s+i\s+need|what\s+i\s+needed)|"
                      r"that(?:'ll| will)\s+(?:do|be\s+all)|"
                      r"thank\s+(?:you|ya)(?:\s+(?:very|so)\s+much)?|thanks(?:\s+a\s+lot|\s+so\s+much)?|"
                      r"(?:i\s+)?appreciate\s+it|much\s+appreciated|cheers|"
                      r"you\s+can\s+stop(?:\s+(?:now|there|reading|talking|here))?|"
                      r"stop\s+(?:there|here|reading|now)|"
                      r"(?:good|great|nice|nicely)\s+(?:job|work|done)|well\s+done|got\s+it|all\s+good|"
                      r"good|great|perfect|fine|nice|cool|awesome|lovely|wonderful|excellent|enough|"
                      r"yes|yeah|yep|sure|hi|hello|yo"
                      r")\b")


def _letters(t: str) -> str:
    return re.sub(r"[^A-Za-z0-9']+", "", t)


def closing_only(text: str) -> bool:
    """Only a closing, a stop or a hold and filler (her name already taken out)."""
    t = _NAMES.sub(" ", text or "")
    if not _letters(t):
        return False
    rest = _FILLER.sub(" ", _STOPS.sub(" ", _CLOSING.sub(" ", t)))
    return not _letters(rest)


def named(text: str) -> bool:
    return bool(_NAMES.search(text or ""))


def rule(user: str, env=None) -> dict | None:
    """{"action": "STOP", "say": "", "by", "closing", "request"} when the switch is on and the line carries her name,
    else None (today's road)."""
    if not on(env) or not named(user):
        return None
    keep = []
    for clause in re.split(r"[,.;:!?…]+", user or ""):
        c = " ".join(_NAMES.sub(" ", clause).split())
        if c and not closing_only(c):
            keep.append(c)
    request = ", ".join(keep)
    return {"action": "STOP", "say": "", "by": BY_REQUEST if request else BY_CLOSING, "closing": not request,
            "request": request}


def residual_closing(residual: str, env=None) -> bool:
    """The words after her name in a name-interrupt ("Okay Crissa that's good" -> "that's good") are only a closing."""
    return on(env) and closing_only(residual)
