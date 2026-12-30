"""Which text is in force, SHOWN to the fill and to the row-fix round (b31 wave 11, S8 in-force-shown).

What the stored rehearsals (r34a, r35) showed: the whole-clause block gives a row the clause it points to by NUMBER, so a later document
that changes that clause under its OWN number (a lease's notice clause 22.1 changed by an amendment's clause 10) never reached the fill or
the fix round; the fix round cured a NO QUOTE row by quoting the old lease. The report-only in-force check (review_call.in_force_hit)
already finds, for a clause of an earlier document, the later documents that name that clause. This module is the ONE reading of that
fact for the fill, the fix round and the check, so they cannot disagree.

One switch, CRISSA_FILL_IN_FORCE_SHOWN (code default and shipped value 1 since build 31, 26 Dec; 0 = every ask and every check as before, to the character):
  1  a later document's clause that NAMES a clause of an earlier document stands first in the row's block, each block labelled with facts
     (which document, its date, that one names the other); the check's reason and fix line name the later document's own clause; and a
     later document counts only when its opening lines TIE it to the earlier one (see ties).

No word decides what a document means. What is proved here is a fact of writing: a later document's numbered clause names a clause number
of an earlier one; the later document's opening lines write the earlier one's date or its title. Whether the clause changes, keeps or
only mentions the other is the brain's reading, and the labels say only 'names'.
"""
from __future__ import annotations

import os
import re

IN_FORCE_SHOWN_ENV = "CRISSA_FILL_IN_FORCE_SHOWN"
TITLE_WORDS_MIN = 2         # a title of one word ('Lease') ties nothing: it is a word every document may use

_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def on(env=None) -> bool:
    """(CRISSA_FILL_IN_FORCE_SHOWN, code default 1 since build 31, 26 Dec.) 1 = the later document's clause that names a clause is shown first and named; the check
    names the later clause and needs the later document's opening lines to tie it to the earlier one. 0 = everything as before."""
    e = os.environ if env is None else env
    return str(e.get(IN_FORCE_SHOWN_ENV, "1")).strip().lower() in ("1", "true", "yes", "on")


def date_words(dt) -> str:
    """(2024, 9, 9) -> '9 September 2024'; '' for None."""
    if not dt:
        return ""
    y, m, d = dt
    return "%d %s %d" % (d, _MONTH_NAMES[m - 1], y)


def _norm(s) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip() + " "


def heads_of(spans: dict) -> dict:
    """{file: [lines]}: the lines a document writes above its first numbered clause (clause_spans' span with the label '')."""
    out: dict = {}
    for f, sps in (spans or {}).items():
        if sps and not sps[0].get("label"):
            out[f] = [ln.strip() for ln in str(sps[0].get("text") or "").splitlines() if ln.strip()]
        else:
            out[f] = []
    return out


def _dates_written(lines) -> set:
    """Every date the lines write, as (year, month, day): the forms job_chain._first_date reads."""
    from . import job_chain as jc
    out: set = set()
    for ln in lines or []:
        for m in jc._DATE_DMY.finditer(ln):
            out.add((int(m.group(3)), jc._MONTHS.index(m.group(2).lower()) + 1, int(m.group(1))))
        for m in jc._DATE_MDY.finditer(ln):
            out.add((int(m.group(3)), jc._MONTHS.index(m.group(1).lower()) + 1, int(m.group(2))))
        for m in jc._DATE_ISO.finditer(ln):
            out.add((int(m.group(1)), int(m.group(2)), int(m.group(3))))
    return out


def _own_title(file: str, heads: dict) -> str:
    """The first opening line of a document that no other document's opening lines repeat (a banner printed on every page of several is
    not a title); '' when there is none."""
    others = {_norm(x) for g, ls in heads.items() if g != file for x in ls}
    for ln in heads.get(file) or []:
        if _norm(ln) not in others:
            return ln
    return ""


def ties(later: str, earlier: str, heads: dict, dates: dict) -> bool:
    """True when the later document's own opening lines (everything above its first numbered clause) write the earlier document's date or
    hold the earlier document's title (two words or more, letters and numbers compared). A fact of writing: an amendment dates the lease it
    amends in its recitals and carries its title ('First Amendment to Office Lease'); a letter that names a section of the lease in its
    body does neither. It does not prove that the later document changes anything (a memorandum 'under Section 3.2 of the Lease' ties too):
    the brain reads what the clause does. CAN MISS an amendment that writes neither the date nor the title in its opening lines."""
    hl = heads.get(later) or []
    if not hl:
        return False
    if dates.get(earlier) and dates[earlier] in _dates_written(hl):
        return True
    t = _own_title(earlier, heads)
    if t and len(_norm(t).split()) >= TITLE_WORDS_MIN and _norm(t) in _norm(" ".join(hl)):
        return True
    return False


