"""The job record for the review loop (build 29): what this job read, calculated and filled, in order.

In memory, per process, bounded; the fill step copies the relevant part into the draft's own record file
(<draft>.review.json), so a later session can still check the file. Nothing here reads a document or touches the disk.
Entries older than MAX_AGE_S are dropped. Only the identified User's calls are noted (the callers gate that).
(b30 12-18, checker) A read's deal is keyed by the file's RESOLVED place (one stat, no read of the document): the same file read by
its absolute path and by the relative one list_documents prints is ONE deal, and a project folder is its own deal.
"""
from __future__ import annotations

import threading
import time
from pathlib import PurePath

MAX_EVENTS = 60
MAX_AGE_S = 2 * 3600
_LOCK = threading.Lock()
EVENTS: list[dict] = []


_ROOT_NAMES = ("documents", "outputs", "share")
_CONTAINERS = ("Projects",)          # a workspace folder that holds one folder per deal: the deal is the folder BELOW it


def deal_key(path: str) -> str:
    """The deal folder a file belongs to (pure string work): the first folder below her documents / outputs / share root
    ('.../documents/Harbor/rent roll/a.xlsx' -> '.../documents/Harbor'); a file straight in the root, or outside any root, has its
    own parent folder as its key."""
    parts = PurePath(str(path)).parts
    for i in range(len(parts) - 2, -1, -1):
        if parts[i] in _ROOT_NAMES and len(parts) - i >= 3:
            if parts[i + 1] in _CONTAINERS and len(parts) - i >= 4:
                return str(PurePath(*parts[: i + 3]))
            return str(PurePath(*parts[: i + 2]))
    parts = PurePath(str(path)).parts                 # no root named (a relative path as list_documents prints it)
    if len(parts) >= 3 and parts[0] in _CONTAINERS:
        return str(PurePath(*parts[:2]))
    return str(PurePath(str(path)).parent)


def _resolved(path: str) -> str:
    """The place the reader itself opened for this path (absolute), or the path as given when it cannot be resolved."""
    try:
        from . import local_docs
        p, err = local_docs.resolve_readable_file(path, read_outputs=True)
        if p is not None and not err:
            return str(p)
    except Exception:  # noqa: BLE001
        pass
    return path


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
          "page_start": a.get("page_start"), "page_end": a.get("page_end"), "deal": deal_key(_resolved(str(a.get("path"))))}
    with _LOCK:
        EVENTS.append(ev)
        _trim()


def note_calc(args: dict, result: str, label: str = "") -> None:
    a = args if isinstance(args, dict) else {}
    if not a.get("action") or str(result or "").startswith(("calculate stopped", "calculate works only", "calculate:")):
        return
    ev = {"kind": "calc", "ts": time.time(), "args": {k: v for k, v in a.items()}, "result": str(result)[:3000]}
    if str(label or "").strip():
        ev["label"] = str(label).strip()[:80]            # the brain's own name for the sum: its OWN key, never inside args (the calculator prints args["label"])
    with _LOCK:
        EVENTS.append(ev)
        _trim()


_DECLARED: list = []         # the deal keys the job in hand says its deliverable is about (set by the job, never guessed)


def declare_deals(keys) -> None:
    """The place that KNOWS the deliverable's deals (a compare job: its two folders) says so before the fill; the fill's record
    keeps them. clear_declared() after the fill."""
    _DECLARED[:] = [str(k) for k in keys if str(k)]


def clear_declared() -> None:
    _DECLARED.clear()


def snapshot() -> dict:
    """{'reads', 'calcs', 'deal', 'deals'} of THIS deliverable's deals so far (copies). The deals are the ones a job declared
    (declare_deals: one for an ordinary fill, both for a compare job); with none declared, the folder of the latest read. Only reads
    of those deals are kept, and, once another deal has been read, only calculations made since this scope's latest run of reads
    began (b30 12-18, item L: a figure read for another deal can never trace for this one)."""
    with _LOCK:
        _trim()
        ev = [dict(e) for e in EVENTS]
        declared = list(_DECLARED)
    reads = [e for e in ev if e["kind"] == "read"]
    deals = declared or ([reads[-1].get("deal", "")] if reads else [""])
    ins = lambda e: e.get("deal", "") in deals  # noqa: E731
    cut = 0.0                                       # a switch of deal: calculations from before this scope's run of reads are another job's
    if any(not ins(e) for e in reads):
        run = []
        for e in reversed(reads):
            if not ins(e):
                break
            run.append(e)
        cut = run[-1]["ts"] if run else max(e["ts"] for e in reads)
    return {"reads": [e for e in reads if ins(e)],
            "calcs": [e for e in ev if e["kind"] == "calc" and e["ts"] > cut], "deal": deals[0], "deals": list(deals)}


def snapshot_all() -> dict:
    """Every read and calculation still kept, whatever the deal (callers filter by a record's own deal)."""
    with _LOCK:
        _trim()
        ev = [dict(e) for e in EVENTS]
    return {"reads": [e for e in ev if e["kind"] == "read"], "calcs": [e for e in ev if e["kind"] == "calc"]}


def clear() -> None:
    with _LOCK:
        EVENTS.clear()
