"""A question about her OWN tools or abilities is answered from her live tool table, not from recall (foreman 02,
2026-12-03; built DARK, his word decides on).

WHY: 12-02 12:41 'What are your tools?'. Her system text says 'for ANY question about yourself, call recall FIRST', so
she called recall with every tool name as the query; it returned the README's knowledge-sources part, which holds no tool
list, and she read a 1,092-character paraphrase of it aloud. 12-03 03:40 'do you know what your lightboard skill is?'
promised a look-up and looped. The tools she has on a turn are in that turn's own schema: that table is the answer.

ON a turn whose words ask what her tools / skills / abilities are, or whether she has a named tool or skill, the system
text gets NOTE: the tools offered THIS turn, one gloss each (own_tools.TOOL_GLOSS, else the schema's own description), and
'answer from this list, do not call recall for it'. A follow-up about a thing ('what can you do with it', 'what can you
do about the lights') is not such a question and reaches her as before (recall may answer it).

Switch: CRISSA_SELF_TOOLS_ANSWER (unset means on). Set it to 0 for a build-23 turn, byte for byte."""
from __future__ import annotations

import os
import re

_NOUN = r"(?:tools?|skills?|abilit(?:y|ies)|capabilit(?:y|ies)|functions|features|powers)"
ASKS = re.compile(
    r"\bwhat(?:\s+are|'re|\s+r)\s+(?:your|ur)\s+" + _NOUN + r"\b"                         # what are your tools
    r"|\bwhat\s+(?:kinds?\s+of\s+)?" + _NOUN + r"\s+(?:do|have|did)\s+you\b"               # what tools do you have
    r"|\bwhich\s+" + _NOUN + r"\s+(?:do|have|can)\s+you\b"
    r"|\b(?:list|name|tell\s+me(?:\s+about)?)\s+(?:all\s+)?(?:of\s+)?your\s+" + _NOUN + r"\b"
    r"|\bwhat\s+(?:all\s+)?can\s+you\s+do\b(?!\s+(?:with|about|for|to|on|in|when|if)\b)"   # not 'what can you do with it'
    r"|\bwhat\s+are\s+you\s+(?:able|capable)\b(?!\s+(?:of\s+)?(?:doing\s+)?(?:with|about|for)\b)"
    r"|\bdo\s+you\s+have\s+(?:a|an|any)\s+[\w' -]{0,30}?" + _NOUN + r"\b"                  # do you have a light board skill
    r"|\bwhat(?:\s+is|'s)\s+your\s+[\w' -]{0,30}?" + _NOUN + r"\b"                         # what's your recall tool
    r"|\bwhat\s+your\s+[\w' -]{0,30}?" + _NOUN + r"\s+(?:is|are|does|do)\b",              # do you know what your X skill is
    re.I)


def on(env=None) -> bool:
    e = os.environ if env is None else env
    raw = e.get("CRISSA_SELF_TOOLS_ANSWER")
    if raw is None or str(raw).strip() == "":
        return True
    return str(raw).strip().lower() in ("1", "on", "true", "yes")


def asks_about_own_tools(text: str) -> bool:
    return bool(ASKS.search(text or ""))


def _gloss(tool: dict, glosses: dict) -> str:
    f = (tool or {}).get("function") or {}
    n = str(f.get("name") or "")
    if not n:
        return ""
    if n in glosses:
        return glosses[n]
    d = re.split(r"(?<=[.!?])\s", str(f.get("description") or "").strip(), maxsplit=1)[0][:120]
    return "%s (%s)" % (n, d.rstrip(".")) if d else n


def note(tools: list | None, glosses: dict | None = None) -> str:
    """The system text's added line for this turn. `tools` = the turn's own schema (payload['tools']); none = she has no
    tools this turn and says so."""
    parts = [g for g in (_gloss(t, glosses or {}) for t in (tools or [])) if g]
    if not parts:
        return (" THIS TURN asks about your own tools or abilities: you have no tools on this turn, so say so plainly in one "
                "sentence; do not promise to look anything up.")
    listed = "; ".join(parts)
    return (" THIS TURN asks about your own tools or abilities. Answer it from this list, the tools you have right now, in "
            "plain words and at most three sentences; do not call recall or any other tool for it, and do not read "
            "documents aloud. If they name a tool or skill that is not on the list, say you do not have one by that name "
            "and offer the nearest tool you do have. The list: %s." % listed)
