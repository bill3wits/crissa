"""A number against a limit in a job (b31 limit-sum, cause A of the 12-24 hand grading of the law lists).

Why: a checklist standard that reads 'returned within 60 days', met by a clause of forty-five days, was written 'shorter than the standard,
does not meet' in 5 of 6 first drafts: the brain had every fact and turned the comparison round. The judgement stays with the brain; code does
the arithmetic and shows it. Two things live here, each behind its own switch:

  1. (CRISSA_FILL_LIMIT_SUMS, in calculate_call.limit_actions_on; code default 0) the sums step is told about the calculator's limit_check
     action, and its ask shows the template's printed standards, so a row whose standard sets a number as a limit gets ONE limit sum. The
     sum's result is one plain sentence with both numbers, the kind of limit as the brain gave it, the gap, and inside / outside; it reaches the
     fill as a 'SUM <row> -> <sentence>' line, as every other sum does. With the switch on (b31 row-block) the sentence also quotes the
     standard as the template prints it, a limit sum the job already holds is not made twice, and the SUM lines are not cut by the facts cap.
  2. (CRISSA_REVIEW_LIMIT_CALL: 0 | report | 1, code default report) the record names each row for which a limit sum was made and says
     whether a finding carries the sum's two numbers. It does NOT read a finding's call (meets / does not meet): that is words, and no list of
     words may decide which way a standard runs. So it names and holds nothing, in report mode and in mode 1 alike.
"""
from __future__ import annotations

import os

CALL_ENV = "CRISSA_REVIEW_LIMIT_CALL"

LIMIT_SUMS_TEXT = (
    " A checklist row whose printed standard holds a number with a unit, and whose clause states a number for the same thing, gets one limit "
    "sum, so the comparison is worked out and not argued: one sum for the row, and only a number the documents state is summed. limit_check: "
    "{\"value\": the number the clause states, \"limit\": the number the standard prints, \"limit_kind\": what satisfies the printed "
    "standard, read off its words: \"at_most\" (the limit or anything under it), \"at_least\" (the limit or anything over it), "
    "\"more_than\" (only a value over the limit) or \"less_than\" (only a value under the limit), "
    "\"value_unit\": the unit the clause writes, \"limit_unit\": the unit the standard writes, each as written (\"days\", \"Business Days\")}; "
    "the label of the sum starts with the row's title exactly as the template prints it. Each figure is entered in the unit its own text "
    "writes: the calculator itself relates days, Business Days, weeks, months and years, so a figure is entered as the text writes it and the "
    "calculator does the conversion. The result says in one sentence whether the value is inside or outside the limit and quotes the "
    "standard as printed.")


LIMIT_DATES_TEXT = (
    " A row's limit sum takes one of two forms. Where the printed standard or the clause speaks of a day (a last day, a deadline, a date): "
    "the limit sum compares two days: {\"value_date\": the day the clause gives, \"limit_date\": the day the standard gives, each from a "
    "document or from a date sum of this job, written YYYY-MM-DD} with a label that starts with the row's title and says what each day is; "
    "the calculator states which day is earlier and by how much, and that statement is the answer the fill reads against the printed "
    "standard for that row. Where the standard or the clause speaks of an amount or a length:" + LIMIT_SUMS_TEXT +
    " One row, one limit sum, in one form.")      # b31 S41: at 1 this REPLACES LIMIT_SUMS_TEXT in the sums system (the day form is read first; the number text follows to the character)


def limit_sums_on(env=None) -> bool:
    from . import calculate_call
    return calculate_call.limit_actions_on(env)


def sums_system(base: str, env=None) -> str:
    """The sums text with limit_check named (switch on); the text as it was, to the character (switch off)."""
    if not limit_sums_on(env):
        return base
    from . import calculate_call
    return base + (LIMIT_DATES_TEXT if calculate_call.limit_dates_on(env) else LIMIT_SUMS_TEXT)


def ask_text(printed: str, env=None) -> str:
    """What the sums ask gets appended: '' (switch off, or the template prints no row text), else a blank line and the printed standards."""
    return ("\n\n" + printed.rstrip()) if (printed and limit_sums_on(env)) else ""


