"""SAID ONCE ACROSS A TOOL ROUND (fault (ff), 2026-12-05, his Wall 11:40:31; his words "one repeat at the end maybe
check on it").

Her brain answered "You're welcome. I'm glad it worked out. If you'd like me to keep going with Genesis or anything
else, just say the word." AND called display {what: clear}; the ask after the tool result ("cleared: the sheet is
down", tool_choice none) wrote the same three sentences again, and the bridge spoke both (one 225-character piece,
17 s). _display_round joined every round's words as they came.

On: a round after a tool result drops the sentences that this turn already put on the air (compared by normalized
sentence: case, spaces, punctuation and curly quotes do not count). A NEW sentence in that round is kept, so is
everything after it (only a LEADING run of repeats drops, 95 12-05). While the round streams, a sentence still being written is held only as long as it
reads as the start of one already said. Kill: EAR_BRIDGE_TOOL_ROUND_DEDUP=0 (each round's words as they came).
"""
from __future__ import annotations

import os
import re

ENV = "EAR_BRIDGE_TOOL_ROUND_DEDUP"

# A SENTENCE ENDS only at an end mark followed by whitespace or the end of the text (95 12-05: "1.0.25", "3.5", a file
# name or a URL stay inside their sentence), and never after a title, an initial or a.m. / p.m. ("Mr. Smith").
_BOUND = re.compile(r"[.!?…]+[\"'”’)\]]*(?=\s|$)")
_ABBR = {"mr", "mrs", "ms", "dr", "st", "jr", "sr", "vs", "etc", "eg", "ie", "am", "pm", "no", "mt", "ft", "prof",
         "inc", "ltd", "co", "approx", "dept", "est", "fig", "gen", "gov", "lt", "sgt", "capt", "rev", "vol"}


def on() -> bool:
    return os.environ.get(ENV, "1").strip().lower() not in ("0", "false", "no", "off")


def norm(s: str) -> str:
    s = (s or "").lower().replace("’", "'").replace("‘", "'").replace("'", "")
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def _is_bound(text: str, m) -> bool:
    mark = m.group(0)
    if mark.rstrip("\"'”’)]") != ".":
        return True                                  # ! ? … or several marks
    word = (text[:m.start()].split() or [""])[-1].replace(".", "").lower()
    if word in _ABBR:
        return False
    if len(word) == 1 and word.isalpha():
        return False                                 # an initial: "J. R. R. Tolkien"
    return True


def _spans(text: str) -> list[str]:
    """The text cut into sentences (each with its leading space); "".join(_spans(t)) == t."""
    text = text or ""
    out, pos = [], 0
    for m in _BOUND.finditer(text):
        if _is_bound(text, m):
            out.append(text[pos:m.end()])
            pos = m.end()
    if pos < len(text):
        out.append(text[pos:])
    return out


def drop_said(said: str, text: str, *, final: bool = True, leading_only: bool = True,
              stats: dict | None = None) -> tuple[str, int]:
    """(text without the LEADING run of sentences already in `said`, how many were dropped).

    Only a leading run drops (95 12-05): once one new sentence is kept, everything after it is kept as written (a
    later repeat is counted in stats["kept_repeats"]). A one-word sentence never drops. final=False (streaming): the
    last, unfinished sentence is held while the leading run lasts and it reads as the start of one already said.
    Nothing dropped or held = the text unchanged, byte for byte. (leading_only is kept for old callers; always on.)"""
    seen = {n for n in (norm(s) for s in _spans(said)) if n}
    if not seen or not (text or "").strip():
        return text, 0
    spans = _spans(text)
    keep: list[str] = []
    dropped, held, leading, kept_rep = 0, False, True, 0
    for i, sp in enumerate(spans):
        n = norm(sp)
        open_end = i == len(spans) - 1 and not final
        if not leading:
            keep.append(sp)
            if n in seen and len(n.split()) >= 2 and not open_end:
                kept_rep += 1
            continue
        if not n:
            continue
        if open_end and any(s.startswith(n) for s in seen):
            held = True                           # may still become a sentence she already said: wait for its end
            continue
        if n in seen and len(n.split()) >= 2:
            dropped += 1
            continue
        leading = False
        keep.append(sp)
    if stats is not None:
        stats["kept_repeats"] = kept_rep
    if not dropped and not held:
        return text, 0
    return "".join(keep).lstrip(), dropped
