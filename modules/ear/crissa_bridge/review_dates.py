"""Dates in a job (b31 date-math, cause B of the 12-24 hand grading of the law lists).

Why: a lease row that needs "the last day for the notice" or "the time left" was worked as arithmetic on year numbers ("28 months remain"
where the time left was about 19 and a half); no run asked the calculator for a date. Two things live here, both behind their own switch:

  1. ONE function says what day the review is made on, and ONE function words the labelled line the sums ask and the fill ask carry
     (CRISSA_FILL_DATE_SUMS, in calculate_call.date_actions_on; code default 0).
  2. A check on a filled file (CRISSA_REVIEW_DATE_TRACE: 0 | report | 1, code default report): a count of months, days, weeks or years, or a
     date, that stands in a finding must come from a date calculation of the job, or be stated by a document read (a date a document states
     traces as it does today), or be the review date itself. The check reads structure (a number beside a unit; a date in a known written
     form); it never decides what a finding means.
"""
from __future__ import annotations

import datetime
import os
import re

from . import fix_line_facts as _ffl

REVIEW_DATE_ENV = "CRISSA_REVIEW_DATE"          # YYYY-MM-DD: a rehearsal's own 'today'; read ONLY by review_date() below
TRACE_ENV = "CRISSA_REVIEW_DATE_TRACE"
DATE_CALC_ACTIONS = ("date_add", "date_between", "weekday", "working_day", "date_diff", "business_days")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_MON_RE = "(" + "|".join(m for m in _MONTHS) + "|" + "|".join(m[:3] for m in _MONTHS if m != "may") + r"|sept)\.?"


def review_date(env=None) -> datetime.date:
    """The day this review is made on: the machine's date, unless CRISSA_REVIEW_DATE (YYYY-MM-DD) is set (a rehearsal fixes it so every
    run works with the same 'today'). The ONE place that reads it; a value that is not a date is ignored."""
    e = os.environ if env is None else env
    v = str(e.get(REVIEW_DATE_ENV, "") or "").strip()
    if v:
        try:
            return datetime.date.fromisoformat(v)
        except ValueError:
            pass
    return datetime.date.today()


def review_date_line(env=None) -> str:
    """'Date of this review: 14 December 2026 (2026-12-14, Monday)': the line of the sums ask and of the fill ask (one function)."""
    d = review_date(env)
    return "Date of this review: %d %s %d (%s, %s)" % (d.day, d.strftime("%B"), d.year, d.isoformat(), d.strftime("%A"))


def date_sums_on(env=None) -> bool:
    from . import calculate_call
    return calculate_call.date_actions_on(env)


DATE_SUMS_TEXT = (
    " Dates and lengths of time are calculations too: a last day, a day a period ends, the time left, a weekday or a working day that a field "
    "needs is worked by the date actions, listed like any other. date_add: {\"start_date\": \"2026-12-14\", \"add_years\": 0, \"add_months\": 12, "
    "\"add_days\": -3} (each amount may be negative; a month shorter than the start day gives its own last day); date_between: "
    "{\"start_date\": \"2026-12-14\", \"end_date\": \"2028-07-31\"} gives the whole months and the days left; weekday: {\"start_date\": ...}; "
    "working_day: {\"start_date\": ..., \"direction\": \"next\" or \"previous\"} (Monday to Friday; the result says that holidays are not known). "
    "A date is written YYYY-MM-DD, copied from a fact, or the date on the line 'Date of this review' (the day the review is made), or the result "
    "of an earlier SUM. Every count of months or days between two dates is a date_between.")


def sums_system(base: str, env=None) -> str:
    """SUMS_SYSTEM with the date actions named (switch on); the text as it was, to the character (switch off)."""
    return base + DATE_SUMS_TEXT if date_sums_on(env) else base


def ask_line(env=None) -> str:
    """What an ask gets appended: '' (switch off, the ask is as it was), else a blank line and the labelled review date."""
    return ("\n\n" + review_date_line(env)) if date_sums_on(env) else ""


