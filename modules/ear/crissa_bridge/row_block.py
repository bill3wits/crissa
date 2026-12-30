"""A checklist row's material sits WITH the row (b31 row-block, wave 10 S6; the rehearsals of S1 + S3 + S5 together).

What the rehearsals showed: (a) the row-fix round re-wrote rows from a few lines and lost the clauses the first fill had been given whole;
(b) a right limit or date sum sat in the far SUM list of the facts and was followed about half the time (the facts text is cut at a
character cap and the SUM lines are its last lines: with twenty sums most of them were cut and never reached the brain, in the sums step
and in the fill); (c) a limit sum with the kind of limit the wrong way round looked like arithmetic; (d) the same limit sum was listed
again and again.

Two switches live here (both code default 0; a switch that is off moves not one character of any ask):

  CRISSA_FIX_ROWS_WHOLE  the row-fix ask carries, for exactly the rows it re-writes, the same whole-clause block the first fill carried
                         (needs CRISSA_FILL_CLAUSE_WHOLE on; one function builds it for both asks: job_chain.clause_whole_for_job).
  CRISSA_FILL_ROW_SUMS   a sum whose label names a checklist row is shown INSIDE that row's block, in the fill ask and in the row-fix ask,
                         and no longer in the far SUM list; a sum that matches no row stays in the far list and is counted on the job.

Matching a label to a row is by the row's own printed title, by code: the label, trimmed and lower-cased, equals the title; else the one
row whose title's words ALL stand in the label (the row with the most title words; a tie matches none). No list of row names, no matter
word. The standard a row prints is the template's own text for that row.
"""
from __future__ import annotations

import os
import re

FIX_WHOLE_ENV = "CRISSA_FIX_ROWS_WHOLE"
ROW_SUMS_ENV = "CRISSA_FILL_ROW_SUMS"
STANDARD_MAX = 240          # characters of a row's printed standard that ride in a limit sum's sentence

SUMS_HEAD = ("THE SUMS WORKED OUT FOR THE CHECKLIST'S ROWS. Each line is a result the calculator worked out for the row it stands under, "
             "from the figures of the documents and the standard the row prints:")
SUMS_TAIL = " A line that starts SUM under a row is a result the calculator worked out for that row."


def _true(v) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def fix_whole_on(env=None) -> bool:
    """(CRISSA_FIX_ROWS_WHOLE, code default 0.) 1 = the row-fix ask carries the whole-clause block of the rows it re-writes."""
    e = os.environ if env is None else env
    return _true(e.get(FIX_WHOLE_ENV, "0"))


def row_sums_on(env=None) -> bool:
    """(CRISSA_FILL_ROW_SUMS, code default 0.) 1 = a sum named for a checklist row is shown inside that row's block."""
    e = os.environ if env is None else env
    return _true(e.get(ROW_SUMS_ENV, "0"))


def _norm(s) -> str:
    return " ".join(str(s or "").lower().split())