def names_clause(text: str, lab: str) -> bool:
    """A text names the clause lab after clause / section / article: the whole label, never a prefix of it (S27: a text that writes 'Section 5.4'
    names 5.4, not 5; 5 is not 5.1, not 15; 3.3 is not 3.5, and a text that writes 'Section 3' does not name 3.3)."""
    from . import review_call
    want = str(lab or "").lower().strip(".")
    refs = [m.group(1).lower().strip(".") for m in review_call._Q_CLAUSE_WORD.finditer(str(text or ""))]
    return bool(want) and want in refs


def changers(spans: dict, dates: dict, heads: dict, file: str, lab: str, order: list | None = None, raw: bool = False, where: str = "") -> list:
    """The numbered clauses of LATER documents that name clause lab of `file`: [{later, clause, place, date}], the later documents in the
    order given (the newest first when no order is given), a document's clauses in its own order. A later document is one with a later
    first date than the earlier one and whose opening lines tie it to the earlier (ties). The numbered clause is the clause line as the
    later document numbers it (its own number, which may be another number than lab).
    b31 S33 (CRISSA_FILL_LATER_EFFECT): the ONE place that decides which tied, naming clauses stand as pairs: at 1 only a pair the brain judged
    to be a term the later paper sets (later_effect.admits: the standing of the later clause); at report and 0 every one. raw=True = the unfiltered list (the pairs to be judged)."""
    if not lab or file not in dates:
        return []
    cands = [g for g in spans if g != file and g in dates and dates[g] > dates[file]]
    cands.sort(key=lambda g: dates[g], reverse=True)
    if order:
        cands = [g for g in order if g in cands] + [g for g in cands if g not in order]
    out: list = []
    for g in cands:
        if not ties(g, file, heads, dates):
            continue
        for sp in spans.get(g) or []:
            if sp.get("label") and names_clause(sp.get("text"), lab):
                out.append({"later": g, "clause": sp["label"], "place": sp.get("place"), "date": dates[g]})
        if not raw:                                             # b31 12-28 (CRISSA_FILL_SUBJECT_PAIRS 1): a later clause the brain picked as changing this clause, with no number named
            from . import later_effect as _le
            for r in _le.in_subject_scope(file, lab):
                if r.get("later") == g and not any(c["later"] == g and c["clause"] == r.get("later_clause") for c in out):
                    sp = next((x for x in spans.get(g) or [] if x.get("label") == r.get("later_clause")), None)
                    if sp is not None:
                        out.append({"later": g, "clause": sp["label"], "place": sp.get("place"), "date": dates[g], "subject": True})
    if not raw:
        from . import later_effect
        out = [c for c in out if later_effect.admits(file, lab, c["later"], c["clause"], where=where)]
    return out


def context(units: list) -> tuple:
    """(spans, dates, heads) of the documents read, from the reading the check uses (review_call.clause_spans, doc_dates)."""
    from . import review_call
    spans = review_call.clause_spans(units)
    return spans, review_call.doc_dates(units), heads_of(spans)


def note_later(lab: str, earlier: str, ch: dict, dates: dict) -> str:
    """The bracket in front of the later document's clause: facts only. (A subject pair, CRISSA_FILL_SUBJECT_PAIRS: the clause does not name the
    number; the bracket says only that the checklist row lists both.)"""
    d = date_words(ch.get("date"))
    e = date_words(dates.get(earlier))
    if ch.get("subject"):
        return "[clause %s of a later document%s; it speaks to the same checklist row as clause %s of %s%s]" % (
            ch["clause"], (", dated %s" % d) if d else "", lab, earlier, (", dated %s" % e) if e else "")
    return "[names clause %s of %s%s; this is clause %s of a later document%s]" % (
        lab, earlier, (", dated %s" % e) if e else "", ch["clause"], (", dated %s" % d) if d else "")


def note_earlier(lab: str, chs: list, dates: dict) -> str:
    """The bracket in front of the earlier document's clause: facts only."""
    named, subj = [], []
    for ch in chs[:3]:
        d = date_words(ch.get("date"))
        if ch.get("subject"):
            subj.append("[the same checklist row lists clause %s of %s, a later document%s]" % (ch["clause"], ch["later"], (", dated %s" % d) if d else ""))
        else:
            named.append("clause %s of %s%s" % (ch["clause"], ch["later"], (", dated %s" % d) if d else ""))
    out = ["[named by %s, a later document]" % "; ".join(named)] if named else []
    if subj:
        out += subj
    return " ".join(out)


def paired(units_ctx: tuple, file: str, lab: str, order: list | None = None, where: str = "block") -> list:
    """The later clauses the fix block pairs with clause lab of `file`: changers(...) cut to the number the block shows
    (helpers_call.WHOLE_CHANGERS_MAX), so the quote proof and the block read the same pairing. units_ctx = context(units)."""
    from . import helpers_call
    spans, dates, heads = units_ctx
    return changers(spans, dates, heads, file, lab, order, where=where)[:helpers_call.WHOLE_CHANGERS_MAX]
