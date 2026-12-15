"""todo: her own to-do list, one plain file she keeps (2026-12-03, build 25; plan share PLAN-20261203-super-agent-integration.md
section 8, "a board of work"). DARK: offered only with CRISSA_TODO=1.

FOUR VERBS, nothing else:
    add    one item, in plain words, with an optional due date ("2026-12-05", "2026-12-05 14:30", "today", "tomorrow")
    list   the open items, newest last, with their numbers
    done   mark one item done, by its number (or by words it contains, when only one open item has them)
    due    the open items whose date is at or before now
No scheduler and no speech of its own: the list is read only when she calls the tool. The file is
<state home>/memory/todo.jsonl, one JSON line per item ({"id", "text", "added", "due", "done"}), so a person can open
and read it. Writes go through a temp file and os.replace.

Switch: CRISSA_TODO=1 (default off: no tool offered, nothing read or written). Kill: unset it."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from .home import HOME

ON_ENV = "CRISSA_TODO"
FILE = HOME / "memory" / "todo.jsonl"
TEXT_MAX = 300
OPEN_MAX = 200
LIST_N = 20
_LOCK = threading.Lock()

TOOL = {"type": "function", "function": {
    "name": "todo",
    "description": ("Your own to-do list, kept in a file. verb=add keeps one item he asks you to remember to do (text, "
                    "and due when he names a day or time). verb=list reads the open items with their numbers. "
                    "verb=done marks one done by its number. verb=due gives the items whose date has come. Only add "
                    "what he asked for."),
    "parameters": {"type": "object", "properties": {
        "verb": {"type": "string", "enum": ["add", "list", "done", "due"]},
        "text": {"type": "string", "description": "add: the item in plain words; done: words of the item when you "
                                                  "do not have its number"},
        "due": {"type": "string", "description": "add, optional: YYYY-MM-DD, YYYY-MM-DD HH:MM (local time), today or "
                                                 "tomorrow"},
        "id": {"type": "integer", "description": "done: the item's number from list"},
    }, "required": ["verb"]}}}
GLOSS = "todo (your own to-do list: add an item, list them, mark one done, see what is due)"


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ON_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == "todo"


# ---- the file ------------------------------------------------------------------------------------------------------------
def _items() -> list:
    out = []
    try:
        lines = FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if isinstance(r, dict) and isinstance(r.get("id"), int) and str(r.get("text") or "").strip():
            out.append(r)
    return out


def _save(items: list) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_name(FILE.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in items), encoding="utf-8")
    os.replace(tmp, FILE)


def _stamp(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


def parse_due(s: str, now: float | None = None) -> str | None:
    """'' -> '' (no date); a date she can be held to -> 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM'; anything else -> None."""
    s = " ".join(re.sub(r"^(\d{4}-\d\d-\d\d)t", r"\1 ", str(s or "").strip().lower()).split())
    if not s:
        return ""
    now = time.time() if now is None else now
    if s in ("today", "tomorrow"):
        return time.strftime("%Y-%m-%d", time.localtime(now + (86400 if s == "tomorrow" else 0)))
    for fmt, out in (("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M"), ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"), ("%Y-%m-%d", "%Y-%m-%d")):
        try:
            return time.strftime(out, time.strptime(s, fmt))
        except ValueError:
            continue
    return None


def _due_at(due: str) -> float | None:
    """The moment an item falls due: a date alone is due from the start of that day."""
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return time.mktime(time.strptime(str(due or ""), fmt))
        except ValueError:
            continue
    return None


def _line(r: dict) -> str:
    return "%d. %s%s" % (r["id"], r["text"], (" (due %s)" % r["due"]) if r.get("due") else "")


# ---- the verbs -----------------------------------------------------------------------------------------------------------
def _permit_write() -> str | None:
    """(12-14, the Office tool gate) a to-do is a note: none while Office holds a document open."""
    try:
        from . import tool_gate_call
        return tool_gate_call.leaf_refusal("a to-do", "writes_local")
    except Exception:  # noqa: BLE001
        return ("NOT DONE: the Office check could not be loaded, so a to-do is not written."
                if str(os.environ.get("CRISSA_PRIVACY_MODE") or "").strip().lower() in ("1", "on", "true", "yes") else None)


def add(text: str, due: str = "", now: float | None = None) -> str:
    _no = _permit_write()
    if _no:
        return _no
    text = " ".join(str(text or "").split())
    if not text:
        return "NOT DONE: say what the item is"
    if len(text) > TEXT_MAX:
        return "NOT DONE: an item is at most %d characters" % TEXT_MAX
    when = parse_due(due, now)
    if when is None:
        return "NOT DONE: the due date is YYYY-MM-DD, YYYY-MM-DD HH:MM, today or tomorrow"
    now = time.time() if now is None else now
    with _LOCK:
        items = _items()
        if sum(1 for r in items if not r.get("done")) >= OPEN_MAX:
            return "NOT DONE: the list already holds %d open items" % OPEN_MAX
        rid = max([r["id"] for r in items] or [0]) + 1
        rec = {"id": rid, "text": text, "added": _stamp(now), "due": when, "done": ""}
        _save(items + [rec])
    return "added: " + _line(rec)


def list_open() -> str:
    items = [r for r in _items() if not r.get("done")]
    if not items:
        return "the to-do list is empty"
    shown = items[-LIST_N:]
    more = len(items) - len(shown)
    return ("%d open: " % len(items)) + "; ".join(_line(r) for r in shown) + (
        " (%d older not listed)" % more if more else "")


def done(rid=None, text: str = "", now: float | None = None) -> str:
    _no = _permit_write()
    if _no:
        return _no
    now = time.time() if now is None else now
    with _LOCK:
        items = _items()
        open_ = [r for r in items if not r.get("done")]
        hit = None
        try:
            n = int(rid) if rid not in (None, "") else None
        except (TypeError, ValueError):
            n = None
        if n is not None:
            hit = next((r for r in open_ if r["id"] == n), None)
            if hit is None:
                return "NOT DONE: no open item number %d" % n
        else:
            words = " ".join(str(text or "").lower().split())
            if not words:
                return "NOT DONE: give the item's number"
            hits = [r for r in open_ if words in r["text"].lower()]
            if len(hits) != 1:
                return "NOT DONE: %s; give the item's number" % ("no open item has those words" if not hits
                                                                 else "%d open items have those words" % len(hits))
            hit = hits[0]
        hit["done"] = _stamp(now)
        _save(items)
    return "done: " + _line(hit)


def due_now(now: float | None = None) -> str:
    now = time.time() if now is None else now
    items = [r for r in _items() if not r.get("done") and r.get("due")]
    hits = [r for r in items if (_due_at(r["due"]) or float("inf")) <= now]
    if not hits:
        return "nothing on the list is due"
    return ("%d due: " % len(hits)) + "; ".join(_line(r) for r in hits[:LIST_N])


def run(name: str, args: dict) -> str:
    """One call, done: the line she reads back. A failure is a NOT DONE line, never raised."""
    a = args if isinstance(args, dict) else {}
    try:
        verb = str(a.get("verb") or "").strip().lower()
        if verb == "add":
            return add(str(a.get("text") or ""), str(a.get("due") or ""))
        if verb == "list":
            return list_open()
        if verb == "done":
            return done(a.get("id"), str(a.get("text") or ""))
        if verb == "due":
            return due_now()
        return "NOT DONE: verb is add, list, done or due"
    except Exception as e:  # noqa: BLE001
        return "NOT DONE: %s" % type(e).__name__
