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

b31 S81 (CRISSA_TALK_FACTS_IN_FORCE 0 | report | 1; code default and shipped value report): the documents' text above is the text as
the tool returned it, so a clause a later paper replaced (a lease's 3.3, replaced by the First Amendment's clause 5) stood in it with no
mark, and a talk turn told the User the replaced rule was right (READ-20261227-hg1, verdict 6). The fill marks such a clause from the job's
later-effect record by in_force_shown.note_earlier / note_later; this block asks the SAME functions, with the same pairing
(in_force_shown.paired under later_effect.scope of the job's records), and puts their bracket in front of the clause's line, in the same
form the fill's block prints it (bracket, a space, the line). No second marker, no new words. report: the text is as before and
LAST['would_mark'] lists what would be marked; 1: the bracket is in the text; 0: as before. CAN MISS: an amendment whose opening lines are
not among the reads (in_force_shown.ties needs them), a clause that a read cut off.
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
TALK_IN_FORCE_ENV = "CRISSA_TALK_FACTS_IN_FORCE"
DEFAULT_TOKENS = 6000
CHARS_PER_TOKEN = 4
MAX_AGE_S = 2 * 3600                 # as the review ledger keeps its events
MAX_READS = 24
READ_KEEP_CHARS = 8000               # what read_document returns at most
MIN_READ_CHARS = 700                 # a read shown at all is shown at least this long; else it is only named
CALC_RESULT_CHARS = 420
MAX_DELIVERABLES = 8
RECORD_KEEP_ROWS = 300                 # b31 S81 mend: the report record keeps this many rows 
RECORD_ITEMS = 40
_CELL_FILES = (".xlsx", ".xlsm", ".xls", ".ods", ".csv", ".tsv")
_LOCK = threading.RLock()
_READS: list[dict] = []
LAST = {"tokens": 0, "dropped": [], "reads": 0, "would_mark": [], "marked": 0, "worked_out": 0, "unmarked": [], "marking_ms": 0.0, "mode": "0"}      # what the last block held (tests and the log line read it)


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


def talk_in_force_mode(env=None) -> str:
    """(CRISSA_TALK_FACTS_IN_FORCE, code default report, b31 S81.) '0' | 'report' | '1'; any other value reads as report."""
    e = os.environ if env is None else env
    v = str(e.get(TALK_IN_FORCE_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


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
    LAST.update(tokens=0, dropped=[], reads=0, would_mark=[], marked=0, worked_out=0, unmarked=[], marking_ms=0.0, mode="0")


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
        key = (str(a.get("path")), str(a.get("sheet") or ""), a.get("page_start"), a.get("page_end"), a.get("part"), a.get("changes"))
        item = {"key": key, "path": str(a.get("path")), "sheet": str(a.get("sheet") or ""), "ts": now,
                "text": "\n".join(ln.rstrip() for ln in res.strip().splitlines() if ln.strip())[:READ_KEEP_CHARS]}
        with _LOCK:
            _READS[:] = [r for r in _READS if r["key"] != key] + [item]
            del _READS[:-MAX_READS]


def _project_folder_name(deal: str) -> str:
    """Case-folded project folder name immediately below 'Projects', or '' if not under Projects."""
    from pathlib import PurePath
    parts = PurePath(str(deal or "").replace("\\", "/")).parts
    for i, p in enumerate(parts):
        if p == "Projects" and i + 1 < len(parts):
            return parts[i + 1].strip().lower()
    return ""


def prune_to_deal(new_deal: str) -> int:
    """Drop reads in _READS belonging to a different project folder under Projects/. Returns how many were removed."""
    want = _project_folder_name(new_deal)
    if not want:
        return 0
    with _LOCK:
        before = len(_READS)
        _READS[:] = [r for r in _READS if not (_project_folder_name(r.get("path") or "") and _project_folder_name(r.get("path") or "") != want)]
        return before - len(_READS)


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
        from . import job_chain, open_loop_check
        loop = open_loop_check.state(rec) is not None          # b31 12-29: there an open row or a changed row is not a Not stated field
        w, n = [], []
        for f in rec.get("fields") or []:
            if not f.get("starred"):
                continue
            if loop and f.get("mark") not in ("worked", "missing") and str(f.get("value") or "") != job_chain.NOT_STATED:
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


def _records(deals: list, now: float) -> list[dict]:
    """The outputs folder's review records of this job (oldest first, the newest 60 files), as deliverables reads them."""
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
    return recs


def _order_of(key) -> float:
    """Where a read stands in its document: its part, else its first page, else 0 (reads of one document are laid in this order)."""
    for v in (key[4], key[2]):
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return 0.0


def in_force_marks(reads: list[dict], deals: list, now: float) -> tuple[list[dict], list[dict]]:
    """(b31 S81) (marks, reads_marked): the clause lines of the documents read that a later paper's clause names, from the job's later-effect
    record, with the fill's own bracket. marks = [{file, clause, kind 'earlier' | 'later', note}]; reads_marked = the reads, each with
    `marked`: its text with the bracket and a space in front of the clause's line (the form the fill's block prints: bracket, space, line).
    The pairing is in_force_shown.paired (the fill's), under later_effect.scope of the records the job kept (the newest record of a unit
    wins); the words are in_force_shown.note_earlier / note_later. Nothing here reads a word of the matter."""
    from . import in_force_shown as ifs, later_effect, review_call
    docs = [r for r in reads if not r.get("sheet") and Path(r["path"]).suffix.lower() not in _CELL_FILES]      # a spreadsheet's cells are not clauses (clause_spans leaves them out)
    if not docs or not ifs.on():
        return [], reads
    by_file: dict = {}
    for r in docs:
        by_file.setdefault(Path(r["path"]).name, []).append((_order_of(r["key"]), r["ts"], r))
    units: list[dict] = []
    for f, rows in by_file.items():
        kept: list[str] = []                                       # a read whose text lies inside another read of the same file (a whole read and its part 1) is not a second copy of the clauses
        for _n, _ts, r in sorted(rows, key=lambda x: (x[0], x[1])):
            lines = [ln for ln in str(r["text"]).splitlines()]
            while lines and (not lines[0].strip() or lines[0].lstrip().startswith("[Source:")):
                lines.pop(0)                                       # read_document's own header is not one of the document's opening lines
            body = "\n".join(lines)
            if any(body in k for k in kept):
                continue
            kept = [k for k in kept if k not in body] + [body]
            units.append({"file": f, "place": "part %d" % (len(units) + 1), "text": body})
    judged = later_effect.judged_map(_later_records(deals, now))
    spans = review_call.clause_spans(units)
    for f in spans:                                                # the same clause twice (overlapping reads) is one clause
        seen: set = set()
        spans[f] = [sp for sp in spans[f] if not ((sp.get("label"), sp.get("text")) in seen or seen.add((sp.get("label"), sp.get("text"))))]
    dates = review_call.doc_dates(units)
    ctx = (spans, dates, ifs.heads_of(spans))
    files = list(spans)
    marks: list[dict] = []
    unmarked: list[dict] = []
    want: dict = {}                                                # (file, label, the clause's first line) -> [note, ...] in front of that line
    def _firsts(f, lab, only=None):                                # the distinct first lines of the clauses of file f numbered lab (only: those whose text names `only`)
        out = []
        for sp in spans.get(f) or []:
            if sp.get("label") == str(lab).lower() and (only is None or ifs.names_clause(sp.get("text"), only)):
                fl = str(sp.get("text") or "").splitlines()[0].strip()
                if fl not in out:
                    out.append(fl)
        return out
    with later_effect.scope(judged):
        seen_later: set = set()
        for f in files:
            for lab in dict.fromkeys(sp["label"] for sp in spans[f] if sp.get("label")):
                chs = []
                for ch in ifs.paired(ctx, f, lab, None):
                    if (ch["later"], ch["clause"]) not in [(c["later"], c["clause"]) for c in chs]:
                        chs.append(ch)
                if not chs:
                    continue
                for ch in chs:
                    if (ch["later"], ch["clause"]) in seen_later:
                        continue                                   # the fill's block shows a later clause once, under the first clause that names it
                    seen_later.add((ch["later"], ch["clause"]))
                    n = ifs.note_later(lab, f, ch, dates)
                    fl = _firsts(ch["later"], ch["clause"], only=lab)
                    if len(fl) == 1:
                        marks.append({"file": ch["later"], "clause": ch["clause"], "kind": "later", "note": n})
                        want.setdefault((ch["later"], str(ch["clause"]).lower(), fl[0]), []).append(n)
                    else:
                        unmarked.append({"file": ch["later"], "clause": ch["clause"], "kind": "later", "why": "two clauses of this document are numbered %s and both name clause %s: which is meant cannot be told" % (ch["clause"], lab)})
                n = ifs.note_earlier(lab, chs, dates)
                fl = _firsts(f, lab)
                if len(fl) == 1:
                    marks.append({"file": f, "clause": lab, "kind": "earlier", "note": n})
                    want.setdefault((f, lab, fl[0]), []).append(n)
                else:
                    unmarked.append({"file": f, "clause": lab, "kind": "earlier", "why": "two clauses of this document are numbered %s: which one a later clause means cannot be told" % lab})
    LAST["unmarked"] = unmarked
    if not want:
        return [], reads
    out: list[dict] = []
    for r in reads:
        r = dict(r)
        if r.get("path") and Path(r["path"]).suffix.lower() not in _CELL_FILES and not r.get("sheet"):
            f = Path(r["path"]).name
            new_lines: list[str] = []
            for ln in str(r["text"]).splitlines():
                m = review_call._SIL_HEAD.match(ln)
                lab = m.group(1).lower() if m and ("." in m.group(1) or m.group(2)) else ""
                if lab and (f, lab, ln.strip()) in want:
                    ln = " ".join(want[(f, lab, ln.strip())]) + " " + ln.strip()
                new_lines.append(ln)
            r["marked"] = "\n".join(new_lines)
        out.append(r)
    return marks, out


def _later_records(deals: list, now: float) -> list[dict]:
    """The later-effect records of the job's review records, the newest record last (a unit's newest judgement wins)."""
    out: list[dict] = []
    for rec in sorted(_records(deals, now), key=lambda x: float(x.get("made_at") or 0)):
        out += [x for x in (rec.get("later_effect") or []) if isinstance(x, dict)]
    return out


def deliverables(deals: list, now: float | None = None) -> list[str]:
    """One line per deliverable of this job, from the outputs folder's records: not started (a template in the deal's folder nothing was
    filled from) / DRAFT written, check not run / check queued or running / held with N flags and their one-line reasons / CHECKED /
    APPROVED. The reason lines are whatever the check's record holds under last_flags (it degrades to the count)."""
    from . import review_stamp
    now = time.time() if now is None else now
    out_dir = _outputs_dir()
    recs = _records(deals, now)
    by_tpl: dict[str, dict] = {}
    for rec in recs:                                 # the newest record per template
        t = str(rec.get("template") or rec.get("output"))
        if t not in by_tpl or float(rec.get("made_at") or 0) >= float(by_tpl[t].get("made_at") or 0):
            by_tpl[t] = rec
    lines: list[str] = []
    running = _running_checks()
    for tpl, rec in by_tpl.items():
        name = str(rec["output"])
        base = re.sub(r"(?i)[-_ ](DRAFT|CHECKED|APPROVED)(?=\.[^.]+$)", "", name)
        have = {t: (out_dir / review_stamp.tag_name(base, t)).exists() for t in ("CHECKED", "APPROVED")} if out_dir else {}
        label = Path(tpl).stem.replace("_", " ").replace("-", " ")
        from . import open_loop_check                  # b31 12-29: a list the open loop wrote states its own check, not the row review's record
        st = open_loop_check.state(rec, out_dir) if out_dir else None
        kept = "; changed in conversation and kept as written: %s" % open_loop_check.rows_say(st[3]) if st and st[3] else ""
        if have.get("APPROVED"):
            lines.append("- %s: APPROVED copy written (%s)" % (label, review_stamp.tag_name(base, "APPROVED")))
        elif have.get("CHECKED"):
            lines.append("- %s: CHECKED copy written (%s); %s%s" % (label, review_stamp.tag_name(base, "CHECKED"),
                                                                "the check cleared every row" + kept if st else "the check traced every figure", _marks_line(rec)))
        else:
            flags = _reason_lines(rec)
            n = int(rec.get("reviews") or 0)
            if name in running:
                lines.append("- %s: DRAFT written (%s); the check is %s and has not finished%s" % (label, name, running[name], kept + _marks_line(rec)))
            elif st:
                how = {"open": "the check ran and left %d row%s open: %s" % (len(st[2]), "" if len(st[2]) == 1 else "s", open_loop_check.rows_say(st[2])),
                       "failed": "the check could not be made", "draft": "the check ran and did not clear it", "not run": "the check has not run yet",
                       "running": "the check has not finished", "checked": "the check cleared it and its checked copy is not there"}[st[0]]
                lines.append("- %s: DRAFT written (%s); %s, so it is NOT checked%s" % (label, name, how, kept + _marks_line(rec)))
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


def log_counts() -> dict:
    """What the bridge's job_facts log event adds for the last block: the brackets in the shown text and the ones worked out (nothing at 0)."""
    if LAST.get("mode", "0") == "0":
        return {}
    return {"marks": int(LAST.get("marked") or 0), "worked_out": int(LAST.get("worked_out") or 0)}


def _record_row(mode: str, marks: list, shown: int, ms: float) -> None:
    """(b31 S81 mend) The report-only record, kept like the judge's (<state home>/logs/talk-facts-in-force.jsonl): one row for each talk turn that
    had clauses to mark; the file and clause of each, never a word of a document (in Office not even the file name); cut back to
    RECORD_KEEP_ROWS rows when it grows."""
    try:
        from . import file_skill_call, local_docs
        office = bool(file_skill_call.office())
        p = Path(local_docs.HOME) / "logs" / "talk-facts-in-force.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        items = [dict({"kind": w["kind"], "clause": w["clause"]}, **({} if office else {"file": w["file"]})) for w in marks[:RECORD_ITEMS]]
        row = {"ts": round(time.time(), 1), "mode": mode, "worked_out": len(marks), "marked": shown, "ms": ms, "items": items}
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        lines = p.read_text(encoding="utf-8").splitlines()
        if len(lines) > RECORD_KEEP_ROWS:
            lines = lines[-RECORD_KEEP_ROWS:]
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.replace(tmp, p)
    except Exception:  # noqa: BLE001 - a record never costs a turn
        pass


def block(now: float | None = None, env=None) -> str:
    """The block for this turn's system text, or '' when nothing of a job is on record. Sets LAST."""
    if not on(env):
        return ""
    now = time.time() if now is None else now
    from . import review_ledger
    snap = review_ledger.snapshot()
    deals = [d for d in snap.get("deals") or [] if d]
    reads = _reads(set(deals), now)
    if reads:
        read_deals: list[str] = []
        read_pns: set[str] = set()
        for r in reads:
            dk = review_ledger.deal_key(review_ledger._resolved(str(r.get("path") or "")))
            if dk and dk not in read_deals:
                read_deals.append(dk)
            pn = _project_folder_name(r.get("path") or "")
            if pn:
                read_pns.add(pn)
        if not deals:
            deals = read_deals
        elif len(read_pns) == 1:
            active_pn = next(iter(read_pns))
            deal_pns = {_project_folder_name(d) for d in deals if _project_folder_name(d)}
            if deal_pns and active_pn not in deal_pns:
                deals = read_deals
    marks: list[dict] = []
    mode = talk_in_force_mode(env)
    LAST["unmarked"] = []
    ms = 0.0
    if reads and mode != "0":                       # b31 S81: a clause a later paper replaced is marked with the fill's own bracket (report: listed only)
        t0 = time.perf_counter()
        try:
            marks, marked_reads = in_force_marks(reads, deals, now)
            if mode == "1":
                reads = marked_reads
        except Exception:  # noqa: BLE001 - a marking error never costs a turn: the block goes on as before
            marks = []
            LAST["unmarked"] = []
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
    dl = deliverables(deals, now) if reads else []
    if not reads and not dl:                       # a lone calculation in ordinary chat is not a document job
        LAST.update(tokens=0, dropped=[], reads=0, would_mark=[], marked=0, worked_out=0, unmarked=[], marking_ms=0.0, mode="0")
        return ""
    budget = budget_chars(env)
    head = (" THE JOB IN HAND: the facts below were recorded by the bridge from what your tools returned in this conversation. They are "
            "the only record of this job. A figure, a file or a check that is not here has not been read, worked out, written or run: "
            "read it, calculate it or call the tool before you say it. Say what a deliverable's state is from its line here. "
            "The documents of this job are in this record and in the job's folder, not in long memory: for a figure or a term of this job use this record or read the document.")
    try:
        from . import open_loop, review_stamp
        if dl and review_stamp.marks_on():
            head += (" Say a deliverable's check state as its line states it (a draft, not checked, naming any open rows) until its line says CHECKED, then \"checked\". "
                     "For a status or check question ('is it checked?', 'what is left open?'), answer read-only from this record, job_status, or review_deliverable; never call fill_template unless the User explicitly asks to edit specific rows."
                     if open_loop.on() else
                     " Say a deliverable is \"a draft, not yet checked\" until its line says CHECKED, then \"checked\".")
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
        text = (r.get("marked") or r["text"]) if mode == "1" else r["text"]
        if left >= MIN_READ_CHARS or (left > 0 and len(text) <= left):
            body = text[:left]
            cut = len(body) < len(text)
            if cut and mode == "1" and marks:             # b31 S81 mend: a cut never splits a bracket or a clause line: it falls on the line boundary before
                nl = body.rfind("\n")
                body = body[:nl] if nl > 0 else ""
                if not body:
                    dropped.append(nm)
                    continue
            shown.append("\n--- %s%s ---\n%s" % (nm, " (cut here: the rest of it is not in this block; read_document it again for the rest)" if cut else "", body))
            left -= len(body) + len(nm) + 40
        else:
            dropped.append(nm)
    parts.append("\nDOCUMENTS READ (newest first; the text as read_document returned it):" + ("".join(shown) if shown else " none carried"))
    if dropped:
        parts.append("\nREAD, TEXT NOT CARRIED (over this block's size budget; read_document them again before you use a figure from them): "
                     + ", ".join(dropped))
    text = "".join(parts)
    shown_n = sum(text.count(n) for n in {w["note"] for w in marks}) if mode == "1" else 0      # the brackets IN the text the brain is shown
    LAST.update(tokens=len(text) // CHARS_PER_TOKEN, dropped=list(dropped), reads=len(shown), would_mark=marks,
                marked=shown_n, worked_out=len(marks), marking_ms=ms, mode=mode)
    if marks:
        _record_row(mode, marks, shown_n, ms)
    return text
