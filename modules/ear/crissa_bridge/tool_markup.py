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


def lost_summary(text: str) -> str:
    """(14 Dec, live run 2) What the clip threw away, for the log only: the tool name the markup called and the first 300
    characters. The text is never spoken and never run (a tool call written as text is not a permission)."""
    t = " ".join(str(text or "").split())
    m = re.search(r"<\s*function\s*=\s*([\w.-]+)", t, re.I)
    return ("%s: " % m.group(1) if m else "") + t[:300]


# ---- a call the brain wrote as TEXT: run only when it cannot change or send anything (14 Dec, live run 2) ---------------------
# His repeat of the document job: the brain wrote the RIGHT call (skill read doc-to-deliverable) as text, the clip dropped it and the
# turn ended with nothing done. A call written as text may also come from a document the brain read, so only a call that cannot
# change, send or spend anything is honoured: (a) it parses cleanly to ONE known tool with known parameters and nothing after it;
# (b) it is read-only and local (the tool's own declaration has no writes, no outside calls, no spend; skill: read / list only);
# (c) it then goes through the same rounds and the same gate decide() as a real call. Anything else stays dropped and is re-asked.
RUN_ENV = "EAR_BRIDGE_TOOL_MARKUP_RUN"
_ALLOWED = {                                   # tool -> the parameters it knows (from its own schema)
    "skill": {"action", "name"},
    "list_documents": {"folder", "query"},
    "read_document": {"path", "sheet", "page_start", "page_end", "list_only", "part", "changes"},
    "recall": {"query"},
}
_SKILL_ACTIONS = ("read", "list")
_BLOCK = re.compile(r"<\s*tool_call\s*>\s*<\s*function\s*=\s*([\w.-]+)\s*>(.*?)<\s*/\s*function\s*>\s*<\s*/\s*tool_call\s*>", re.I | re.S)
_PARAM = re.compile(r"<\s*parameter\s*=\s*([\w.-]+)\s*>(.*?)<\s*/\s*parameter\s*>", re.I | re.S)


def run_on() -> bool:
    return on() and os.environ.get(RUN_ENV, "1").strip().lower() not in ("0", "false", "no", "off", "")


def parse_run(text: str):
    """[(name, args)] when `text` is exactly ONE well-formed tool_call block (nothing after it, nothing between its tags but its
    parameters), else None."""
    t = str(text or "").strip()
    m = _BLOCK.search(t)
    if not m or t[:m.start()].strip() or t[m.end():].strip():
        return None
    if len(re.findall(r"<\s*tool_call\b", t, re.I)) != 1:
        return None
    body = m.group(2)
    params = _PARAM.findall(body)
    if _PARAM.sub("", body).strip():
        return None
    args = {}
    for k, v in params:
        if k in args:
            return None
        v = v.strip()
        args[k] = int(v) if re.fullmatch(r"\d{1,6}", v) else (True if v.lower() == "true" else False if v.lower() == "false" else v)
    return [(m.group(1), args)]


def _declared_read_only(name: str) -> bool:
    try:
        from . import tool_gate_call
        p = (tool_gate_call.permissions() or {}).get(name)
    except Exception:  # noqa: BLE001
        return False
    return isinstance(p, dict) and not (p.get("writes_local") or p.get("calls_out") or p.get("spends"))


def runnable(text: str):
    """The parsed calls when they may be run (a)+(b), else None."""
    if not run_on():
        return None
    calls = parse_run(text)
    if not calls:
        return None
    name, args = calls[0]
    known = _ALLOWED.get(name)
    if known is None or not set(args) <= known:
        return None
    if name == "skill":
        if str(args.get("action") or "") not in _SKILL_ACTIONS:
            return None
        return calls
    return calls if _declared_read_only(name) else None