def trace_mode(env=None) -> str:
    """(CRISSA_REVIEW_DATE_TRACE, code default 'report'): '1' = an untraced count or date keeps the file a DRAFT with a flag; 'report' = the
    record names them (date_trace_would); '0' = off. Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(TRACE_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


# ------------------------------------------------------------------ reading dates and counts
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_DMY = re.compile(r"(?<![\d])(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MON_RE + r",?\s+(\d{4})(?!\d)", re.I)
_MDY = re.compile(_MON_RE + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})(?!\d)", re.I)
_COUNT = re.compile(r"(?<![\d.,:/-])(\d{1,4}(?:\.\d+)?)\)?(?:\s|-)+(?:(?:calendar|business|working|whole|full)\s+)?(month|day|week|year)s?\b", re.I)


def _month_no(word: str) -> int:
    w = word.lower().rstrip(".")
    for i, m in enumerate(_MONTHS, 1):
        if m == w or (len(w) >= 3 and m.startswith(w[:3]) and (w == m[:3] or w == "sept" and i == 9)):
            return i
    return 0


def _mk(y, m, d):
    try:
        return datetime.date(int(y), int(m), int(d))
    except (ValueError, TypeError):
        return None


def dates_in(text: str) -> set:
    """Every date a text writes in full (YYYY-MM-DD, '31 July 2027', 'July 31, 2027'), as datetime.date. A date with no year is none."""
    out: set = set()
    t = str(text or "")
    for m in _ISO.finditer(t):
        d = _mk(m.group(1), m.group(2), m.group(3))
        if d:
            out.add(d)
    for m in _DMY.finditer(t):
        d = _mk(m.group(3), _month_no(m.group(2)), m.group(1))
        if d:
            out.add(d)
    for m in _MDY.finditer(t):
        d = _mk(m.group(3), _month_no(m.group(1)), m.group(2))
        if d:
            out.add(d)
    return out


def blank_dates(text: str) -> str:
    """The text with every date written in full (the forms dates_in reads) replaced by spaces of the same length, so a number inside a date
    ('14' and '2026' of '14 December 2026') is read by no later reader as a clause label or a figure. A date that does not parse stays."""
    t = str(text or "")
    spans = []
    for rx, order in ((_ISO, (1, 2, 3)), (_DMY, (3, 2, 1)), (_MDY, (3, 1, 2))):
        for m in rx.finditer(t):
            y, mo, d = (m.group(i) for i in order)
            if rx is not _ISO:
                mo = _month_no(mo)
            if _mk(y, mo, d):
                spans.append((m.start(), m.end()))
    for a, b in spans:
        t = t[:a] + " " * (b - a) + t[b:]
    return t


def counts_in(text: str) -> list:
    """[(number, unit, the words as written)] for every 'N month(s) | day(s) | week(s) | year(s)' of a text, in order."""
    out = []
    for m in _COUNT.finditer(str(text or "")):
        try:
            out.append((float(m.group(1)), m.group(2).lower(), m.group(0).strip().replace(")", "")))
        except ValueError:
            pass
    return out


def _count_in_calc_result(n: float, unit: str, result: str) -> bool:
    for v, u, _w in counts_in(result):
        if u == unit and abs(v - n) < 1e-9:
            return True
    return False


def _doc_states_count(n: float, unit: str, docs: list) -> dict | None:
    for u in docs:
        for v, un, _w in counts_in(u.get("text") or ""):
            if un == unit and abs(v - n) < 1e-9:
                return u
    return None


def date_trace(fields, calcs, calc_rows, units, today: datetime.date | None = None, strip=None, originals=None) -> list:
    """The counts and dates of the filled fields that nothing traces. Each hit: {field, says, message, fix, where}.
    A count N unit traces when a date calculation of the job (status OK) states it in its result, or a document read states it.
    A date traces when a document read writes it, a date calculation of the job states it (its result or its inputs), or it is the
    date of the review. strip(value): the caller's way to drop the file's own star marks from a value (None = as it is).
    WRONGLY ACCEPTS a count that a document states for another thing (the same number beside the same unit); WRONGLY FLAGS a count a
    person's own words give ('the two months we agreed').
    originals(): {file: the text as it was before its tracked changes}, asked for only when a count or a date would be named: words a
    tracked change struck are still a document's words."""
    docs = [u for u in units or [] if not u.get("form")]
    if not docs:
        return []
    today = today or review_date()
    calc_texts = []
    for j, c in enumerate(calcs or [], 1):
        args = c.get("args") or {}
        if str(args.get("action") or "") not in DATE_CALC_ACTIONS:
            continue
        if j > len(calc_rows or []) or (calc_rows[j - 1] or {}).get("status") != "OK":
            continue
        calc_texts.append(str(c.get("result") or "") + " " + " ".join(str(v) for k, v in args.items() if k.endswith("date")))
    calc_dates = set().union(*(dates_in(t) for t in calc_texts)) if calc_texts else set()
    doc_dates: dict = {}
    for u in docs:
        for d in dates_in(u.get("text") or ""):
            doc_dates.setdefault(d, u)
    hits: list = []
    before: list = []

    def _before() -> list:
        if originals is not None and not before:
            try:
                before.append([{"file": k, "place": "before its tracked changes", "text": t} for k, t in (originals() or {}).items()])
            except Exception:  # noqa: BLE001
                before.append([])
        return before[0] if before else []

    for f in fields or []:
        name, val = str(f.get("name")), str(f.get("value"))
        if strip:
            val = strip(val)
        if not val.strip():
            continue
        for n, unit, words in counts_in(val):
            if any(_count_in_calc_result(n, unit, t) for t in calc_texts) or _doc_states_count(n, unit, docs):
                continue
            if _doc_states_count(n, unit, _before()):
                continue
            hits.append({"field": name, "says": words, "where": "no date calculation and no document",
                         "message": ("DATE NOT TRACED: %s says %s, but no date calculation of this job gives that count and no document states it. "
                                     "A person confirms it." % (name, words)),
                         "fix": ("%s: work the count %s with the calculator (date_between for months and days between two dates, date_add for a last day) "
                                 "and write what it gives, or take it from the words of a document" % (name, words)),
                         "ask_fix": _ffl.date_count(name, words)})
        for d in sorted(dates_in(val)):
            if d == today or d in calc_dates or d in doc_dates:
                continue
            if any(d in dates_in(u["text"]) for u in _before()):
                continue
            shown = "%d %s %d" % (d.day, d.strftime("%B"), d.year)
            hits.append({"field": name, "says": shown, "where": "no date calculation and no document",
                         "message": ("DATE NOT TRACED: %s says %s, but no document read states that date and no date calculation of this job "
                                     "gives it. A person confirms it." % (name, shown)),
                         "fix": ("%s: work the date %s with the calculator (date_add from the date a document states) and write what it gives, "
                                 "or take it from the words of a document" % (name, shown)),
                         "ask_fix": _ffl.date_day(name, shown)})
    return hits
