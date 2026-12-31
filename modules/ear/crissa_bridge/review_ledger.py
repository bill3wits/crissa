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
_TL = threading.local()
SCOPE_MAX = 5000      # events one scoped job record keeps (a long open-loop job reads and calculates far more than the shared 60)


class scoped:
    """(b31 12-28, CRISSA_JOB_OPEN_LOOP.) Inside it THIS thread's reads and calculations go to a record of their own (no 60-event or age
    cut) and snapshot() / snapshot_all() return only that record; other threads keep the shared ledger. Nothing is shared with the
    ledger afterwards."""

    def __enter__(self):
        self._prev = getattr(_TL, "scope", None)
        _TL.scope = []
        return _TL.scope

    def __exit__(self, *a):
        _TL.scope = self._prev
        return False


def _scope():
    return getattr(_TL, "scope", None)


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


FROM_SOURCES_ENV = "CRISSA_LEDGER_DEAL_FROM_SOURCES"


def deal_from_sources_on(env=None) -> bool:
    """(b31 25 Dec, CRISSA_LEDGER_DEAL_FROM_SOURCES, code default 0.) 1 = a read of a file in the outputs folder (the agent's own earlier
    deliverable or its record) never picks the deal when none is declared: the deal is the one of the latest read of a SOURCE."""
    import os
    e = os.environ if env is None else env
    return str(e.get(FROM_SOURCES_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _is_output(resolved: str) -> bool:
    try:
        from . import local_docs
        PurePath(resolved).relative_to(PurePath(str(local_docs._outputs_dir())))
        return True
    except Exception:  # noqa: BLE001 - not under the outputs folder (or not resolvable): a source
        return False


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
    res = _resolved(str(a.get("path")))
    ev = {"kind": "read", "ts": time.time(), "path": str(a.get("path")), "sheet": str(a.get("sheet") or ""),
          "page_start": a.get("page_start"), "page_end": a.get("page_end"), "part": a.get("part"), "deal": deal_key(res)}
    if deal_from_sources_on() and _is_output(res):
        ev["own_output"] = True                      # (S11) the agent's own deliverable, not a source of any deal
    try:                                             # b31 calculator one road: the figures this read stated (data only), for the calculator's checks
        from . import calc_checks, review_call
        if calc_checks.mode() != "off" and result:
            ev["figs"] = [[v, d, r] for v, d, r in review_call.numbers(str(result))[:6000]]
            ev["io"] = bool(calc_checks.IO_RE.search(str(result)))
    except Exception:  # noqa: BLE001
        pass
    sc = _scope()
    if sc is not None:
        sc.append(ev)
        del sc[:-SCOPE_MAX]
        return
    with _LOCK:
        EVENTS.append(ev)
        _trim()


def note_calc(args: dict, result: str, label: str = "", row: str = "") -> None:
    a = args if isinstance(args, dict) else {}
    if not a.get("action") or str(result or "").startswith(("calculate stopped", "calculate works only", "calculate:")):
        return
    try:
        from . import calc_checks
        if calc_checks.is_refusal(result):           # b31 one road: a refusal is no calculation, the judge has nothing to re-run
            return
    except Exception:  # noqa: BLE001
        pass
    ev = {"kind": "calc", "ts": time.time(), "args": {k: v for k, v in a.items()}, "result": str(result)[:3000]}
    if str(label or "").strip():
        ev["label"] = str(label).strip()[:80]            # the brain's own name for the sum: its OWN key, never inside args (the calculator prints args["label"])
    if str(row or "").strip():
        ev["row"] = str(row).strip()[:120]               # b31 memo-vs-list mend 2 (CRISSA_MEMO_ROWS_WORKED_OUT 1): the checklist row the sum was asked for, as the sums step recorded it
    sc = _scope()
    if sc is not None:
        sc.append(ev)
        del sc[:-SCOPE_MAX]
        return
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


def snapshot(figs: bool = False) -> dict:
    """{'reads', 'calcs', 'deal', 'deals'} of THIS deliverable's deals so far (copies). The deals are the ones a job declared
    (declare_deals: one for an ordinary fill, both for a compare job); with none declared, the folder of the latest read. Only reads
    of those deals are kept, and, once another deal has been read, only calculations made since this scope's latest run of reads
    began (b30 12-18, item L: a figure read for another deal can never trace for this one)."""
    sc = _scope()
    with _LOCK:
        if sc is None:
            _trim()
        ev = [_copy(e, figs) for e in (EVENTS if sc is None else sc)]
        declared = list(_DECLARED)
    reads = [e for e in ev if e["kind"] == "read"]
    src = [e for e in reads if not e.get("own_output")]
    if src and len(src) != len(reads):                 # (S11) the agent's own output reads never pick the deal nor cut the calculations
        reads = src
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


def drop_figs() -> int:
    """An Office close: the figures the reads stated (kept for the calculator's checks) go; the rest of the record stays."""
    n = 0
    with _LOCK:
        for e in EVENTS:
            if e.get("kind") == "read" and ("figs" in e or "io" in e):
                e.pop("figs", None)
                e.pop("io", None)
                n += 1
    return n


def _copy(e: dict, figs: bool) -> dict:
    """A copy of one event. The figures a read stated ('figs', 'io': the calculator's one road) stay in memory for the calculator alone
    (snapshot(figs=True)): every other copy goes into a review record on disk or a check, and a record never holds a paper's figures."""
    c = dict(e)
    if not figs:
        c.pop("figs", None)
        c.pop("io", None)
    return c


def snapshot_all(figs: bool = False) -> dict:
    """Every read and calculation still kept, whatever the deal (callers filter by a record's own deal)."""
    sc = _scope()
    with _LOCK:
        if sc is None:
            _trim()
        ev = [_copy(e, figs) for e in (EVENTS if sc is None else sc)]
    return {"reads": [e for e in ev if e["kind"] == "read"], "calcs": [e for e in ev if e["kind"] == "calc"]}


def _project_name_of_deal(deal: str) -> str:
    """Case-folded project folder name immediately below 'Projects', or '' if not under Projects."""
    parts = PurePath(str(deal or "").replace("\\", "/")).parts
    for i, p in enumerate(parts):
        if p == "Projects" and i + 1 < len(parts):
            return parts[i + 1].strip().lower()
    return ""


def prune_to_deal(new_deal: str) -> int:
    """Thread-safe: drop EVENTS and _DECLARED belonging to OTHER Projects/<old>/ deals (and any pre-switch calcs)."""
    want = _project_name_of_deal(new_deal)
    if not want:
        return 0
    with _LOCK:
        before = len(EVENTS)
        dropped_old = False
        first_new_ts: float | None = None
        kept = []
        for e in EVENTS:
            if e.get("kind") == "read":
                pn = _project_name_of_deal(e.get("deal") or "") or _project_name_of_deal(e.get("path") or "")
                if pn and pn != want:
                    dropped_old = True
                    continue
                if pn == want:
                    ts = float(e.get("ts") or 0.0)
                    first_new_ts = ts if first_new_ts is None else min(first_new_ts, ts)
            kept.append(e)
        if dropped_old:
            if first_new_ts is None:
                EVENTS[:] = [e for e in kept if e.get("kind") != "calc"]
            else:
                EVENTS[:] = [e for e in kept if not (e.get("kind") == "calc" and float(e.get("ts") or 0.0) < first_new_ts)]
        else:
            EVENTS[:] = kept
        _DECLARED[:] = [d for d in _DECLARED if not (_project_name_of_deal(d) and _project_name_of_deal(d) != want)]
        return before - len(EVENTS)


def clear() -> None:
    with _LOCK:
        EVENTS.clear()