def _sing(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _words(s) -> list:
    return [_sing(w) for w in re.findall(r"[a-z0-9]+", str(s or "").lower())]


def match_row(label: str, titles: list):
    """The index of the row a sum's label names, or None. The label equals the title (trimmed, case and spaces ignored); else the single
    row whose title's words all stand in the label, the one with the most title words (a tie names none)."""
    ln = _norm(label)
    if not ln:
        return None
    for i, t in enumerate(titles):
        if _norm(t) == ln:
            return i
    have = set(_words(label))
    best, n_best, tie = None, 0, False
    for i, t in enumerate(titles):
        ws = set(_words(t))
        if not ws or not ws <= have:
            continue
        if len(ws) > n_best:
            best, n_best, tie = i, len(ws), False
        elif len(ws) == n_best:
            tie = True
    return None if tie else best


def exact_row(row, titles: list) -> str:
    """The title of the row a calculation NAMES (b31 memo-vs-list mend 2): the row the sums step was asked to give with the calculation must
    equal one printed title (case and spaces ignored); anything else is '' (no row). No word match: a title is equal or it is not."""
    n = _norm(row)
    if not n:
        return ""
    hit = [t for t in titles or [] if _norm(t) == n]
    return str(hit[0]) if len(hit) == 1 else ""


def standard_of(row: dict) -> str:
    """The row's printed standard: the template's own printed cells of the row other than its title, cut at STANDARD_MAX."""
    tn = _norm(row.get("title"))
    texts = [" ".join(str(t).split()) for t in row.get("printed") or [] if _norm(t) != tn]
    return " / ".join(t for t in texts if t)[:STANDARD_MAX]


def index_of(rows: list) -> list:
    """[{title, standard}] for the job file (what a sum's label is matched against)."""
    return [{"title": str(r.get("title") or ""), "standard": standard_of(r)} for r in rows or []]


def standard_for(index: list, label: str) -> str:
    """The printed standard of the row a sum's label names ('' when it names none, or the row prints none). index = index_of(rows)."""
    k = match_row(label, [x.get("title") for x in index or []])
    return str((index or [])[k].get("standard") or "") if k is not None else ""


def _strip_label(label: str, result: str) -> str:
    pre = str(label or "") + ": "
    return result[len(pre):] if label and result.startswith(pre) else result


def place(sums: list, titles: list) -> dict:
    """{'by_row': {title: [line]}, 'placed_idx': [index in sums], 'unplaced': [label], 'counts': {title: n}}. A line = 'SUM <label> -> <result>'
    with the result's own leading label left out (a limit sum's sentence starts with it); a line the same as an earlier one of the row is
    left out. The order of the sums is kept."""
    by_row: dict = {}
    placed: list = []
    unplaced: list = []
    for i, s in enumerate(sums or []):
        lab, res = str(s.get("label") or ""), str(s.get("result") or "")
        k = match_row(lab, titles)
        if k is None and s.get("row") and str(s["row"]) in titles:      # b31 S54: a sum tied to its row by the job (the Period join) stands there whatever its label says
            k = titles.index(str(s["row"]))
        if k is None:
            unplaced.append(lab[:80])
            continue
        placed.append(i)
        from . import job_chain
        line = "%s %s -> %s" % (job_chain.sum_word(), lab, _strip_label(lab, res))
        rows = by_row.setdefault(titles[k], [])
        if line not in rows:
            rows.append(line)
    return {"by_row": by_row, "placed_idx": placed, "unplaced": unplaced, "counts": {t: len(v) for t, v in by_row.items()}}


def limit_key(c: dict, titles: list) -> str:
    """The identity of a limit_check for the job: its arguments (numbers, kind, units, trimmed and lower-cased) and the row its label names
    (or, naming none, the label as written). '' for any other action."""
    if not isinstance(c, dict) or str(c.get("action") or "").strip().lower() != "limit_check":
        return ""
    a = c.get("args") if isinstance(c.get("args"), dict) else {}
    def num(v):
        try:
            return repr(float(str(v).replace(",", "").strip()))
        except ValueError:
            return str(v).strip().lower()
    parts = [num(a.get(k)) for k in ("value", "limit", "limit_kind", "unit", "value_unit", "limit_unit")]
    if any(a.get(k) not in (None, "") for k in ("value_date", "limit_date")) and all(a.get(k) in (None, "") for k in ("value", "limit")):
        days = sorted(str(a.get(k) or "").strip().lower() for k in ("value_date", "limit_date"))      # b31 S40: a day relation is keyed by its two days, in date order, and has no kind
        parts = [days[0], days[1], "days", "none", "none", "none"]
    k = match_row(str(c.get("label") or a.get("label") or ""), titles)
    return "|".join(parts) + "|" + (("row:%d" % k) if k is not None else ("label:" + _norm(c.get("label") or a.get("label"))))
