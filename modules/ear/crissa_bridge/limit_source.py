"""Where a limit sum's VALUE stands among the clauses of the row card (b31 wave 11, S44, S46; CRISSA_FILL_LIMIT_SOURCE 0 | report | 1; ships 0).

Why: the limit proof (review_limits.limit_unproven) accepts a value found anywhere in the documents read. In the lease runs the renewal row's
limit sum compared 9 months with 9: the 9 stands in lease clause 3.3, which the Amendment's clause 5 replaced, and in a landlord's letter. The
row card (row_card.py) names the clauses that speak to each checklist row. For every limit sum made with numbers on a row that has a card,
the rule says where the value's figure (number AND unit) stands among the card's clauses. Each clause the figure stands in has a STANDING:
  in_force       no later clause judged 'sets' displaces it, and it is not of a reporting or an unjudged later paper
  displaced_by   an earlier document's clause that a later clause judged 'sets' (with its words found) names, WHERE THAT LATER CLAUSE ITSELF
                 STATES A FIGURE OF THE SAME UNIT: [document, clause, [every such figure]]; a later clause with no figure of that unit displaces nothing
  reports        a clause of a paper whose clause was judged 'reports'
  unjudged       a clause of a LATER paper (dated after the earliest document read) that no judgement covers, or one judged without standing
Verdict: proved (the figure stands in at least one clause in force), would_refuse (it stands in none in force and in at least one that a later
clause displaced), cannot_tell (no card for the row, the figure in no card clause, units unreadable, the figure only in clauses that report or are
unjudged, the later-effect guard off). At report NOTHING IS REFUSED and no ask changes. Code reads figures and units, clause labels and the guard's records, and no other word of any document or standard.

CRISSA_FILL_LIMIT_SOURCE (code default and shipped value '0'):
  0       nothing is recorded; every ask is in the order it always was.
  report  one record per limit sum (limit_source in the job record and the list's review record); the later-effect ask of a chain is made before
          the first sums ask where it is made at all; the limit-verdict check also says why it could not run. Nothing else changes.
  1       (b31 S46) as report, and a sum whose verdict is would_refuse is NOT run: the brain is told in the 'DID NOT RUN' line of the next sums ask one
          sentence built from the record (refusal_sentence), the key is not filed as held, and one corrected ask is accepted; a second would_refuse
          of the same key makes no sum and the row goes to the list as not proven (no loop).

S46 mends of the rule: (1) would_refuse only when at least one standing of the figure is displaced_by; a figure standing only in clauses that report
or are unjudged is cannot_tell; (2) the record's why and the standing name EVERY figure of the unit the replacing clause states; (3) a unit is matched
WHOLE (Business Days are not days), through the small table SAME_UNITS.
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import re

SOURCE_ENV = "CRISSA_FILL_LIMIT_SOURCE"
FOUND_MAX = 12            # places a figure is listed at in one record
RECORDS_MAX = 80          # records one job keeps

_CTX: contextvars.ContextVar = contextvars.ContextVar("limit_source_ctx", default=None)
_UNIT_SYMBOLS = ("$", "\u20ac", "\u00a3")


def mode(env=None) -> str:
    """(CRISSA_FILL_LIMIT_SOURCE, code default '0'.) '0' | 'report' | '1' (acts); any other value reads as '0'."""
    e = os.environ if env is None else env
    v = str(e.get(SOURCE_ENV, "0")).strip().lower()
    return v if v in ("report", "1") else "0"


def on(env=None) -> bool:
    """The rule keeps its records (report and 1)."""
    return mode(env) != "0"


def acts(env=None) -> bool:
    """A would_refuse sum is not run (1)."""
    return mode(env) == "1"


SUM_ENV = "CRISSA_FILL_LIMIT_SUM_IN_FORCE"


def sum_mode(env=None) -> str:
    """(b31 S77, CRISSA_FILL_LIMIT_SUM_IN_FORCE, code default '0'.) '0' | 'report' | '1' (acts); any other value reads as '0'."""
    e = os.environ if env is None else env
    v = str(e.get(SUM_ENV, "0")).strip().lower()
    return v if v in ("report", "1") else "0"


def sum_on(env=None) -> bool:
    return sum_mode(env) != "0"


def sum_acts(env=None) -> bool:
    return sum_mode(env) == "1"


def scope(ctx):
    """A context in which job_chain._run_guarded_calc reads this chain's context (None = none)."""
    @contextlib.contextmanager
    def _cm():
        tok = _CTX.set(ctx)
        try:
            yield
        finally:
            _CTX.reset(tok)
    return _cm()


