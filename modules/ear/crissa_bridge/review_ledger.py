"""The job record for the review loop (build 29): what this job read, calculated and filled, in order.

In memory, per process, bounded; the fill step copies the relevant part into the draft's own record file
(<draft>.review.json), so a later session can still check the file. Nothing here reads a document or touches the disk.
Entries older than MAX_AGE_S are dropped. Only the identified User's calls are noted (the callers gate that).
"""
from __future__ import annotations

import threading
import time

MAX_EVENTS = 60
MAX_AGE_S = 2 * 3600
_LOCK = threading.Lock()
EVENTS: list[dict] = []


def _trim() -> None:
    cut = time.time() - MAX_AGE_S
    EVENTS[:] = [e for e in EVENTS if e["ts"] >= cut][-MAX_EVENTS:]


def note_read(args: dict, result: str = "") -> None:
    """A read_document call that read text (not a list_only look, not a refusal)."""
    a = args if isinstance(args, dict) else {}
    if a.get("list_only") or not str(a.get("path") or "").strip():
        return
    if str(result or "").startswith(("Refused", "read_document works only", "Cannot", "Not found")):
        return
    ev = {"kind": "read", "ts": time.time(), "path": str(a.get("path")), "sheet": str(a.get("sheet") or ""),
          "page_start": a.get("page_start"), "page_end": a.get("page_end")}
    with _LOCK:
        EVENTS.append(ev)
        _trim()


def note_calc(args: dict, result: str) -> None:
    a = args if isinstance(args, dict) else {}
    if not a.get("action") or str(result or "").startswith(("calculate stopped", "calculate works only", "calculate:")):
        return
    ev = {"kind": "calc", "ts": time.time(), "args": {k: v for k, v in a.items()}, "result": str(result)[:3000]}
    with _LOCK:
        EVENTS.append(ev)
        _trim()


def snapshot() -> dict:
    """{'reads': [...], 'calcs': [...]} of this job so far (copies)."""
    with _LOCK:
        _trim()
        ev = [dict(e) for e in EVENTS]
    return {"reads": [e for e in ev if e["kind"] == "read"], "calcs": [e for e in ev if e["kind"] == "calc"]}


def clear() -> None:
    with _LOCK:
        EVENTS.clear()