def call_mode(env=None) -> str:
    """(CRISSA_REVIEW_LIMIT_CALL, code default 'report'): '0' = off; 'report' = the record names the rows; '1' = the same (no sound way to
    read a finding's call exists, so nothing is held). Returns '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(CALL_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def _limit_of(args: dict):
    """The sum's own arithmetic from its recorded inputs, or None when they do not make one."""
    from . import calculate_call
    try:
        a = calculate_call._coerce_numbers(dict(args))
        return calculate_call.calc_limit(a.get("value"), a.get("limit"), a.get("limit_kind"), a.get("unit"), a.get("value_unit"), a.get("limit_unit"))
    except Exception:  # noqa: BLE001
        return None


def limit_call(fields, calcs, calc_rows, units, strip=None) -> list:
    """The rows for which the job made a limit sum (a calculation of action limit_check, status OK). Each hit:
    {field, kind, inside, says, sum}: kind 'carried' = the finding of `field` holds BOTH numbers of the sum; 'not_carried' = no finding holds
    both (field is then the sum's own label). `says` is the sum's own sentence, `inside` what its arithmetic gave. Nothing here reads a
    finding's call: it names the row so a person (or a later check) can set the finding beside the sum. `units` is kept for the caller's
    symmetry with the other checks."""
    from . import review_call
    hits: list = []
    for j, c in enumerate(calcs or [], 1):
        args = c.get("args") or {}
        if str(args.get("action") or "") != "limit_check":
            continue
        if j > len(calc_rows or []) or (calc_rows[j - 1] or {}).get("status") != "OK":
            continue
        r = _limit_of(args)
        if r is None:
            continue
        says = str(c.get("result") or "").strip()[:300]
        want = [(r["value"], 0, ""), (r["limit"], 0, "")]
        carried = []
        for f in fields or []:
            name, val = str(f.get("name")), str(f.get("value"))
            if strip:
                val = strip(val)
            have = review_call.numbers(val)
            if val.strip() and all(any(review_call._match_exact(w, 0, "", hv, hd, hr) for hv, hd, hr in have) for w, _d, _r in want):
                carried.append(name)
        if carried:
            hits += [{"field": n, "kind": "carried", "inside": r["inside"], "says": says, "sum": str(c.get("label") or "")} for n in carried]
        else:
            hits.append({"field": str(c.get("label") or args.get("label") or "a limit sum")[:80], "kind": "not_carried",
                         "inside": r["inside"], "says": says, "sum": str(c.get("label") or "")})
    return hits


# ------------------------------------------------------------------ the proof of a limit sum (b31 limit-clean, 12-25; under CRISSA_FILL_LIMIT_SUMS)
# Why: limit sums were made for things that are not quantities ('1 forum type against 2 forum type'), and a conversion the brain worked out
# itself ('10 calendar days = 7.142857 Business Days') stood as the value of a limit. A limit sum is a sum only when its limit is a figure
# the row's own printed standard carries and its value is a figure of the documents read (or the result of a date action). The figure
# tracer is review_call's own (numbers, _match): no list of words, no list of rows.
def _figures_of(arg) -> list:
    from . import review_call
    return review_call.numbers(str(arg)) if arg is not None and not isinstance(arg, bool) else []


def document_figures(d: dict) -> list:
    """The figures of the documents read: each fact's words and figure, and the document's own words at the places the facts cite. The
    template's printed text and the job's own sums are not documents."""
    from . import review_call
    out: list = []
    for x in d.get("docs") or []:
        for w in x.get("words") or []:
            if isinstance(w, dict):
                out += review_call.numbers(str(w.get("text") or ""))
        for f in x.get("facts") or []:
            out += review_call.numbers("%s %s" % (f.get("fact", ""), f.get("figure", "")))
    for sm in d.get("sums") or []:
        if sm.get("date_calc"):                                    # a date action's result (days between, a date plus) is a figure worked out from dates
            out += review_call.numbers(str(sm.get("result") or ""))
    return out