def current():
    return _CTX.get()


def context(units: list) -> dict:
    """What the rule reads of the documents of one chain: the clauses (spans), their dates, and whether the later-effect guard is on."""
    from . import in_force_shown as ifs, later_effect as le
    spans, dates, _heads = ifs.context(units)
    return {"spans": spans, "dates": dates, "on": bool(ifs.on() and le.mode() != "0")}


# ------------------------------------------------------------------ figures and units
_LEAD_LABEL = re.compile(r"(?m)^[ \t]*(?:[A-Za-z]\.)?\d+(?:\.\d+)*[.)]?(?=\s)")


def _words_of(text) -> str:
    """A clause's words with each line's own number left out: 'Clause 9 ...' is no figure of the clause."""
    return _LEAD_LABEL.sub("", str(text or ""))


def _sing(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


# The units this rule treats as the same, a small table (a unit is read WHOLE: 'Business Days' is not 'days', 'months' is not 'years').
# Each row: the words as written (singular, lower case) -> the one name both are read under. Not a list that judges meaning: a spelling table.
SAME_UNITS = {
    ("working", "day"): ("business", "day"),          # working days = Business Days (the same count, Monday to Friday)
    ("calendar", "day"): ("day",),                    # calendar days = days (a lease counts days in calendar days unless it says Business Days)
    ("calendar", "month"): ("month",),
    ("calendar", "year"): ("year",),
    ("percentage", "point"): ("percent",),
    ("usd",): ("dollar",),
}
_SYMBOL_UNIT = {"$": "dollar", "\u20ac": "euro", "\u00a3": "pound", "%": "percent"}
_UNIT_CUT = (" per ", " of ", " a ", " each ", " for ")         # 'dollars per claim' is dollars, 'percent of the monthly fee' is percent: the qualifier is cut off


def _unit_words(text: str) -> tuple:
    """A unit read whole: lower-case singular words, the qualifier after per / of / a / each cut off, the SAME_UNITS spellings joined."""
    t = " " + " ".join(re.findall(r"[a-z$%\u20ac\u00a3]+", str(text or "").lower())) + " "
    t = t.replace(" per cent ", " percent ")          # 'per cent' = percent, before 'per' cuts a qualifier off
    for cut in _UNIT_CUT:
        if cut in t:
            t = t.split(cut, 1)[0] + " "
    words = [_SYMBOL_UNIT.get(w, w) for w in (_sing(w) for w in t.split())]
    out: list = []
    i = 0
    while i < len(words):
        for k in (2, 1):
            key = tuple(words[i:i + k])
            if len(key) == k and key in SAME_UNITS:
                out += list(SAME_UNITS[key])
                i += k
                break
        else:
            out.append(words[i])
            i += 1
    return tuple(out)


def _unit_follows(text: str, start: int, end: int, raw: str, unit: str) -> bool:
    """The figure at text[start:end] carries `unit` WHOLE: its own symbol ('$', '%') when the unit is that one, or the unit's words straight after it
    (a 'full' or 'consecutive' before them is skipped; 'calendar' and 'working' are read through SAME_UNITS)."""
    uw = _unit_words(unit)
    if not uw:
        return False
    if "%" in raw:
        return uw == ("percent",)
    pre = text[max(0, start - 2):start].strip()
    if (start > 0 and text[start - 1] in _UNIT_SYMBOLS) or pre in _UNIT_SYMBOLS:
        sym = text[start - 1] if (start > 0 and text[start - 1] in _UNIT_SYMBOLS) else pre
        return uw == (_SYMBOL_UNIT[sym],)
    tail = re.sub(r"^[\s)\]\-\u2013]+", "", text[end:end + 60]).lower()
    tail = re.sub(r"^(?:(?:full|whole|consecutive)\s+)+", "", tail)
    have = _unit_words(" ".join(re.findall(r"[a-z%]+", tail)[:4]))
    return have[:len(uw)] == uw


def _figures(text: str, unit: str) -> list:
    """[(value, decimals, raw)] of every figure in the text that carries the unit."""
    from . import review_call
    text = _words_of(text)
    return [(sv, sd, sraw) for sv, sd, sraw, s0, s1 in review_call.numbers_pos(text) if _unit_follows(text, s0, s1, sraw, unit)]


def figure_unit(text: str, start: int, end: int, raw: str):
    """The unit the fill's own figure reading gives the figure at text[start:end]: its symbol ('$', euro, pound) or '%', else the first word after it read through
    _unit_words (the qualifier after per / of / a / each cut off, SAME_UNITS spellings joined, a 'full' or 'consecutive' before it skipped). None when the parser
    knows none: no word follows, the word is a month name the date reader knows (job_chain._MONTHS: a day of a date), or it is under three letters (an ordinal's tail)."""
    from . import job_chain
    if "%" in raw:
        return "percent"
    pre = text[max(0, start - 2):start].strip()
    if (start > 0 and text[start - 1] in _UNIT_SYMBOLS) or pre in _UNIT_SYMBOLS:
        return _SYMBOL_UNIT[text[start - 1] if (start > 0 and text[start - 1] in _UNIT_SYMBOLS) else pre]
    from . import review_call
    if review_call.year_like(raw.strip(",.;:")) or not (raw[-1:].isalnum() or raw[-1:] in ")"):      # a year, or a figure the text ends with punctuation: no unit is said
        return None
    tail = re.sub(r"^[\s)\]\-\u2013]+", "", text[end:end + 60]).lower()
    tail = re.sub(r"^(?:(?:full|whole|consecutive)\s+)+", "", tail)
    if not tail[:1].isalpha():                      # punctuation or the end follows: nothing is said of what the figure counts
        return None
    have = _unit_words(" ".join(re.findall(r"[a-z%]+", tail)[:4]))
    if not have or len(have[0]) < 3 or have[0] in job_chain._MONTHS:
        return None
    return have[0]


def figure_units(text: str) -> set:
    """{unit} the fill's figure reading gives the figures of the text (figure_unit); a figure whose unit the reading does not know adds none. Business Days
    read 'business', days 'day': the two are not the same unit."""
    from . import review_call
    t = _words_of(text)
    out: set = set()
    for _sv, _sd, sraw, s0, s1 in review_call.numbers_pos(t):
        u = figure_unit(t, s0, s1, sraw)
        if u:
            out.add(u)
    return out


def _stands(text: str, vals: list, unit: str) -> bool:
    """The value's figure is written in the text with the unit."""
    from . import review_call
    return any(review_call._match(v, dd, raw, sv, sd, sraw) for v, dd, raw in vals for sv, sd, sraw in _figures(text, unit))


def _block_text(spans: dict, f: str, lab: str) -> str:
    from . import helpers_call as hc
    return " ".join(str(sp.get("text") or "") for sp in hc._wh_block(spans.get(f) or [], lab))


def _canon(x) -> str:
    return str(x or "").lower().strip(". ")


# ------------------------------------------------------------------ the standing of a clause
def standing(doc: str, label: str, a: dict, records: list, ctx: dict) -> tuple:
    """(standing, detail) of clause `label` of `doc` for the sum's value unit: ('in_force', None) | ('displaced_by', [doc, clause, figure]) |
    ('reports', None) | ('unjudged', None); the detail of displaced_by = [later document, its clause, [every figure of the unit that clause states]]. Reads the guard's records (earlier, later, later_clause, names, effect, found) and the documents' dates."""
    from . import later_effect as le
    spans, dates = ctx["spans"], ctx["dates"]
    unit = str(a.get("value_unit") or a.get("unit") or "").strip()
    own = [r for r in records or [] if isinstance(r, dict) and r.get("later") == doc and str(r.get("later_clause")) == str(label)]
    dated = [d for d in dates.values() if d]
    later_paper = bool(own) or (bool(dates.get(doc)) and bool(dated) and dates[doc] > min(dated))
    if own:
        if any(le.is_change(r) for r in own):
            pass                                                   # a later clause that sets: it stands, unless a still later one displaces it
        elif any(r.get("effect") == "reports" for r in own):
            return "reports", None
        else:
            return "unjudged", None
    elif later_paper:
        return "unjudged", None
    sets = [r for r in records or [] if isinstance(r, dict) and r.get("earlier") == doc and _canon(label) in [_canon(n) for n in r.get("names") or []] and le.is_change(r)]
    for r in sorted(sets, key=lambda x: dates.get(x.get("later")) or (0, 0, 0), reverse=True):
        figs = _figures(_block_text(spans, r["later"], r["later_clause"]), unit) if unit else []
        if figs:
            shown: list = []
            for f in figs:                                           # EVERY figure of the unit the replacing clause states, in the order it states them
                if str(f[2]) not in shown:
                    shown.append(str(f[2]))
            return "displaced_by", [str(r["later"]), str(r["later_clause"]), shown]
    return "in_force", None


def _row_card(card, row_title) -> dict | None:
    key = " ".join(str(row_title or "").lower().split())
    for r in card or []:
        if isinstance(r, dict) and " ".join(str(r.get("title") or "").lower().split()) == key and key:
            return r
    return None


def judge_sum(a: dict, row_title, card, records, ctx, sums=None) -> dict | None:
    """The rule on one limit sum made with numbers (its arguments a; the row its label names; the chain's card and later-effect records):
    {row, limit_key, value, unit, found_in [[doc, clause, standing]], verdict, why}. None for a day relation (no number). Pure."""
    from . import review_call
    a = a if isinstance(a, dict) else {}
    if a.get("value_date") not in (None, "") and a.get("value") in (None, ""):
        return None
    unit = str(a.get("value_unit") or a.get("unit") or "").strip()
    rec = {"row": str(row_title or ""), "limit_key": "", "value": str(a.get("value")), "unit": unit, "found_in": [], "verdict": "cannot_tell", "why": ""}
    row = _row_card(card, row_title)
    if row is None:
        rec["why"] = "no card for the row"
        return rec
    vals = review_call.numbers(str(a.get("value")))
    if not vals or not unit:
        rec["why"] = "units unreadable: %s" % ("the value has no figure" if not vals else "the sum states no unit for its value")
        return rec
    if not isinstance(ctx, dict):
        rec["why"] = "no clauses of the documents were read for this chain"
        return rec
    if not ctx.get("on"):
        rec["why"] = "the later-effect guard is off: no judgement exists to rule by"
        return rec
    clauses = [c for c in row.get("clauses") or [] if isinstance(c, (list, tuple)) and len(c) == 2]
    if not clauses:
        rec["why"] = "the card names no clause for the row"
        return rec
    for doc, lab in clauses:
        text = _block_text(ctx["spans"], doc, lab)
        if text.strip() and _stands(text, vals, unit):
            st, detail = standing(doc, lab, a, records, ctx)
            item = [doc, lab, st if detail is None else [st] + detail]
            if item not in rec["found_in"] and len(rec["found_in"]) < FOUND_MAX:
                rec["found_in"].append(item)
    if not rec["found_in"]:
        rec["why"] = "the figure stands in no clause of the card with the unit the sum states"
        return rec
    kinds = [x[2] if isinstance(x[2], str) else x[2][0] for x in rec["found_in"]]
    if "in_force" in kinds:
        rec["verdict"], rec["why"] = "proved", "the figure stands in a clause of the card that is in force"
        return rec
    shown = [x for x in rec["found_in"] if not isinstance(x[2], str)]
    if not shown:                                                    # S46 mend 1: nothing is shown to have replaced it
        rec["why"] = "the figure stands in no clause that is changed by a later clause: it stands only in clauses that report or are not judged"
        return rec
    rec["verdict"] = "would_refuse"
    rec["why"] = "the figure stands only in clauses that are displaced, report or are unjudged: " + "; ".join(
        "clause %s of %s (%s)" % (x[1], x[0], x[2] if isinstance(x[2], str) else "displaced by clause %s of %s, which states %s" % (
            x[2][2], x[2][1], _and(x[2][3], rec["unit"])))
        for x in rec["found_in"][:4])
    return rec


def _and(figs, unit="") -> str:
    """'18 months and 12 months': every figure with the unit, joined as plain words."""
    parts = ["%s %s" % (f, unit) if unit else str(f) for f in figs]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


def _shown_value(v) -> str:
    """9.0 is written 9; any other value as it came."""
    try:
        f = float(str(v).replace(",", ""))
    except ValueError:
        return str(v)
    return str(int(f)) if f == int(f) else str(v)


def refusal_sentence(rec: dict) -> str:
    """(b31 S46, CRISSA_FILL_LIMIT_SOURCE 1) The ONE sentence the brain is told when a would_refuse sum is not run, built from the record only: where the
    value's figure stands, which later clause changed that clause, and every figure that later clause states. '' for any other verdict. No full stop at
    its end (the line it stands in adds the rest)."""
    if not isinstance(rec, dict) or rec.get("verdict") != "would_refuse":
        return ""
    unit = str(rec.get("unit") or "")
    val = ("%s %s" % (_shown_value(rec.get("value")), unit)).strip()
    parts = ["%s stands in clause %s of %s, which clause %s of %s changes, and that clause states %s" % (
        val, x[1], x[0], x[2][2], x[2][1], _and(x[2][3], unit)) for x in (rec.get("found_in") or []) if not isinstance(x[2], str)][:2]
    if not parts:
        return ""
    return parts[0] if len(parts) == 1 else "%s; and %s" % (parts[0], parts[1].replace(val + " stands", "it stands", 1))


def not_in_force(a: dict, row_title, card, records, ctx) -> dict | None:
    """(b31 S77, CRISSA_FILL_LIMIT_SUM_IN_FORCE) A record when EVERY clause of the row's card the sum's value (figure and whole unit) stands in is one that
    a later clause, judged 'sets' with its words found (the chain's own later-effect record), names: {label '', row, clause, file, struck_by
    [later file, later clause], words (the later clause's own words the brain copied; code found them letter for letter), figures (every figure of the
    unit the later clause states, [] when it states none)}. None when any clause the figure stands in is in force (nothing names it), or stands in a paper
    that only reports or that nobody judged, or when there is no card, no context, no figure or no unit. Pure. Reads clause labels, figures, units and the
    guard's records; it does not read a word of any clause to decide what the later clause does (the brain's judgement is the record)."""
    from . import later_effect as le, review_call
    a = a if isinstance(a, dict) else {}
    if a.get("value_date") not in (None, "") and a.get("value") in (None, ""):
        return None
    unit = str(a.get("value_unit") or a.get("unit") or "").strip()
    row = _row_card(card, row_title)
    vals = review_call.numbers(str(a.get("value"))) if a.get("value") not in (None, "") else []
    if row is None or not vals or not unit or not isinstance(ctx, dict) or not ctx.get("on"):
        return None
    hits: list = []
    for doc, lab in [c for c in row.get("clauses") or [] if isinstance(c, (list, tuple)) and len(c) == 2]:
        text = _block_text(ctx["spans"], doc, lab)
        if not (text.strip() and _stands(text, vals, unit)):
            continue
        st, detail = standing(doc, lab, a, records, ctx)
        if st == "displaced_by":
            hits.append((doc, lab, [detail[0], detail[1]], [str(x) for x in detail[2]]))
        elif st == "in_force":
            sets = [r for r in records or [] if isinstance(r, dict) and r.get("earlier") == doc and _canon(lab) in [_canon(n) for n in r.get("names") or []] and le.is_change(r)]
            if not sets:
                return None                                          # a clause nothing names stands: the sum rests on a clause in force
            r = sorted(sets, key=lambda x: ctx["dates"].get(x.get("later")) or (0, 0, 0), reverse=True)[0]
            figs: list = []
            for f in _figures(_block_text(ctx["spans"], r["later"], r["later_clause"]), unit):
                if str(f[2]) not in figs:
                    figs.append(str(f[2]))
            hits.append((doc, lab, [str(r["later"]), str(r["later_clause"])], figs, str(r.get("words") or "")))
        else:
            return None                                              # reports / unjudged: nothing is judged about this clause
    if not hits:
        return None
    h = hits[0]
    words = h[4] if len(h) > 4 else ""
    if not words:
        for r in records or []:
            if isinstance(r, dict) and r.get("later") == h[2][0] and str(r.get("later_clause")) == str(h[2][1]) and le.is_change(r):
                words = str(r.get("words") or "")
                break
    return {"label": "", "row": str(row_title or ""), "clause": str(h[1]), "file": str(h[0]), "struck_by": list(h[2]), "words": words, "figures": list(h[3])}


def not_in_force_sentence(rec, a: dict) -> str:
    """(b31 S77, CRISSA_FILL_LIMIT_SUM_IN_FORCE 1) The ONE sentence the fill is told in the DID NOT RUN line when the sum is not made: where the value stands,
    which later clause names that clause, the words that clause says (the documents' own, found letter for letter) and, when that clause states figures of the
    unit, those. No full stop at its end. '' without a record."""
    if not isinstance(rec, dict) or not rec.get("clause"):
        return ""
    a = a if isinstance(a, dict) else {}
    unit = str(a.get("value_unit") or a.get("unit") or "").strip()
    val = ("%s %s" % (_shown_value(a.get("value")), unit)).strip()
    sb = rec.get("struck_by") or ["?", "?"]
    out = "%s stands in clause %s of %s, which clause %s of %s names" % (val, rec["clause"], rec["file"], sb[1], sb[0])
    if rec.get("words"):
        out += ", and that clause says: \"%s\"" % rec["words"]
    figs = rec.get("figures") or []
    if figs:
        out += ", and states " + _and(figs, unit)
    return out


def note(d: dict, rec: dict) -> None:
    """Keep the record on the job: d['limit_source'] (data only)."""
    rows = d.setdefault("limit_source", [])
    if len(rows) < RECORDS_MAX:
        rows.append(rec)
