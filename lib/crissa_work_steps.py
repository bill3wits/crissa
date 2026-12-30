"""Work seen on screen (build 29 part P, slice 1): the step buffer and the step builder.

A SHARING MODE, off by default (CRISSA_WORK_ON_SCREEN=1 turns it on; kill = 0). The work itself runs at full speed,
exactly as without the mode. Each local tool step (list_documents, read_document, calculate, fill_template, the display
wrap-up) is also written here as one small STEP, and a display-sheet page (display/crissa-work.html, served at /work)
replays the steps at a calm pace with a pointer DRAWN INSIDE THE PAGE. Nothing here touches the real mouse, the desktop
or another program; nothing is written to disk; nothing leaves the machine; no sleep anywhere (the dwell is the page's).

CAPS (all stated, all tested):
  MAX_STEPS         200 steps in the buffer; a step past the cap is refused and counted (`dropped`), never silently kept.
  MAX_TEXT_CHARS    6000 characters of any one text in a payload (a document passage, a result line).
  MAX_ITEMS         80 items in any one list in a payload (files, fields).
  MAX_PAYLOAD_BYTES 24000 bytes for one step's whole payload (JSON); a payload over it loses its longest text first.
The buffer is cleared by a new job, by display clear and by the session clear (the conductor calls clear()).

Pure: no network, no file, no clock beyond the step's own `ts`. The conductor owns the routes; the bridge owns the send.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

SWITCH_ENV = "CRISSA_WORK_ON_SCREEN"
MAX_STEPS = 200
MAX_TEXT_CHARS = 6000
MAX_ITEMS = 80
MAX_PAYLOAD_BYTES = 24000
FIELDS = ("seq", "round", "tool", "title", "stage", "payload", "highlight", "source_ref", "flag", "ts")

NO_TEXT_LAYER = "Scanned image: no readable text layer. Nothing was read from this file."
_REFUSALS = ("works only for the person who is identified",)

_PHRASE = re.compile(
    r"\b(?:show|showing)\s+(?:me\s+)?(?:your|the)\s+work\b"
    r"|\bwalk\s+(?:me|us)\s+through\s+(?:it|this|that)\s+on\s+(?:the\s+)?screen\b"
    r"|\bwork\s+on\s+(?:the\s+)?screen\b"
    r"|\bshow\s+(?:me\s+)?(?:it\s+)?(?:your\s+)?work\s+on\s+(?:the\s+)?screen\b", re.I)


def enabled(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


AUTO_ENV = "CRISSA_WORK_ON_SCREEN_AUTO"


def auto_on(env=None) -> bool:
    """(14 Dec, his live run: 'I did not ask her to display ... should that display tool be automatic?') With the mode on, a
    document job started by the identified User arms the sheet by itself, no phrase. 0 = the phrase only, as before."""
    e = os.environ if env is None else env
    return enabled(e) and str(e.get(AUTO_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


# build 29 part S (EAR_BRIDGE_JOB_HOLD): what he really said, asked for the same thing
_WIDE = re.compile(
    r"\bshow\s+(?:me\s+)?(?:how|what)\s+you\s+(?:did|do|are\s+doing|work)\b"
    r"|\bshow\s+(?:me\s+)?(?:as|while)\s+you\s+(?:do|work)\b"
    r"|\bshow\s+(?:me\s+)?(?:it|that|this)\s+(?:on|with)\s+(?:the|your)\s+(?:screen|tool)\b"
    r"|\bshow\s+(?:me\s+)?(?:with|using)\s+your\s+tool\b"
    r"|\breplay\s+(?:your|the)\s+(?:work|steps|decision(?:\s+making)?)\b"
    r"|\bwalk\s+(?:me|us)\s+through\s+(?:it|this|that|what\s+you\s+did)\b"
    r"|\bshow\s+(?:me\s+)?your\s+(?:workflow|steps|process)\b", re.I)
_WIDE_JOB = re.compile(r"\bcan\s+you\s+show\s+me\b|\bshow\s+(?:me\s+)?how\s+you\b", re.I)          # only while a job is in hand


def heard(text: str, wide: bool = False, job: bool = False) -> bool:
    """The User asks to see the work: "show your work", "walk me through it on screen", "work on screen". wide (the job-hold
    switch) adds the phrases he really used; job adds "can you show me" while a job is in hand."""
    t = " ".join(str(text or "").split())
    if not t or len(t) > 600:
        return False
    if _PHRASE.search(t):
        return True
    return bool(wide and (_WIDE.search(t) or (job and _WIDE_JOB.search(t))))


def _cut(s, n=MAX_TEXT_CHARS) -> str:
    s = str(s if s is not None else "")
    return s if len(s) <= n else s[: n - 1] + "…"


def bound(obj, depth=0):
    """A payload value held to the caps: strings cut, lists cut, dicts bounded, anything odd turned to a short string."""
    if depth > 5:
        return _cut(obj, 200)
    if isinstance(obj, bool) or obj is None:
        return obj
    if isinstance(obj, (int, float)):
        return obj
    if isinstance(obj, str):
        return _cut(obj)
    if isinstance(obj, dict):
        return {_cut(k, 80): bound(v, depth + 1) for k, v in list(obj.items())[:MAX_ITEMS]}
    if isinstance(obj, (list, tuple)):
        return [bound(v, depth + 1) for v in list(obj)[:MAX_ITEMS]]
    return _cut(obj, 200)


def fit_payload(payload: dict) -> dict:
    """The payload under MAX_PAYLOAD_BYTES: the longest strings are shortened until it fits."""
    p = bound(payload if isinstance(payload, dict) else {})
    for _ in range(12):
        if len(json.dumps(p, ensure_ascii=False).encode("utf-8")) <= MAX_PAYLOAD_BYTES:
            return p
        longest, where = 0, None
        for k, v in p.items():
            if isinstance(v, str) and len(v) > longest:
                longest, where = len(v), k
        if where is None or longest < 400:
            break
        p[where] = _cut(p[where], max(200, longest // 2))
    if len(json.dumps(p, ensure_ascii=False).encode("utf-8")) > MAX_PAYLOAD_BYTES:
        p = {"note": "payload too large; cut"}
    return p


class Buffer:
    """The bounded in-memory step buffer. Thread-safe. Never touches a disk."""

    def __init__(self):
        self._lock = threading.Lock()
        self.clear()

    def clear(self) -> None:
        with getattr(self, "_lock", threading.Lock()):
            self._steps: list = []
            self._seq = 0
            self.dropped = 0
            self.job = 0
            self.opened = False       # the sheet was opened for this job

    def new_job(self) -> None:
        with self._lock:
            self._steps, self._seq, self.dropped, self.opened = [], 0, 0, False
            self.job += 1

    def add(self, step: dict) -> int | None:
        """One step in; its seq, or None when the buffer is full (counted in `dropped`)."""
        if not isinstance(step, dict):
            return None
        with self._lock:
            if len(self._steps) >= MAX_STEPS:
                self.dropped += 1
                return None
            self._seq += 1
            payload = step.get("payload")
            if str(step.get("stage")) == "template_fill" and isinstance(payload, dict):
                payload = dict(payload, fields=guess_sources(payload.get("fields") or [], self._steps))
            s = {
                "seq": self._seq,
                "round": int(step.get("round") or 0),
                "tool": _cut(step.get("tool"), 40),
                "title": _cut(step.get("title"), 160),
                "stage": _cut(step.get("stage"), 40),
                "payload": fit_payload(payload),
                "highlight": _cut(step.get("highlight"), 200),
                "source_ref": _cut(step.get("source_ref"), 200),
                "flag": _cut(step.get("flag"), 400),
                "ts": float(step.get("ts") or time.time()),
            }
            self._steps.append(s)
            return s["seq"]

    def since(self, after: int = 0) -> list:
        with self._lock:
            return [dict(s) for s in self._steps if s["seq"] > int(after or 0)]

    def view(self, after: int = 0) -> dict:
        with self._lock:
            n, d, j = len(self._steps), self.dropped, self.job
        return {"ok": True, "on": True, "job": j, "count": n, "dropped": d, "steps": self.since(after)}

    def __len__(self) -> int:
        with self._lock:
            return len(self._steps)


BUF = Buffer()


def clear() -> None:
    BUF.clear()


# --------------------------------------------------------------------------------------------------------------
# The step builder: a tool's own structured detail (never prose scraped) into one step
# --------------------------------------------------------------------------------------------------------------
def _refused(result: str) -> bool:
    r = str(result or "")
    return any(m in r for m in _REFUSALS)


def _name(p) -> str:
    return str(p or "").replace("\\", "/").rsplit("/", 1)[-1]


def _kv(args: dict) -> dict:
    """The inputs a calculation was given (short scalars and short lists), for the card."""
    out = {}
    for k, v in (args or {}).items():
        if k in ("label",) or v is None or v == "":
            continue
        if isinstance(v, (list, tuple)):
            out[str(k)] = ", ".join(str(x) for x in list(v)[:24])
        elif isinstance(v, (str, int, float, bool)):
            out[str(k)] = str(v)
    return out


def build_step(tool: str, args: dict, result: str, detail: dict | None, rnd: int = 0, ts: float | None = None):
    """One step for one finished tool call, or None when there is nothing to show (a refused call: a guest gets no step).
    `detail` is the small dict the tool handed over (local_docs / calculate_call / template_fill); the return string is
    only echoed as the tool's own line. A failed call still gets a plain 'note' step."""
    a = args if isinstance(args, dict) else {}
    d = detail if isinstance(detail, dict) else {}
    res = str(result or "")
    if _refused(res):
        return None
    base = {"round": rnd, "tool": tool, "ts": ts or time.time(), "highlight": "", "source_ref": "", "flag": ""}
    if tool == "list_documents":
        files = d.get("files") or []
        if not files and not d.get("ok"):
            return dict(base, title="List the documents", stage="note", payload={"message": res[:400]})
        return dict(base, title="Open the folder: %d file(s)" % len(files), stage="folder",
                    payload={"folder": d.get("folder", "documents"), "files": files})
    if tool == "read_document":
        fname = d.get("file") or _name(a.get("path"))
        if not d.get("ok"):
            return dict(base, title="Read %s" % (fname or "a document"), stage="note", payload={"message": res[:400]},
                        source_ref=fname, flag="Could not read %s" % fname if fname else "")
        if d.get("list_only"):
            return dict(base, title="Check %s" % fname, stage="meta", source_ref=fname, highlight=fname,
                        payload={"file": fname, "format": d.get("format"), "pages": d.get("pages"),
                                 "sheets": d.get("sheets"), "info": res[:300]})
        if d.get("no_text_layer"):
            return dict(base, title="Read %s" % fname, stage="scan_limit", source_ref=fname, highlight=fname,
                        flag="%s has no readable text layer; nothing was read from it." % fname,
                        payload={"file": fname, "format": d.get("format"), "pages": d.get("pages"),
                                 "message": NO_TEXT_LAYER})
        stage = "table" if d.get("format") in ("xlsx", "csv", "tsv") else "doc"
        where = fname
        if d.get("page_start"):
            where += " p.%s" % d["page_start"] + ("-%s" % d["page_end"] if d.get("page_end") not in (None, d["page_start"]) else "")
        if d.get("sheet"):
            where += " [%s]" % d["sheet"]
        return dict(base, title="Read %s" % where, stage=stage, source_ref=where, highlight=fname,
                    payload={"file": fname, "format": d.get("format"), "pages": d.get("pages"),
                             "sheets": d.get("sheets"), "sheet": d.get("sheet"), "page_start": d.get("page_start"),
                             "page_end": d.get("page_end"), "text": d.get("text", ""), "truncated": bool(d.get("truncated"))})
    if tool == "calculate":
        if not d.get("ok"):
            return dict(base, title="Calculate", stage="note", payload={"message": res[:400]})
        verdict = d.get("verdict") or ""
        kind = "fail" if re.search(r"\b(BELOW|ABOVE)\b", verdict) else ("pass" if verdict else "")
        return dict(base, title="Calculate: %s" % (d.get("label") or d.get("action") or "result"), stage="calc",
                    flag=(verdict if kind == "fail" else ""),
                    payload={"action": d.get("action"), "label": d.get("label"), "inputs": d.get("inputs") or {},
                             "formula": d.get("formula") or "", "result": res[:600], "headline": d.get("headline") or "",
                             "verdict": verdict, "verdict_kind": kind})
    if tool == "fill_template":
        tname = d.get("template") or _name(a.get("template_path"))
        if d.get("inspect_only") and d.get("ok"):
            return dict(base, title="Inspect template %s" % tname, stage="template_inspect", source_ref=tname,
                        payload={"template": tname, "fields": d.get("placeholders") or []})
        if not d.get("written"):
            return dict(base, title="Fill template %s" % tname, stage="note", payload={"message": res[:600]},
                        flag="Nothing was written: %s" % res[:200] if res else "")
        missing = d.get("missing") or []
        return dict(base, title="Fill template: %s" % (d.get("output") or tname), stage="template_fill",
                    source_ref=d.get("output") or "",
                    flag=("Still unfilled: %s" % ", ".join(missing)) if missing else "",
                    payload={"template": tname, "output": d.get("output"), "filled": d.get("filled"),
                             "found": d.get("found"), "missing": missing, "fields": d.get("fields") or [],
                             "banner": d.get("banner") or ""})
    if tool == "review_deliverable":
        dname = d.get("deliverable") or _name(a.get("deliverable"))
        if not d.get("ok"):
            return dict(base, title="Review %s" % (dname or "a file"), stage="note", payload={"message": res[:600]})
        flags = [str(x)[:300] for x in (d.get("flags") or [])][:20]
        return dict(base, title="Review: %s" % dname, stage="review", source_ref=dname,
                    flag=("%d problem%s: %s" % (len(flags), "" if len(flags) == 1 else "s", flags[0])) if flags else "",
                    payload={"deliverable": dname, "verdict": d.get("verdict") or "", "flags": flags,
                             "traced": d.get("traced"), "figures": d.get("figures"), "stamp": d.get("stamp") or "",
                             "checked_file": d.get("checked_file") or "",
                             "rows": [{"field": r.get("field"), "value": r.get("value"), "status": r.get("status"),
                                       "where": r.get("where")} for r in (d.get("rows") or [])][:MAX_ITEMS]})
    if tool == "open_check":                               # b31 12-29: where the check after the work stands (the job's own word for it)
        dname = d.get("deliverable") or _name(a.get("deliverable"))
        state = str(d.get("state") or "")
        why = str(d.get("why") or "")[:300]
        rows = [str(k).replace("_", " ")[:80] for k in (d.get("open_rows") or [])][:MAX_ITEMS]
        titles = {"pending": "Check not made yet", "not_made": "Check not made", "open": "Check made: rows open", "passed": "Check passed"}
        if state not in titles:
            return None
        flag = ""
        if state == "not_made":
            flag = "The check could not be made: %s. The file stays a draft." % (why or "no reason was given")
        elif state == "open":
            flag = "The check left %d row%s open%s. The file stays a draft." % (len(rows), "" if len(rows) == 1 else "s", (": " + ", ".join(rows[:8])) if rows else "")
        return dict(base, title="%s: %s" % (titles[state], dname), stage="check", source_ref=dname, flag=flag,
                    payload={"deliverable": dname, "state": state, "why": why, "open_rows": rows, "checked_file": d.get("checked_file") or ""})
    if tool == "skill":                                    # 14 Dec live run 2: a skill read inside a job is one step, never a page
        sk = str(a.get("name") or "")[:60]
        if not sk or res.startswith("NOT DONE"):
            return None
        return dict(base, title="Reading the skill: %s" % sk, stage="note",
                    payload={"message": "Reading the written steps of the skill %s to follow them. Nothing is put on the sheet." % sk})
    if tool == "display":
        what = str(a.get("what") or "")
        if what == "clear" or not res.startswith("shown"):
            return None
        return dict(base, title="Wrap-up: %s" % (str(a.get("title") or "summary")[:80]), stage="display",
                    payload={"title": str(a.get("title") or ""), "text": str(a.get("text") or "")})
    return None


def guess_sources(fields: list, earlier: list) -> list:
    """For each filled field {name, value}, a plain source tag when the value appears word for word in an earlier read
    step ('<file>') or in an earlier calculation's result ('calculate #<seq>'); else ''. A literal match, never a guess."""
    out = []
    for f in fields or []:
        val = str((f or {}).get("value") or "").strip()
        src = str((f or {}).get("source") or "")              # a source the step itself names (a fill job's record) is not guessed over
        if not src and len(val) >= 3 and val.lower() not in ("not stated", "n/a"):
            for s in earlier or []:
                p = s.get("payload") or {}
                if s.get("stage") in ("doc", "table") and val in str(p.get("text") or ""):
                    src = s.get("source_ref") or p.get("file") or ""
                    break
                if s.get("stage") == "calc" and val in str(p.get("result") or ""):
                    src = "calculate #%s" % s.get("seq")
                    break
        out.append(dict(f, source=src or str((f or {}).get("source") or "")))
    return out
