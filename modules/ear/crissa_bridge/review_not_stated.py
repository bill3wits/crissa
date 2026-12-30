"""b31 S107 (the foreman's addition, 27 Dec): "NOT STATED" IS A CLAIM THAT NEEDS ITS PROOF, on a sheet of figure rows.

A row of a filled sheet that says the papers do not state something ('Not stated') is held unless the review's own look through the papers
it read agrees. The review's own look is its trace of the row's label: a figure of a paper read, of the kind the row's name asks for
(an amount, a percent, an area, a count), standing beside words that fit that name (review_call._label_fits, the rule the trace of every
other figure uses). Where such a figure stands, the row is named with its place and the sheet cannot be CHECKED. No percentage of rows
is counted: one such row holds the sheet. A row with no figure kind (a name, an address, prose) is not judged here: the review has no
figure to look for. CRISSA_REVIEW_NOT_STATED_CLAIM (ships 1). CAN WRONGLY HOLD: a right 'Not stated' whose label shares words with a figure of another
fact (the label rule is words); the reason names no figure and no place (they go to a log row, never to a record a tool can read). CAN MISS: a row of words only."""
from __future__ import annotations

import os
import re

_NS = re.compile(r"^\s*not stated", re.I)


def _norm(v, default: str) -> str:
    v = str(v if v is not None else default).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "report" if v == "report" else "1"


def claim_mode(env=None) -> str:
    """(CRISSA_REVIEW_NOT_STATED_CLAIM, ships '1'.) '1' holds the file | 'report' keeps the candidates in the record, holds nothing | '0' = as before."""
    e = os.environ if env is None else env
    return _norm(e.get("CRISSA_REVIEW_NOT_STATED_CLAIM", "1"), "1")


def nothing_traced_mode(env=None) -> str:
    """(CRISSA_REVIEW_NOTHING_TRACED, ships '1'.) '1' = a file with no figure traced and no quotation proved stays a draft | '0' = as before."""
    e = os.environ if env is None else env
    return "0" if _norm(e.get("CRISSA_REVIEW_NOTHING_TRACED", "1"), "1") == "0" else "1"


def fix_round_holds_mode(env=None) -> str:
    """(CRISSA_REVIEW_FIX_ROUND_HOLDS, ships 'report'.) The two hooks of the one-road fill: '1' holds a stale worked-out row and agrees a removal only where
    the papers hold nothing near the row's label | 'report' keeps what would be held in the record | '0' = as before."""
    e = os.environ if env is None else env
    return _norm(e.get("CRISSA_REVIEW_FIX_ROUND_HOLDS", "report"), "report")


def is_not_stated(value) -> bool:
    return bool(_NS.match(str(value or "").strip().lstrip("*").strip()))


def _kind_plausible(kind: str, v: float, raw: str) -> bool:
    """The figure has the SHAPE the row's kind asks for: an amount is a dollar figure or a number of three digits or more, an area is three
    digits or more, a percent or a multiple is written with its sign or letter. (A '28' beside the word rent is a number of days, not an amount.)"""
    if kind == "money":
        return "$" in raw or abs(v) >= 100
    if kind == "area":
        return abs(v) >= 100
    if kind == "pct":
        return "%" in raw or raw.lower().endswith("x") or 0 < abs(v) < 1.5
    return True


def stated_places(name: str, units: list, rc, limit: int = 2) -> list:
    """[(file, place, figure)] of figures of papers read (not scanned pages) that sit beside words fitting the row's name, of the kind it asks."""
    kind = rc._label_kind(name)
    if kind == "other":
        return []
    quals = rc._source_qualifiers(name, units)
    out = []
    for u in units:
        if rc._unit_is_ocr(u) or u.get("form"):
            continue
        if quals and not all(q.search("%s %s" % (u.get("file", ""), u.get("place", ""))) for q in quals):
            continue
        for v, d, sraw, st, en in rc._numbers_pos(u.get("text") or ""):
            if rc._year(sraw) or (abs(v) in rc.UNIT_CONSTANTS and float(v).is_integer()):
                continue
            if not _kind_plausible(kind, v, sraw):
                continue
            if kind == "count" and "left" not in u:               # a count (a number of units) is judged only on a spreadsheet row whose own label fits: a count takes ANY number
                continue
            if "left" in u:                                    # a spreadsheet cell: the ROW's own label must fit (a column heading alone names a list of items: one tenant's area is no total area)
                fits = bool(rc._label_words(str(u.get("left") or ""))) and rc._label_ok(name, str(u.get("left")))
            else:
                fits = rc._label_fits(name, u, sraw, st, en, sraw)
            if fits:
                out.append((u["file"], u["place"], sraw))
                break
        if len(out) >= limit:
            break
    return out


def claims(record: dict, units: list, rc) -> list:
    """[{field, places: [(file, place, figure)]}] of each 'Not stated' row that the papers do state."""
    out = []
    for f in record.get("fields") or []:
        if not is_not_stated(f.get("value")):
            continue
        name = str(f.get("name"))
        try:
            pl = stated_places(name, units, rc)
        except Exception:  # noqa: BLE001 - a row that cannot be looked at is not held for it
            pl = []
        if pl:
            out.append({"field": name, "places": pl})
    return out


def words(c: dict) -> str:
    """What a person AND the brain read: no figure, no file, no page (the places are candidates for the review's record, never an answer)."""
    return "NOT STATED CLAIM: %s reads 'Not stated', and a look at the papers read found figures near this row's own label" % c["field"]


def fix(c: dict) -> str:
    return ("%s: this row says the papers do not state it; a look at the papers found figures near this row's own label; "
            "the row stays a draft until the papers are read again for it" % c["field"])


def candidates(cs: list) -> list:
    """For the review's record only: [{field, candidates: ['file, place: figure']}], marked as candidates, never as the answer."""
    return [{"field": c["field"], "candidates": ["%s, %s: %s" % p for p in c["places"]], "is": "candidates only, not an answer"} for c in cs]
