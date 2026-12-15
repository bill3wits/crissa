"""THE BOARD (build 29, 14 Dec; his words: 'the single best because it keeps user and you both same page', 'like a chalkboard', 'erase
and just redo', 'keep track of maybe two or three things at once'). CRISSA_BOARD (kit default 1; 0 = nothing changes).

ONE small working board in ONE state file (<state home>/board.json): plain lines, each open / done / right / wrong. Two views of the
one state: (1) the sheet (the display tool's own document call, re-shown on every change, so he sees every edit) and (2) her prompt
(`note()`: 'Your board now:' + the text on every turn until it is cleared; empty = nothing is added). The tool `board` has six verbs:
set (the whole text), add (a line, under a heading if given), mark (a line done / right / wrong / open), erase (a line, or all), show, clear.
The identified User's turn only. Caps: MAX_LINES 40, MAX_CHARS 2000 in all, MAX_LINE 160 a line; a full board REFUSES the add with a
sentence (never silently cut). Survives a bridge restart (the file); an Office close clears it (office_clean: it may hold document
text); the session's end removes an EMPTY board's file only. Prompt cost: at most ~2,000 characters (about 500 tokens) when the board
is full, about 40 tokens for a six-step drill, 0 when empty.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from .home import HOME
from .local_docs import cap_tool_output

ENV = "CRISSA_BOARD"
NAME = "board"
VERBS = ("set", "add", "mark", "erase", "show", "clear")
MARKS = {"done": "[done]", "right": "[right]", "wrong": "[wrong]"}
MAX_LINES = 40
MAX_CHARS = 2000
MAX_LINE = 160
USER_LEVELS = ("bau", "allow", "legacy")
_ASKER = {"level": None, "voice": False}
_LOCK = threading.Lock()
CHANGED: dict = {"text": None}            # the sheet's pending re-show: set by every change, taken by the bridge
LAST_DETAIL: dict = {}

TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": ("Your working board, like a chalkboard the User sees on the sheet and you carry every turn. Verbs: set (the whole "
                    "text, one line each; a line starting with # is a heading), add (one line, under a heading if given), mark (a "
                    "line, by number or words, as done / right / wrong / open), erase (a line, or all=true), show, clear. At most "
                    "40 lines and 2,000 characters. Works only for the identified User."),
    "parameters": {"type": "object", "properties": {
        "verb": {"type": "string", "enum": list(VERBS)},
        "text": {"type": "string", "description": "set: the whole text; add: the line"},
        "under": {"type": "string", "description": "add: the heading to put the line under (made if it is not there)"},
        "line": {"type": "string", "description": "mark / erase: the line number or some of its words"},
        "as": {"type": "string", "enum": ["done", "right", "wrong", "open"], "description": "mark: the mark"},
        "all": {"type": "boolean", "description": "erase: wipe the whole board"}},
        "required": ["verb"]}}}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def path() -> Path:
    return Path(HOME) / "board.json"


# ---------------------------------------------------------------- the one state file

def _load() -> list:
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
        rows = d.get("lines") if isinstance(d, dict) else None
        return [r for r in rows if isinstance(r, dict) and "t" in r] if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def _save(rows: list) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"lines": rows, "ts": time.time()}), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def _is_heading(r: dict) -> bool:
    return bool(r.get("h"))


def render(rows: list | None = None) -> str:
    """The board as plain text, numbered: the sheet shows it and her prompt carries it."""
    rows = _load() if rows is None else rows
    out = []
    for i, r in enumerate(rows, 1):
        if _is_heading(r):
            out.append("%d. # %s" % (i, r["t"]))
        else:
            out.append("%d. %s%s" % (i, (MARKS.get(r.get("m") or "", "") + " ") if r.get("m") else "", r["t"]))
    return "\n".join(out)


def _size(rows: list) -> int:
    return sum(len(r["t"]) for r in rows)


def _clean(s) -> str:
    return " ".join(str(s or "").split())[:MAX_LINE]


def _over(rows: list) -> str | None:
    if len(rows) > MAX_LINES or _size(rows) > MAX_CHARS:
        old = next((r["t"] for r in rows if not _is_heading(r) and r.get("m")), None) or next(
            (r["t"] for r in rows if not _is_heading(r)), "")
        return ("The board is full (%d lines and %d characters at most); nothing was added or cut. Erase a line first or set the "
                "board again; the oldest %s is: \"%s\"." % (MAX_LINES, MAX_CHARS, "marked line" if any(r.get("m") for r in rows) else "line",
                                                           old[:60]))
    return None


def _find(rows: list, ref) -> int | None:
    s = str(ref or "").strip()
    if not s:
        return None
    m = re.fullmatch(r"#?\s*(\d+)\.?", s)
    if m:
        i = int(m.group(1)) - 1
        return i if 0 <= i < len(rows) else None
    low = s.lower()
    for i, r in enumerate(rows):
        if low in r["t"].lower():
            return i
    return None


def _parse(text: str) -> list:
    rows = []
    for ln in str(text or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        ln = re.sub(r"^\d+[.)]\s+", "", ln)
        if ln.startswith("#"):
            rows.append({"t": _clean(ln.lstrip("#").strip()), "h": True})
        else:
            rows.append({"t": _clean(ln), "m": ""})
    return [r for r in rows if r["t"]]


def _changed(rows: list) -> None:
    CHANGED["text"] = render(rows)


# ---------------------------------------------------------------- the tool

def _gate() -> str | None:
    if not _is_user():
        return "The board works only for the person who is identified here; nothing was changed."
    return None


def _run_inner(args: dict) -> str:
    bad = _gate()
    if bad:
        return bad
    verb = str(args.get("verb") or "").strip().lower()
    if verb not in VERBS:
        return "board: verb must be one of %s." % ", ".join(VERBS)
    with _LOCK:
        rows = _load()
        if verb == "show":
            return render(rows) or "The board is empty."
        if verb == "clear":
            _drop()
            CHANGED["text"] = ""
            return "The board is cleared."
        if verb == "set":
            new = _parse(args.get("text"))
            if not new:
                return "board set needs the text to write; use clear to empty the board."
            over = _over(new)
            if over:
                return over
            _save(new)
            _changed(new)
            return "The board is set (%d lines).\n%s" % (len(new), render(new))
        if verb == "add":
            line = _clean(args.get("text"))
            if not line:
                return "board add needs the line in text."
            new = [dict(r) for r in rows]
            under = _clean(args.get("under")).lstrip("#").strip()
            if under:
                hi = next((i for i, r in enumerate(new) if _is_heading(r) and r["t"].lower() == under.lower()), None)
                if hi is None:
                    new.append({"t": under, "h": True})
                    new.append({"t": line, "m": ""})
                else:
                    end = hi + 1
                    while end < len(new) and not _is_heading(new[end]):
                        end += 1
                    new.insert(end, {"t": line, "m": ""})
            else:
                new.append({"t": line, "m": ""})
            over = _over(new)
            if over:
                return over
            _save(new)
            _changed(new)
            return "Added.\n%s" % render(new)
        if verb == "mark":
            i = _find(rows, args.get("line"))
            if i is None:
                return "I cannot find that line on the board."
            if _is_heading(rows[i]):
                return "A heading takes no mark."
            m = str(args.get("as") or "done").strip().lower()
            if m not in ("done", "right", "wrong", "open"):
                return "board mark: as must be done, right, wrong or open."
            rows[i]["m"] = "" if m == "open" else m
            _save(rows)
            _changed(rows)
            return "Marked line %d %s.\n%s" % (i + 1, m, render(rows))
        if verb == "erase":
            if args.get("all") is True:
                _drop()
                CHANGED["text"] = ""
                return "The board is erased."
            i = _find(rows, args.get("line"))
            if i is None:
                return "I cannot find that line on the board."
            gone = rows.pop(i)["t"]
            _save(rows) if rows else _drop()
            _changed(rows)
            return "Erased \"%s\".\n%s" % (gone[:60], render(rows) or "The board is empty.")
    return "board: nothing done."


def run(name: str, args) -> str:
    """One call. Never raises."""
    LAST_DETAIL.clear()
    a = args if isinstance(args, dict) else {}
    try:
        raw = _run_inner(a)
    except Exception as exc:  # noqa: BLE001
        raw = "board stopped: %s" % type(exc).__name__
    return cap_tool_output(raw, 2600)


def take_changed() -> str | None:
    """The sheet's pending re-show: the new text ('' = the board was emptied), or None when nothing changed."""
    t = CHANGED["text"]
    CHANGED["text"] = None
    return t


# ---------------------------------------------------------------- clearing

def _drop() -> None:
    try:
        path().unlink()
    except OSError:
        pass


def clear() -> bool:
    """An Office close, or a real clear: the board is gone (the state file too). True when there was one."""
    with _LOCK:
        had = path().exists()
        _drop()
    CHANGED["text"] = "" if had else None
    return had


def session_end() -> None:
    """The session's end: an EMPTY board's file goes; a board with lines stays."""
    with _LOCK:
        if not _load():
            _drop()


# ---------------------------------------------------------------- her prompt

def note() -> str:
    """'Your board now:' + the text, every turn until cleared; '' when off or empty."""
    if not on():
        return ""
    t = render()
    if not t:
        return ""
    return " Your board now (the User sees it on the sheet too; keep it current):\n%s" % t


def prompt_line() -> str:
    """Her DO line."""
    return ("When the User sets up a drill, a list or any activity of several steps, start the board with board set: its name as "
            "a # heading and the steps beneath; mark each step as it is done, and read 'Your board now' before you answer.")
