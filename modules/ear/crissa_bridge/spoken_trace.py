"""A SPOKEN ANSWER IN AN OPEN DOCUMENT JOB IS TRACED, figure by figure, before the voice has the rest (b30, 12-18, saycheck).

THE CAUSE IT REMOVES: the written deliverable is traced figure by figure (review_call), but what she SAYS about it was never checked.
In about 1 script in 8 the brain said a figure from memory ("$9.4 million", no calculation anywhere) or described a calculation wrongly
("two vacant units ... $39,000 a year": $39,000 is ONE unit's rent), and in 2 of 19 runs it called the CHECKED copy "the approved
copy". The block of working facts (job_facts) lowered those, a rule in a paragraph cannot end them. This is the gate: code, not a
second model call.

WHAT IT DOES, at the end of a turn of an open document job (a document was read in this session):
  1. every money / percent / ratio / count figure in the reply is traced with review_call's own tracer (the same number rule,
     review_call.same_figure) against, in this order: the documents the job read (reopened from the files, cached), the calculations
     recorded (their results AND their inputs), the User's own words in this conversation, and what this session's tools returned
     (note_ran: a check's "41 figures", a folder's "7 files"). A spoken figure is a figure as people say it: "about 1.2 times" traces to
     1.199, "$553 thousand" to 552,800, "roughly 92 percent" to 91.67 (the rounding rule is review_call's `_same`: the shorter
     precision, two significant digits at least). A difference or a sum of two traced figures traces too (arithmetic that is right
     cannot be a figure from memory); a ratio never does (review_call's own limit).
  2. the state words: "approved" is said of an APPROVED copy only, "checked" of a CHECKED (or APPROVED) copy only (job_facts.deliverables
     is the record).
  3. a figure that traces to a calculation, in a sentence that counts things ("both units", "all three") is a SCOPE row: the words may
     not describe what was computed (code cannot see that; it can carry the calculation's own label and inputs back to the brain).
  4. ONE repair round (mode on): the brain is handed its own draft, the figures nothing stands behind with the nearest real figures, the
     calculations run with their inputs, and the state record; it runs calculate or restates from the record. The repaired reply is
     traced again; a figure still untraced is spoken marked "my estimate, not from the documents" and the row is logged. A wrong state
     word is replaced by code. Never silence, never a second round.
SWITCH CRISSA_SPOKEN_TRACE = off | report | on. Shipped `report` (a new gate is armed report-only): it logs what it WOULD have repaired and
changes nothing she says. Office mode: the log row carries counts only (the bridge's office_clean.redact turns every string outside its
safe keys into a length mark; the row is built so that no figure or sentence sits under a safe key).
WHAT IT CANNOT SEE: a figure in a document that is the wrong one for the sentence ("$573,000" is in the memo, but it is the memo's NOI, not
the T-12's: the label is not checked here); a wrong formula; a count word ("two") beside a figure of one unit's rent when the
sentence has no cue word (SCOPE catches only the cued sentences, and only asks for a restatement); a figure in a clause the voice has
already said (the first clause is held, when it carries a figure or a state word, while the mode is `on`: ear_bridge `_kick`).
"""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

from . import review_call, review_ledger