def limit_unproven(c: dict, d: dict, standard: str) -> str:
    """'' when the limit sum passes the proof; else the plain reason. The limit must be a figure of `standard` (the row's own printed
    standard) and the value a figure of document_figures(d)."""
    from . import calculate_call, review_call
    a = c.get("args") if isinstance(c.get("args"), dict) else {}
    if calculate_call.limit_dates_on() and (a.get("value_date") or a.get("limit_date")):
        return dates_unproven(a, d)
    lim, val = _figures_of(a.get("limit")), _figures_of(a.get("value"))
    if not lim or not val:
        return "no figure"
    std = review_call.numbers(str(standard or ""))
    if not std:
        return "the row prints no figure in its standard"
    if not any(review_call._match(v, dd, raw, sv, sd, sr) for v, dd, raw in lim for sv, sd, sr in std):
        return "the limit is not a figure of the row's standard"
    docs = document_figures(d)
    if not any(review_call._match(v, dd, raw, sv, sd, sr) for v, dd, raw in val for sv, sd, sr in docs):
        return "the value is not a figure of the documents read"
    return ""


def document_days(d: dict) -> set:
    """(b31 S38) The days a limit sum of days may use: each day written in a document read (a fact, its figure, the document's own words
    at the places the facts cite) and each day a date sum of this job worked out or was given."""
    from . import review_dates
    out: set = set()
    for x in d.get("docs") or []:
        for w in x.get("words") or []:
            if isinstance(w, dict):
                out |= review_dates.dates_in(str(w.get("text") or ""))
        for f in x.get("facts") or []:
            out |= review_dates.dates_in("%s %s" % (f.get("fact", ""), f.get("figure", "")))
    for sm in d.get("sums") or []:
        if sm.get("date_calc"):
            out |= review_dates.dates_in(str(sm.get("result") or ""))
    return out


def dates_form_refusal(a: dict) -> str:
    """(b31 S41) '' when a limit sum of days is in the right FORM; else the plain reason: days with numbers, days with a limit_kind, a day missing or not a day.
    A refusal for the form is told to the brain and its two days stay free to be asked again in the right form."""
    import datetime
    if any(a.get(k) not in (None, "") for k in ("value", "limit")):
        return "a limit sum holds numbers or days, and this one holds both"
    if a.get("limit_kind") not in (None, ""):
        return "a day comparison takes two days and nothing else, and this one holds a limit_kind"
    for name in ("value_date", "limit_date"):
        try:
            datetime.date.fromisoformat(str(a.get(name) or "").strip())
        except ValueError:
            return "no day (%s)" % name
    return ""


def dates_unproven(a: dict, d: dict) -> str:
    """'' when a limit sum of days passes the proof; else the plain reason. One limit sum holds numbers or days; each of the two days must be
    a day written in a document read or a day a date sum of the same job worked out."""
    import datetime
    why = dates_form_refusal(a)
    if why:
        return why
    days = [datetime.date.fromisoformat(str(a.get(name)).strip()) for name in ("value_date", "limit_date")]
    known = document_days(d)
    if days[0] not in known:
        return "the value day is not a day of the documents read or of a date sum"
    if days[1] not in known:
        return "the limit day is not a day of the documents read or of a date sum"
    return ""


def count_unproven(d: dict, label: str, reason: str) -> None:
    """The job counts a limit sum that failed the proof: d['limit_proof'] = {'made', 'unproven', 'reasons': {reason: n}, 'labels': [...]}."""
    lp = d.setdefault("limit_proof", {"made": 0, "unproven": 0, "reasons": {}, "labels": []})
    lp["unproven"] += 1
    lp["reasons"][reason] = lp["reasons"].get(reason, 0) + 1
    if len(lp["labels"]) < 30:
        lp["labels"].append(str(label)[:80])


def count_made(d: dict) -> None:
    lp = d.setdefault("limit_proof", {"made": 0, "unproven": 0, "reasons": {}, "labels": []})
    lp["made"] += 1
