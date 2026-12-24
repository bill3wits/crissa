"""The working facts of the open document job, built by code from what the tools returned (b30, 12-18, demo grounding).

THE CAUSE IT REMOVES: a turn's request carries the last four exchanges, each clipped to 600 characters and without any tool result
(ConvoMemory: that clip is the User's own ruling for ordinary chat, "she keeps up pretty well when we don't have too much in her
context"). So from the fifth turn of a document job the brain had the figures it had SAID, never the figures it had READ, and no record
of what was filled or checked: it filled the gaps from memory (a loan rate, a build year), and it could say "filled and checked" with no
file behind it. The fix is not a longer chat history: while a document job is open, every turn's system text carries ONE block made
here, from the records (the documents' text as read_document returned it, the review ledger's calculations, the outputs folder's
review records, the job queue's check jobs). The brain does not write it and cannot change it. Ordinary chat keeps its 600-character
clip; the block only exists while the job does.

BUDGET (tokens are estimated at 4 characters, as ear_bridge.est_tokens does): CRISSA_JOB_FACTS_TOKENS, default 6000 (about 24,000
characters; the brain serves a window of 1,048,576 tokens, the chat's own cap is 10,000). Order of use: the deliverables' state and the
calculations first (small, and what a claim must match), then the documents' text newest read first, each read clipped to what is left; a
read that does not fit is named and its text is dropped, and the block says so. Nothing is written to a log: the bridge logs the block's
size only, and ear_bridge's request dump is skipped in Office with a document open. job_hold.clear() (the session's end, an Office
close, a real stop) empties the store. Kill: CRISSA_JOB_FACTS=0.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

SWITCH_ENV = "CRISSA_JOB_FACTS"
BUDGET_ENV = "CRISSA_JOB_FACTS_TOKENS"
DEFAULT_TOKENS = 6000
CHARS_PER_TOKEN = 4
MAX_AGE_S = 2 * 3600                 # as the review ledger keeps its events
MAX_READS = 24
READ_KEEP_CHARS = 8000               # what read_document returns at most
MIN_READ_CHARS = 700                 # a read shown at all is shown at least this long; else it is only named
CALC_RESULT_CHARS = 420
MAX_DELIVERABLES = 8
_LOCK = threading.RLock()
_READS: list[dict] = []
LAST = {"tokens": 0, "dropped": [], "reads": 0}      # what the last block held (tests and the log line read it)


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "1")).strip().lower() not in ("0", "false", "no", "off", "")


def budget_chars(env=None) -> int:
    e = os.environ if env is None else env
    try:
        t = int(str(e.get(BUDGET_ENV, "") or DEFAULT_TOKENS).strip())
    except ValueError:
        t = DEFAULT_TOKENS
    return max(500, t) * CHARS_PER_TOKEN


def slot(env=None) -> str:
    """Where the block rides: 'turn' (after the User's words in the same message) or 'system' (the end of the system text)."""
    e = os.environ if env is None else env
    return "system" if str(e.get("CRISSA_JOB_FACTS_SLOT", "turn")).strip().lower() == "system" else "turn"


def turn_wrap(text: str) -> str:
    """The block as it stands beside the User's words: marked as the bridge's record, not as words the User said."""
    return "[Record kept by the bridge for this job, not words the User said.]" + text


def clear() -> None:
    with _LOCK:
        _READS.clear()
    LAST.update(tokens=0, dropped=[], reads=0)


def _args(c: dict) -> dict:
    a = (c or {}).get("args")
    if isinstance(a, str):
        try:
            a = json.loads(a or "{}")
        except ValueError:
            a = {}
    return a if isinstance(a, dict) else {}


def note_ran(ran: list, now: float | None = None) -> None:
    """The round's finished calls: a read_document that returned text is kept (the same rule as the review ledger's note_read)."""
    if not on():
        return
    now = time.time() if now is None else now
    for c in ran or []:
        if str((c or {}).get("name") or "") != "read_document":
            continue
        a = _args(c)
        res = str(c.get("result") or "")
        if a.get("list_only") or not str(a.get("path") or "").strip():
            continue
        if res.startswith(("Refused", "read_document works only", "Cannot", "Not found")) or not res.strip():
            continue
        key = (str(a.get("path")), str(a.get("sheet") or ""), a.get("page_start"), a.get("page_end"))
        item = {"key": key, "path": str(a.get("path")), "sheet": str(a.get("sheet") or ""), "ts": now,
                "text": "\n".join(ln.rstrip() for ln in res.strip().splitlines() if ln.strip())[:READ_KEEP_CHARS]}
        with _LOCK:
            _READS[:] = [r for r in _READS if r["key"] != key] + [item]
            del _READS[:-MAX_READS]


def _reads(deals: set, now: float) -> list[dict]:
    from . import review_ledger
    with _LOCK:
        rows = [dict(r) for r in _READS if now - r["ts"] <= MAX_AGE_S]
    if deals:
        def _mine(r):                                # the ledger keys a read by its resolved place; a path it could not resolve keeps its own form
            raw = str(r["path"])
            return review_ledger.deal_key(review_ledger._resolved(raw)) in deals or review_ledger.deal_key(raw) in deals
        rows = [r for r in rows if _mine(r)] or rows
    return rows


def _calc_line(ev: dict) -> str:
    a = dict(ev.get("args") or {})
    act = str(a.pop("action", ""))
    given = ", ".join("%s=%s" % (k, v) for k, v in a.items() if v not in (None, ""))
    res = " ".join(str(ev.get("result") or "").split())[:CALC_RESULT_CHARS]
    return "- %s(%s) -> %s" % (act, given, res)


def _outputs_dir() -> Path | None:
    try:
        from . import template_fill
        return template_fill.output_dir()
    except Exception:  # noqa: BLE001
        return None


def _roots() -> list[Path]:
    try:
        from . import local_docs
        return local_docs._allowed_roots()
    except Exception:  # noqa: BLE001
        return []


def _folder_of(deal: str) -> Path | None:
    if not deal:
        return None
    p = Path(deal)
    if p.is_absolute():
        return p if p.is_dir() else None
    for r in _roots():
        if (r / p).is_dir():
            return r / p
    return None


def _running_checks() -> dict[str, str]:
    """{file name: 'queued' | 'running'} for the check jobs the queue holds right now."""
    out: dict[str, str] = {}
    try:
        from . import job_queue
        for j in job_queue._all():
            if j.get("kind") == "judge" and j.get("state") in ("queued", "running"):
                out[str((j.get("args") or {}).get("name") or "")] = str(j.get("state"))
    except Exception:  # noqa: BLE001
        pass
    return out


def _reason_lines(rec: dict) -> list[str]:
    """The check's reasons as the judge job prints them (review_call.reasons_text: one compact line each, the same cap of ten): from
    the richer key last_reasons, else the older one-line flags in last_flags, else none."""
    from . import review_call
    whys = [r for r in (rec.get("last_reasons") or []) if isinstance(r, dict)]
    if whys:
        return review_call.reasons_text(whys, 10, 135).splitlines()
    return [" ".join(str(f).split())[:135] for f in (rec.get("last_flags") or []) if str(f).strip()][:10]


def _marks_line(rec: dict) -> str:
    """(CRISSA_DRAFT_MARKS) the words to speak for a deliverable's starred figures and its Not stated* fields, from its record. '' for none."""
    try:
        from . import review_stamp
        if not review_stamp.marks_on():
            return ""
        w, n = [], []
        for f in rec.get("fields") or []:
            if not f.get("starred"):
                continue
            lab = str(f.get("footnote") or "").lstrip("* ").split(":", 1)[0].strip() or str(f.get("name") or "").replace("_", " ")
            (w if f.get("mark") == "worked" else n).append(lab[:40])
        out = ""
        if w:
            out += "; starred, worked out and not stated in the documents (say so in a few words, once per figure): %s" % ", ".join(w[:6])
        if n:
            out += "; Not stated* (name what is missing): %s" % ", ".join(n[:6])
        return out
    except Exception:  # noqa: BLE001
        return ""


def deliverables(deals: list, now: float | None = None) -> list[str]:
    """One line per deliverable of this job, from the outputs folder's records: not started (a template in the deal's folder nothing was
    filled from) / DRAFT written, check not run / check queued or running / held with N flags and their one-line reasons / CHECKED /
    APPROVED. The reason lines are whatever the check's record holds under last_flags (it degrades to the count)."""
    from . import review_stamp
    now = time.time() if now is None else now
    out_dir = _outputs_dir()
    recs: list[dict] = []
    if out_dir and out_dir.is_dir():
        for sc in sorted(out_dir.glob("*.review.json"), key=lambda p: p.stat().st_mtime)[-60:]:
            try:
                rec = json.loads(sc.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(rec, dict) or not rec.get("output"):
                continue
            if now - float(rec.get("made_at") or 0) > MAX_AGE_S * 6:
                continue
            rd = set(rec.get("deals") or ([rec["deal"]] if rec.get("deal") else []))
            if deals and rd and not (rd & set(deals)):
                continue
            recs.append(rec)
    by_tpl: dict[str, dict] = {}
    for rec in recs:                                 # the newest record per template
        t = str(rec.get("template") or rec.get("output"))
        if t not in by_tpl or float(rec.get("made_at") or 0) >= float(by_tpl[t].get("made_at") or 0):
            by_tpl[t] = rec
    lines: list[str] = []
    running = _running_checks()
    for tpl, rec in by_tpl.items():
        name = str(rec["output"])
        base = re.sub(r"-(DRAFT|CHECKED|APPROVED)(?=\.[^.]+$)", "", name)
        have = {t: (out_dir / review_stamp.tag_name(base, t)).exists() for t in ("CHECKED", "APPROVED")} if out_dir else {}
        label = Path(tpl).stem.replace("_", " ").replace("-", " ")
        if have.get("APPROVED"):
            lines.append("- %s: APPROVED copy written (%s)" % (label, review_stamp.tag_name(base, "APPROVED")))
        elif have.get("CHECKED"):
            lines.append("- %s: CHECKED copy written (%s); the check traced every figure%s" % (label, review_stamp.tag_name(base, "CHECKED"), _marks_line(rec)))
        else:
            flags = _reason_lines(rec)
            n = int(rec.get("reviews") or 0)
            if name in running:
                lines.append("- %s: DRAFT written (%s); the check is %s and has not finished%s" % (label, name, running[name], _marks_line(rec)))
            elif not n:
                lines.append("- %s: DRAFT written (%s); the check has not run yet, so it is NOT checked%s" % (label, name, _marks_line(rec)))
            else:
                nflag = max(len(flags), len(rec.get("last_reasons") or []), len(rec.get("last_flags") or []))
                why = "; ".join(flags) if flags else "the reasons are in %s" % re.sub(r"\.[^.]+$", ".review.json", name)
                lines.append("- %s: DRAFT (%s), NOT checked: the check held it with %d flag%s (%s). Check %d of 2 done."
                             % (label, name, nflag, "" if nflag == 1 else "s", why, n))
    for d in deals:                                   # a template in the deal's folder nothing was filled from
        folder = _folder_of(d)
        if not folder:
            continue
        try:
            names = sorted(p.name for p in folder.iterdir()
                           if p.is_file() and "template" in p.name.lower() and not p.name.startswith("."))[:12]
        except OSError:
            names = []
        for n in names:
            if n not in by_tpl:
                lines.append("- %s: not started (the template %s has not been filled)" % (Path(n).stem.replace("_", " ").replace("-", " "), n))
    return lines[:MAX_DELIVERABLES]


def block(now: float | None = None, env=None) -> str:
    """The block for this turn's system text, or '' when nothing of a job is on record. Sets LAST."""
    if not on(env):
        return ""
    now = time.time() if now is None else now
    from . import review_ledger
    snap = review_ledger.snapshot()
    deals = [d for d in snap.get("deals") or [] if d]
    reads = _reads(set(deals), now)
    dl = deliverables(deals, now) if reads else []
    if not reads and not dl:                       # a lone calculation in ordinary chat is not a document job
        LAST.update(tokens=0, dropped=[], reads=0)
        return ""
    budget = budget_chars(env)
    head = (" THE JOB IN HAND: the facts below were recorded by the bridge from what your tools returned in this conversation. They are "
            "the only record of this job. A figure, a file or a check that is not here has not been read, worked out, written or run: "
            "read it, calculate it or call the tool before you say it. Say what a deliverable's state is from its line here. "
            "The documents of this job are in this record and in the job's folder, not in long memory: for a figure or a term of this job use this record or read the document.")
    try:
        from . import review_stamp
        if dl and review_stamp.marks_on():
            head += " Say a deliverable is \"a draft, not yet checked\" until its line says CHECKED, then \"checked\"."
    except Exception:  # noqa: BLE001
        pass
    parts = [head]
    if dl:
        parts.append("\nDELIVERABLES (from the outputs folder and the job queue):\n" + "\n".join(dl))
    calcs = [_calc_line(c) for c in snap["calcs"][-12:]]
    if calcs:
        parts.append("\nCALCULATIONS RUN (calculate's own results):\n" + "\n".join(calcs))
    used = sum(len(p) for p in parts)
    dropped: list[str] = []
    shown: list[str] = []
    left = budget - used - 400
    for r in sorted(reads, key=lambda r: -r["ts"]):                 # newest read first
        nm = Path(r["path"]).name + ((" [sheet %s]" % r["sheet"]) if r["sheet"] else "")
        text = r["text"]
        if left >= MIN_READ_CHARS or (left > 0 and len(text) <= left):
            body = text[:left]
            cut = len(body) < len(text)
            shown.append("\n--- %s%s ---\n%s" % (nm, " (cut here: the rest of it is not in this block; read_document it again for the rest)" if cut else "", body))
            left -= len(body) + len(nm) + 40
        else:
            dropped.append(nm)
    parts.append("\nDOCUMENTS READ (newest first; the text as read_document returned it):" + ("".join(shown) if shown else " none carried"))
    if dropped:
        parts.append("\nREAD, TEXT NOT CARRIED (over this block's size budget; read_document them again before you use a figure from them): "
                     + ", ".join(dropped))
    text = "".join(parts)
    LAST.update(tokens=len(text) // CHARS_PER_TOKEN, dropped=list(dropped), reads=len(shown))
    return text