SWITCH_ENV = "CRISSA_SPOKEN_TRACE"
SCOPE_ENV = "CRISSA_SPOKEN_TRACE_SCOPE"       # 1: a counted sentence over a calculated figure ("both units") is itself a reason to repair (default 0: logged only)
MAX_AGE_S = 2 * 3600
MAX_RESULTS = 40
RESULT_KEEP = 12000
NEAREST = 3
MARK = "my estimate, not from the documents"
_LOCK = threading.RLock()
_RESULTS: list[dict] = []                   # what this session's tools returned: {name, text, ts}
_FILE_CACHE: dict = {}                      # (path, sheet, pages, mtime) -> [index rows]
LAST: dict = {}                             # the last trace (tests and the log row read it)


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get(SWITCH_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off", ""):
        return "off"
    if v in ("1", "true", "yes", "on"):
        return "on"
    return "report"


def scope_repairs(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SCOPE_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def clear() -> None:
    with _LOCK:
        _RESULTS.clear()
        _FILE_CACHE.clear()
    LAST.clear()


def _args(c: dict) -> dict:
    import json
    a = (c or {}).get("args")
    if isinstance(a, str):
        try:
            a = json.loads(a or "{}")
        except ValueError:
            a = {}
    return a if isinstance(a, dict) else {}


def note_ran(ran: list, now: float | None = None) -> None:
    """The round's finished calls: every result is kept (bounded, 2 hours) as a place a spoken figure may trace to."""
    if mode() == "off":
        return
    now = time.time() if now is None else now
    for c in ran or []:
        res = str((c or {}).get("result") or "")
        name = str((c or {}).get("name") or "")
        if not res.strip() or name in ("recall",):
            continue
        with _LOCK:
            _RESULTS.append({"name": name, "text": res[:RESULT_KEEP], "ts": now})
            _RESULTS[:] = [r for r in _RESULTS if now - r["ts"] <= MAX_AGE_S][-MAX_RESULTS:]


# ------------------------------------------------------------------ the figures of a spoken reply
_PERCENT = re.compile(r"(?<=\d)\s*(?:percent|per cent|percentage points?)\b", re.I)
_TIMES = re.compile(r"(?<=\d)\s*(?:times|x)\b(?!\w)", re.I)
_SKIP_AFTER = re.compile(r"^\s*[-\s]*(?:seconds?|secs?|minutes?|mins?|hours?|words?|characters?|pages?|years?-old|ms|am|pm|a\.m\.|p\.m\.)\b", re.I)
_SKIP_BEFORE = re.compile(
    r"(?:\b(?:units?|suites?|apartments?|apt|rooms?|sections?|clauses?|articles?|schedules?|exhibits?|pages?|rows?|columns?|lines?|items?|"
    r"steps?|turns?|tabs?|sheets?|number|no\.?|part|chapter|verse|ID|version|build)\s*|#\s*)(?:[\d,]+\s*(?:,|and|or|&|to|-)\s*)*$", re.I)
_BARE_PERCENT_WORDS = re.compile(r"occupan|vacan|yield|margin|ltv|cash-on-cash|cash on cash|return|growth|rate|cap rate|coverage|haircut", re.I)
_HEDGE = re.compile(r"\b(?:about|around|roughly|nearly|almost|approximately|some|just under|just over|close to)\s*(?:a\s+|an\s+)?[$]?\s*$", re.I)
HEDGE_TOL = 0.05                                          # a hedged one-digit figure ("about $5,000") may be this far from a calculation's figure
_SCOPE_CUE = re.compile(r"\b(?:both|two|three|four|five|six|all|each|every|either)\b(?:\s+\w+){0,2}?\s+(?:units?|leases?|tenants?|buildings?|loans?|"
                        r"properties|floors?|apartments?|suites?|spaces?|deals?|notes?|tranches)\b", re.I)


def _norm_spoken(text: str) -> str:
    t = _PERCENT.sub("%", str(text or ""))
    t = _TIMES.sub("x", t)
    return t


def money_suffix(raw: str) -> bool:
    return bool(re.search(r"(?:million|thousand|billion|[kmb])\s*$", str(raw), re.I))


def figures(text: str) -> list[dict]:
    """The figures of a spoken reply worth tracing: [{v, d, raw, start, end, kind}] (positions in the normalised text, returned too)."""
    t = _norm_spoken(text)
    out = []
    for v, d, raw, s, e in review_call.numbers_pos(t):
        if raw.endswith(","):                                # the reader's pattern takes a following comma into the number
            raw, e = raw.rstrip(","), e - (len(raw) - len(raw.rstrip(",")))
        digits = re.sub(r"\D", "", raw)
        if review_call.year_like(raw.strip("$ ")):
            continue
        before, after = t[max(0, s - 40):s], t[e:e + 24]
        if _SKIP_AFTER.match(after) or _SKIP_BEFORE.search(before.rstrip("$ ")):
            continue
        head = t[max(0, s - 3):s]
        money = "$" in head or bool(re.search(r"\b(?:million|thousand|billion|k|m|b)\b", raw, re.I))
        pct = "%" in raw or t[e:e + 1] == "%"
        ratio = raw.lower().endswith("x")
        isint = "." not in raw
        if not (money or pct or ratio):
            if isint and len(digits) < 2:
                continue                                    # one digit with no mark: "three things" is not a figure
            if isint and abs(v) in review_call.UNIT_CONSTANTS:
                continue                                    # 12, 24, 30, 100 ...: a calendar / divisor number
            if isint and len(digits) == 2 and not re.match(r"^\s*(?:-\s*)?(?:units?|doors?|keys?|files?|documents?|figures?|fields?|"
                                                           r"flags?|problems?|leases?|tenants?|buildings?|days?|months?|loans?)", after, re.I):
                continue                                    # a two-digit number is a figure only when a count noun follows it
        if isint and not money_suffix(raw) and abs(v) >= 1000 and digits.rstrip("0") != digits:
            d = -(len(digits) - len(digits.rstrip("0")))      # "$6,234,800" is said to the hundred: its trailing zeros are rounding
        kind = "money" if money else "percent" if pct else "ratio" if ratio else "count" if isint else "decimal"
        sig = len(digits.strip("0")) if isint else len(digits)
        out.append({"v": v, "d": d, "raw": raw, "start": s, "end": e, "kind": kind, "digits": len(digits),
                    "hedged": bool(_HEDGE.search(t[max(0, s - 24):s])) and sig <= 1})
    return out


def _sentences(text: str) -> list[tuple[int, int]]:
    spans, i = [], 0
    for m in re.finditer(r"[.!?]+[\"')\]]*(?=\s|$)", text):
        if re.search(r"\d$", text[max(0, m.start() - 1):m.start()]) and re.match(r"\s*\d", text[m.end():m.end() + 2]):
            continue                                        # a decimal point is not a sentence end
        spans.append((i, m.end()))
        i = m.end()
    if i < len(text.rstrip()):
        spans.append((i, len(text)))
    return spans


# ------------------------------------------------------------------ the places a figure may trace to
def _index_of(units: list[dict]) -> list[tuple]:
    rows = []
    for u in units:
        for v, d, raw, _s, _e in review_call.numbers_pos(u.get("text", "")):
            rows.append((v, d, raw, str(u.get("file", "")), str(u.get("place", ""))))
    return rows


def _file_index(ev: dict) -> list[tuple]:
    p, err = review_call.resolve_readable_file(str(ev.get("path") or ""), roots=None, read_outputs=True)
    if err or p is None:
        return []
    try:
        mt = p.stat().st_mtime
    except OSError:
        return []
    key = (str(p), str(ev.get("sheet") or ""), ev.get("page_start"), ev.get("page_end"), mt)
    with _LOCK:
        hit = _FILE_CACHE.get(key)
    if hit is not None:
        return hit
    try:
        units, _notes = review_call.source_units([ev])
    except Exception:  # noqa: BLE001
        units = []
    rows = _index_of(units)
    with _LOCK:
        _FILE_CACHE[key] = rows
        while len(_FILE_CACHE) > 40:
            _FILE_CACHE.pop(next(iter(_FILE_CACHE)))
    return rows


def _checked_rows(now: float) -> list[tuple]:
    """The figures of the job's CHECKED / APPROVED copies: the check traced every one of them (a stamped copy is evidence; a DRAFT is not)."""
    try:
        from . import template_fill
        out_dir = template_fill.output_dir()
    except Exception:  # noqa: BLE001
        return []
    rows: list[tuple] = []
    try:
        files = [p for p in Path(out_dir).iterdir() if p.is_file() and re.search(r"-(?:CHECKED|APPROVED)(?:-\d+)?\.(?:xlsx|docx)$", p.name)]
    except OSError:
        return []
    for p in sorted(files, key=lambda q: q.stat().st_mtime)[-6:]:
        try:
            mt = p.stat().st_mtime
        except OSError:
            continue
        if now - mt > MAX_AGE_S:
            continue
        key = ("checked", str(p), mt)
        with _LOCK:
            hit = _FILE_CACHE.get(key)
        if hit is None:
            try:
                hit = _index_of(review_call.units_of(p, {}))
            except Exception:  # noqa: BLE001
                hit = []
            with _LOCK:
                _FILE_CACHE[key] = hit
        rows.extend(hit)
    return rows


def _result_units(now: float) -> list[dict]:
    out = []
    with _LOCK:
        rs = [dict(r) for r in _RESULTS if now - r["ts"] <= MAX_AGE_S]
    for r in rs:
        for ln in r["text"].splitlines():
            for cell in (ln.split("|") if "|" in ln else [ln]):
                if cell.strip():
                    out.append({"file": "the %s result" % (r["name"] or "tool"), "place": "this session", "text": cell})
    return out


_MARKER = "[Record kept by the bridge for this job"


def _his_words_on() -> bool:
    from . import todo_carry                      # EAR_BRIDGE_READ_HIS_WORDS (12-19): the length note is not his words either
    return todo_carry.his_words_on()


def user_words(user_text: str, messages: list | None) -> str:
    """The User's own words in this conversation: this turn's, and the User's messages in the request (the bridge's record block, which
    rides at the end of the last of them, is cut off: it is not the User's)."""
    parts = [str(user_text or "")]
    for m in messages or []:
        if (m or {}).get("role") == "user":
            c = (m or {}).get("content")
            c = c if isinstance(c, str) else " ".join(str(x.get("text", "")) for x in (c or []) if isinstance(x, dict))
            parts.append(c.split(_MARKER)[0].split("[Bridge note:")[0] if _his_words_on() else c.split(_MARKER)[0])
    return "\n".join(parts)


class Sources:
    """Everything a spoken figure may trace to, and what is true of the job's files."""

    def __init__(self, user_text: str = "", messages: list | None = None, now: float | None = None, env=None):
        now = time.time() if now is None else now
        snap = review_ledger.snapshot_all()
        self.reads = snap["reads"]
        self.calcs = snap["calcs"]
        self.doc_rows: list[tuple] = []
        self.checked_rows: list[tuple] = []
        for ev in self.reads:
            self.doc_rows.extend(_file_index(ev))
        self.result_rows = _index_of(_result_units(now))
        self.calc_out: list[tuple] = []
        self.calc_in: list[tuple] = []
        for i, c in enumerate(self.calcs, 1):
            a = c.get("args") or {}
            lab = "calculation %d (%s)" % (i, a.get("label") or a.get("action") or "calculation")
            for v, d, raw in review_call.numbers(str(c.get("result") or "")):
                self.calc_out.append((v, d, raw, lab, "its result"))
            for v, d, raw in review_call.calc_inputs(a):
                self.calc_in.append((v, d, raw, lab, "its input"))
        self.checked_rows = _checked_rows(now)
        self.user_rows = [(v, d, raw, "the User's words", "this conversation")
                          for v, d, raw in review_call.numbers(user_words(user_text, messages))]
        self.deliverables = _deliverable_lines(self.reads, now)
        self.state = state_of(self.deliverables)

    def open(self) -> bool:
        return bool(self.reads)

    def trace(self, f: dict) -> tuple[str, str, tuple]:
        """('doc' | 'checked' | 'calc' | 'user' | 'result' | '', where, (value, decimals, raw) of the source figure) for one figure: the first place
        that holds it."""
        v, d, raw = f["v"], f["d"], f["raw"]
        for tag, rows in (("doc", self.doc_rows), ("checked", self.checked_rows), ("calc", self.calc_out), ("calc", self.calc_in), ("user", self.user_rows),
                          ("result", self.result_rows)):
            for s, sd, sraw, file, place in rows:
                if review_call.same_figure(v, d, raw, s, sd, sraw):
                    return tag, "%s, %s" % (file, place), (s, sd, sraw)
        if f.get("hedged") and f["v"]:                         # "about $5,000" is a calculation's 5,175 said roughly: a calculation's figure, never a document's
            for tag, rows in (("calc", self.calc_out), ("calc", self.calc_in), ("checked", self.checked_rows)):
                for s, sd, sraw, file, place in rows:
                    if s and abs(abs(f["v"]) - abs(s)) <= HEDGE_TOL * abs(s):
                        return tag, "%s, %s" % (file, place), (s, sd, sraw)
        return "", "", ()

    def nearest(self, f: dict, n: int = NEAREST) -> list[str]:
        """The closest figures on record (same kind of magnitude), each with where it is: what the brain may restate from."""
        v = abs(f["v"])
        if v == 0:
            return []
        best: dict[float, tuple] = {}
        for rows in (self.calc_out, self.doc_rows, self.user_rows):
            for s, sd, sraw, file, place in rows:
                if s and 0.2 <= abs(s) / v <= 5 and (("%" in sraw) == (f["kind"] == "percent") or f["kind"] != "percent"):
                    key = round(abs(s), 6)
                    dist = abs(abs(s) - v) / v
                    if key not in best or dist < best[key][0]:
                        best[key] = (dist, sraw, file, place)
        return ["%s (%s, %s)" % (sraw, file, place) for _d, sraw, file, place in sorted(best.values())[:n]]


def _deliverable_lines(reads: list, now: float) -> list[str]:
    if not reads:
        return []
    try:
        from . import job_facts
        deals = [d for d in {e.get("deal", "") for e in reads} if d]
        return job_facts.deliverables(deals, now)
    except Exception:  # noqa: BLE001
        return []


def state_of(lines: list[str]) -> dict:
    """What is true of the job's files, from job_facts.deliverables' lines: {'checked': bool, 'approved': bool, 'any': bool}."""
    approved = any("APPROVED copy written" in ln for ln in lines)
    checked = approved or any("CHECKED copy written" in ln for ln in lines)
    return {"approved": approved, "checked": checked, "any": bool(lines)}


# ------------------------------------------------------------------ the state words
_APPROVED = re.compile(r"\b(?:the|this|that|your|our|its|beside the|and the) approved (?:copy|version|file|summary|memo|workbook|document|draft|one)\b|"
                       r"\b(?:is|was|been|it's|its|that's|are|now|and) (?:now |already )?approved\b", re.I)
_CHECKED = re.compile(r"\b(?:the|this|that|your|our|its|beside the|and the) checked (?:copy|version|file|summary|memo|workbook|document|one)\b|"
                      r"\b(?:is|was|been|it's|its|that's|are|now|and) (?:now |already |all )?checked\b", re.I)
_NEGATED = re.compile(r"(?:\bnot|n't|\bnever|\bno longer|\bun|\bwithout|\buntil|\bonce|\bwhen|\bbefore|\bif|\bonly becomes?|\bbecomes?|\bto be|\bto get)\W+(?:\w+\W+){0,3}$", re.I)


def _claims(rx, text: str):
    """The matches that CLAIM a state: not 'has not been checked yet', not 'once it is approved', not 'it only becomes an approved copy'."""
    for m in rx.finditer(text):
        before, after = text[max(0, m.start() - 40):m.start()], text[m.end():m.end() + 12]
        if _NEGATED.search(before) or re.match(r"\s+yet\b", after, re.I):
            continue
        yield m


def wrong_states(text: str, state: dict) -> list[dict]:
    """State words the records do not show: 'approved' with no APPROVED copy; 'checked' with no CHECKED copy (only when the job has files).
    A claim only: a negation ('has not been checked yet') or a condition ('once it is approved') is a true sentence."""
    out = []
    if not state.get("any"):
        return out
    if not state.get("approved"):
        for m in _claims(_APPROVED, text):
            out.append({"word": "approved", "at": m.start(), "end": m.end(), "text": m.group(0)})
    if not state.get("checked"):
        for m in _claims(_CHECKED, text):
            out.append({"word": "checked", "at": m.start(), "end": m.end(), "text": m.group(0)})
    return out


def fix_state_words(text: str, state: dict) -> str:
    """By code, what the brain did not repair: a claimed 'approved copy' becomes 'checked copy' when a CHECKED copy exists, else 'draft'
    (only the claims wrong_states finds, never a condition or a negation). A 'checked' with no CHECKED copy is left (only the brain can
    restate it); the row is logged."""
    if not (state.get("any") and not state.get("approved")):
        return text
    word = "checked" if state.get("checked") else "draft"
    out, last = [], 0
    for st_ in sorted((x for x in wrong_states(text, state) if x["word"] == "approved"), key=lambda x: x["at"]):
        seg = text[st_["at"]:st_["end"]]
        seg = re.sub(r"\bapproved\b", word, seg, flags=re.I)
        if word == "draft":
            seg = re.sub(r"\b(is|was|been|it's|its|that's|are|now|and) (now |already )?draft\b", r"\1 \2only a draft", seg, flags=re.I)
        out.append(text[last:st_["at"]] + seg)
        last = st_["end"]
    return "".join(out) + text[last:]


# ------------------------------------------------------------------ the trace of one reply
def trace_reply(text: str, src: Sources) -> dict:
    """{'figures': [row], 'untraced': [row], 'states': [..], 'scope': [..]}. A row: figure fields + 'status' (doc / calc / user / result /
    derived / untraced), 'where', 'sentence'."""
    t = _norm_spoken(text)
    figs = figures(text)
    spans = _sentences(t)
    rows = []
    for f in figs:
        sent = next((t[a:b] for a, b in spans if a <= f["start"] < b), t)
        tag, where, srow = src.trace(f)
        if not tag and f["kind"] == "decimal" and _BARE_PERCENT_WORDS.search(sent):
            g = dict(f, raw=f["raw"] + "%", kind="percent")
            tag, where, srow = src.trace(g)
        if not tag and f["kind"] == "money" and 0 < abs(f["v"]) < 1000 and "." in f["raw"] and not money_suffix(f["raw"]):
            mult = _unit_in(sent)                         # "$6.14 million instead of $6.24": the unit said once covers the pair
            if mult:
                tag, where, srow = src.trace(dict(f, v=f["v"] * mult, d=f["d"] - (len(str(int(mult))) - 1)))
        rows.append(dict(f, status=tag or "untraced", where=where, sentence=sent.strip(), src=srow))
    pool = [r["src"] for r in rows if r["status"] != "untraced" and r["src"]] + \
           [(v, d, raw) for v, d, raw, _a, _b in src.calc_out + src.user_rows + src.calc_in]
    for r in rows:
        if r["status"] == "untraced":
            near = [x["src"] for x in rows if x["sentence"] == r["sentence"] and x["status"] not in ("untraced", "derived") and x["src"]]
            dv = derived(r["v"], r["d"], pool, near)
            if dv:
                r["status"], r["where"] = "derived", dv
    untraced = [r for r in rows if r["status"] == "untraced"]
    scope = []
    for r in rows:
        if r["status"] in ("calc", "derived") and _SCOPE_CUE.search(r["sentence"]):
            scope.append(r)
    return {"figures": rows, "untraced": untraced, "states": wrong_states(text, src.state), "scope": scope}


def _unit_in(sentence: str) -> float:
    m = re.search(r"\d\s*(million|thousand|billion|[mkb])\b", sentence, re.I)
    return {"million": 1e6, "m": 1e6, "thousand": 1e3, "k": 1e3, "billion": 1e9, "b": 1e9}.get(m.group(1).lower(), 0.0) if m else 0.0


def derived(v: float, d: int, pool: list, near: list | None = None) -> str:
    """'a - b' / 'a + b' when v is the difference or the sum of two DIFFERENT source figures: arithmetic that is right is not a figure from
    memory. Never a ratio (review_call's own rule: a ratio of two of thirty figures clears almost any figure). TWO TIERS, because a
    difference of two big figures lands near almost any rounded number: (1) the figure is EXACT (said to the unit: 459, 21,000, 20,200)
    and equals the difference or sum of two figures of the whole pool; (2) the figure is rounded as people speak ('about $5,200' for 5,175)
    and both operands are figures of the SAME sentence (`near`), and it is not rounded coarser than the thousand."""
    def pairs(src_list):
        ps, seen = [], set()
        for p in src_list:                                # SOURCE figures (as the documents / calculations show them), not spoken ones
            if abs(p[0]) >= 1 and round(abs(p[0]), 6) not in seen and not review_call.rounds_to(abs(v), d, abs(p[0]), p[1]):
                seen.add(round(abs(p[0]), 6))
                ps.append(p)
        ps = ps[:80]
        for i, a in enumerate(ps):
            for b in ps[i + 1:]:
                for sign, val in (("-", abs(abs(a[0]) - abs(b[0]))), ("+", abs(a[0]) + abs(b[0]))):
                    yield a, b, sign, val
    exact_d = 0 if float(v).is_integer() else max(d, 0)
    sig = len(re.sub(r"\D", "", "%.*f" % (exact_d, abs(v))).strip("0"))
    for a, b, sign, val in (pairs(pool) if sig >= 3 else []):       # a round number (6,000; 21,000) is the difference of some two figures by chance
        if val and abs(abs(v) - val) <= 0.5 * 10 ** (-exact_d) + 1e-9:
            hi, lo = (a, b) if abs(a[0]) >= abs(b[0]) else (b, a)
            return "%s %s %s" % (hi[2], sign, lo[2])
    if d >= -3:
        for a, b, sign, val in pairs(near or []):
            if val and review_call.rounds_to(abs(v), d, val, 9):
                hi, lo = (a, b) if abs(a[0]) >= abs(b[0]) else (b, a)
                return "%s %s %s" % (hi[2], sign, lo[2])
    return ""


# ------------------------------------------------------------------ the repair note and the estimate mark
def repair_note(tr: dict, src: Sources) -> str:
    """What the brain is told: facts and what to do (no list of banned words)."""
    lines = ["[Record check by the bridge, not words the User said.] Your draft reply is spoken aloud, and the bridge checked it against what "
             "this job read, calculated and wrote."]
    if tr["untraced"]:
        lines.append("These figures in your draft are in no document read, no calculation run and nothing the User said:")
        for r in tr["untraced"][:6]:
            near = src.nearest(r)
            lines.append("- %s (in: \"%s\")%s" % (r["raw"], r["sentence"][:140],
                                                   ("; the closest figures on record: " + "; ".join(near)) if near else ""))
        lines.append("Run calculate with the source figures to get each one, or say the sentence from the record without that figure.")
    if tr["states"]:
        have = ("APPROVED" if src.state.get("approved") else "CHECKED" if src.state.get("checked") else "DRAFT only")
        lines.append("A file's state is what the record shows: the job's files are %s. Your draft says: %s. Say the state the record shows."
                     % (have, "; ".join('"%s"' % s["text"] for s in tr["states"][:3])))
    if tr["scope"] and (scope_repairs() or tr["untraced"] or tr["states"]):
        lines.append("A calculation you give a figure from is described in your words with a count (both / two / all). What each calculation "
                     "actually used:")
        for c in src_calc_lines(src)[-6:]:
            lines.append("- " + c)
        lines.append("Say what was computed (the inputs above), nothing wider; run calculate again if the sentence means more units or items.")
    lines.append("Reply with the corrected spoken answer only, in the same few sentences.")
    return "\n".join(lines)


def src_calc_lines(src: Sources) -> list[str]:
    out = []
    for i, c in enumerate(src.calcs, 1):
        a = dict(c.get("args") or {})
        act = str(a.pop("action", ""))
        lab = str(a.pop("label", "") or "")
        given = ", ".join("%s=%s" % (k, v) for k, v in a.items() if v not in (None, ""))
        res = " ".join(str(c.get("result") or "").split())[:200]
        out.append("calculation %d%s: %s(%s) -> %s" % (i, (" " + lab) if lab else "", act, given, res))
    return out


def mark_estimates(text: str, rows: list[dict]) -> str:
    """The sentence with a still-untraced figure says so in plain words, after the figure: it is not stated as fact."""
    return _mark_in(text, [r["raw"] for r in rows])


def _mark_in(text: str, raws: list[str]) -> str:
    done: set = set()
    for raw in raws:
        if raw in done:
            continue
        done.add(raw)
        pat = re.escape(raw) + r"(?:\s*(?:%|percent|per cent|x\b|times\b|million\b|billion\b|thousand\b))?"
        m = re.search(pat, text, re.I)
        if not m:
            continue
        tail = text[m.end():]
        mm = re.match(r"([,;:.!?]*)", tail)
        punct = mm.group(1) if mm else ""
        if punct[:1] in (".", "!", "?"):
            ins = ", %s" % MARK
            text = text[:m.end()] + ins + text[m.end():]
        else:
            text = text[:m.end()] + ", %s," % MARK + (tail[len(punct):] if punct.startswith(",") else tail)
            text = text.replace(",,", ",")
    return text


# ------------------------------------------------------------------ the turn
def log_row(tr: dict, *, mode_: str, acted: str, ms: int, repaired: int = 0, rounds: int = 0) -> dict:
    """The log row. `report` and `loose` carry figures and sentences: the Office redactor turns every string outside its safe keys into a
    length mark and every list into a count, so in Office with a document open the row keeps shape, not text. `via` counts which kind of
    place traced each figure (doc / calc / user / result / checked / derived / untraced)."""
    via: dict = {}
    for r in tr["figures"]:
        via[r["status"]] = via.get(r["status"], 0) + 1
    loose = " | ".join("%s -> %s (%s)" % (r["raw"], r["status"], r["where"][:70]) for r in tr["figures"]
                       if r["status"] in ("user", "result", "checked", "derived"))[:600]
    return {"event": "spoken_trace", "via": ",".join("%s:%d" % kv for kv in sorted(via.items())), "loose": loose, "figures": len(tr["figures"]), "untraced": len(tr["untraced"]), "states": len(tr["states"]),
            "scope": len(tr["scope"]), "trace_mode": mode_, "acted": acted, "ms": ms, "repaired": repaired, "rounds": rounds,
            "kinds": [r["kind"] for r in tr["untraced"]][:6]}


def apply(content: str, *, user_text: str, messages: list | None, ask, clean, log=None, env=None, now: float | None = None) -> str:
    """The reply as it is handed to the voice. `ask(note)` returns the brain's second answer to the draft + note (the bridge builds the
    request); `clean(text)` is the bridge's spoken-text cleaner. Never raises: a fault in the trace leaves the reply as it was."""
    m = mode(env)
    if m == "off" or not str(content or "").strip():
        return content
    t0 = time.time()
    try:
        src = Sources(user_text, messages, now)
        if not src.open():
            return content
        tr = trace_reply(content, src)
        LAST.clear()
        LAST.update(trace=tr, mode=m, before=content)
        bad = bool(tr["untraced"] or tr["states"] or (tr["scope"] and scope_repairs(env)))
        if not bad:
            if log and tr["figures"]:
                log(log_row(tr, mode_=m, acted="clear", ms=int((time.time() - t0) * 1000)))
            return content
        if m == "report":
            LAST["report_rows"] = _rows_for_log(tr)
            if log:
                log(dict(log_row(tr, mode_=m, acted="would_repair", ms=int((time.time() - t0) * 1000)), report=_rows_text(tr)))
            return content
        acted, out, rounds = "repaired", content, 0
        if bad:
            try:
                rounds = 1
                new = clean(str(ask(repair_note(tr, src)) or "")).strip()
            except Exception:  # noqa: BLE001
                new = ""
            if new:
                out = new
                src2 = Sources(user_text, messages, now)           # a calculation made in the repair is on record now
                tr2 = trace_reply(out, src2)
                if tr2["untraced"]:
                    out = mark_estimates(out, tr2["untraced"])
                    acted = "marked_estimate"
                if tr2["states"]:
                    out = fix_state_words(out, src2.state)
                    acted += "+state_by_code"
                LAST.update(after=out, trace_after=tr2)
            else:
                out = mark_estimates(content, tr["untraced"]) if tr["untraced"] else content
                out = fix_state_words(out, src.state)
                acted = "marked_estimate" if tr["untraced"] else "state_by_code"
        if log:
            log(dict(log_row(tr, mode_=m, acted=acted, ms=int((time.time() - t0) * 1000), repaired=1, rounds=rounds),
                     report=_rows_text(tr)))
        return out
    except Exception as exc:  # noqa: BLE001
        if log:
            log({"event": "spoken_trace_error", "error": type(exc).__name__, "ms": int((time.time() - t0) * 1000)})
        return content


def _rows_text(tr: dict) -> str:
    """The rows as text for the log: under the key `report`, which the Office redactor turns into a length mark."""
    bits = ["%s [%s] in: %s" % (r["raw"], r["kind"], r["sentence"][:100]) for r in tr["untraced"][:6]]
    bits += ["state: %s" % s["text"] for s in tr["states"][:3]]
    bits += ["scope: %s in: %s" % (r["raw"], r["sentence"][:100]) for r in tr["scope"][:3]]
    return " | ".join(bits)


def _rows_for_log(tr: dict) -> list[dict]:
    return [{"raw": r["raw"], "sentence": r["sentence"]} for r in tr["untraced"]]


def hold_first_clause(clause: str, env=None) -> bool:
    """Mode `on`, a document job open: the first clause waits for the finished reply when it carries a figure or a state word (it is
    on the air before the trace can read the rest). A clause with neither is spoken at once, as before."""
    if mode(env) != "on" or not str(clause or "").strip():
        return False
    if not (figures(clause) or re.search(r"\b(?:approved|checked)\b", clause, re.I)):
        return False
    try:
        return bool(review_ledger.snapshot_all()["reads"])
    except Exception:  # noqa: BLE001
        return False
