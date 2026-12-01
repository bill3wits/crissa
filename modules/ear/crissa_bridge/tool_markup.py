"""Tool-call markup is never her voice (2026-11-09, the User: "Please read from Genesis."): after two real tool rounds the model wrote its next
call as TEXT, a Qwen <tool_call><function=web_read><parameter=url> block; the stream's text went to speech, speakable stripped the tags and she
never read. The stream is clipped where the markup starts (a trailing '<' waits until it is known not to be a tag), the turn learns that
markup came (meta["tool_markup"]), and the bridge asks once more with tool_choice none and FINAL_NOTE. Kill: EAR_BRIDGE_TOOL_MARKUP=0."""
from __future__ import annotations

import os
import re

TOOL_MARKUP = re.compile(r"<\s*tool_call\b|<\s*function\s*=|<\s*parameter\s*=|<\s*/\s*tool_call\s*>|\btool call function\b", re.I)
_STARTS = ("<tool_call", "<function=", "<parameter=", "</tool_call")
FINAL_NOTE = ("Now answer in plain words from the tool results above. Do not call any tool and do not write any tool markup. If the text "
              "came back, read it aloud from its start; if it did not, say so in one short sentence.")


def on() -> bool:
    return os.environ.get("EAR_BRIDGE_TOOL_MARKUP", "1").strip().lower() not in ("0", "false", "no", "off")


def markup_at(text: str) -> int:
    m = TOOL_MARKUP.search(text or "")
    return m.start() if m else -1


def speakable_prefix(acc: str) -> str:
    """`acc` up to where tool markup starts, minus a trailing partial tag ('<', '<tool_') that may still become markup."""
    i = markup_at(acc)
    if i >= 0:
        return acc[:i]
    lt = acc.rfind("<")
    if lt >= 0 and any(t.startswith(acc[lt:].lower().replace(" ", "")) for t in _STARTS):
        return acc[:lt]
    return acc


def clip(acc: str) -> tuple[str, bool]:
    """(the text without the markup and everything after it, whether markup was there)."""
    i = markup_at(acc)
    return (acc[:i].rstrip(), True) if i >= 0 else (acc, False)
