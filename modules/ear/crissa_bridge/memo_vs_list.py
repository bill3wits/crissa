"""A MEMO MAY NOT CONTRADICT THE LIST IT IS MADE FROM (build 31, 27 Dec; CRISSA_REVIEW_MEMO_VS_LIST: report (ships) | 1 | 0).

The fault (rehearsal sp6, lease-1 / -2 / -3): a client memo was stamped CHECKED saying "31 October 2027" for the renewal notice deadline
(the client's own email said so, and a nine-month figure of the firm's standard gives it) while the SAME matter's checklist had worked out
31 July 2027 under the row "Renewal option: last day for notice". Each memo date traced to a paper, so the ordinary trace passed it.

THE RELATION (data, not words): the memo's own template is not a table (its fields are lone fields) and the matter has a filled list: the
same finder the memo fill uses (memo_rows.find_list). THE LIST'S OWN DATES, per row: a date that stands in the row's cells, and the date a
calculation of the list worked out (date_add / working_day, its last date) under a label that names the row by the list fill's own rule
(row_block.match_row: every word of the row's title stands in the label; a tie names none). The memo's own words are paired to a row by the
review's meaning rule (review_call.concepts: two meanings at least, and half of the smaller side). THE MEMO'S DATES: each date a lone field writes in
full, with the few words just before it (cut at a semicolon, a sentence end or the date before; 'Renewal notice deadline: 31 October 2027' keeps its label). A memo date whose words name a
list row's thing the same way (a tie names nothing), where the row has a date the list WORKED OUT (a date quoted in a cell is a citation, not an answer) and NONE of the row's dates is stated in that sentence, is a
CONTRADICTION. No word list, no date pattern, nothing of one matter.
WHAT IT CANNOT SEE (named, not held): a list date no memo field states (an OMISSION; the list marks nothing as a deadline, so it is only
recorded, and only for a date a calculation under a ROW's label worked out: `missing`); a memo date whose surrounding words and lead-in name no
row (the pairing is a word match: it fails open); a row with no date of its own; a worked-out date under a label that names no row; a figure other than a date.
CAN WRONGLY HOLD: a memo sentence that names the row's thing and gives a different date for a reason of its own (a date a paper states
and the list's row did not work out); the reason names both dates so a person sees it at once.
"""
from __future__ import annotations

import os
import re

from . import review_dates as _rd

_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])|\n+|;")


def mode(env=None) -> str:
    """CRISSA_REVIEW_MEMO_VS_LIST: 'report' (ships) | '1' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_REVIEW_MEMO_VS_LIST", "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def dated(text: str) -> list:
    """[(start, end, date)] of every date written in full, in order."""
    out = []
    t = str(text or "")
    for rx, order, named in ((_rd._ISO, (1, 2, 3), False), (_rd._DMY, (3, 2, 1), True), (_rd._MDY, (3, 1, 2), True)):
        for m in rx.finditer(t):
            y, mo, d = (m.group(i) for i in order)
            d_ = _rd._mk(y, _rd._month_no(mo) if named else mo, d)
            if d_:
                out.append((m.start(), m.end(), d_))
    out.sort()
    return out


def _shown(d) -> str:
    return "%d %s %d" % (d.day, _rd._MONTHS[d.month - 1].capitalize(), d.year)


def _pair(a: set, b: set) -> bool:
    sh = a & b
    return len(sh) >= 2 and len(sh) * 2 >= min(len(a), len(b))


def _calc_date(c: dict):
    """The date a date calculation worked out (the LAST date of its result), or None."""
    args = c.get("args") or {}
    if str(args.get("action")) not in ("date_add", "working_day"):
        return None
    ds = dated(str(c.get("result") or ""))
    return ds[-1][2] if ds else None


def list_dates(found: dict, concepts) -> tuple:
    """([{title, c, dates, calc, own}], {date: row title}): the list's own dates, per row (see the module text). A calculation belongs to the
    row `row_block.match_row` gives it (the list fill's own rule: every word of the row's title stands in the label; a tie names none)."""
    from . import row_block
    rec = found["record"]
    srcs = [x for x in found["rows"] if concepts(x["title"])]
    rows = [{"title": r["title"], "c": concepts(r["title"]), "dates": set(), "calc": set()} for r in srcs]
    for r, src in zip(rows, srcs):
        r["dates"] |= {d for _s, _e, d in dated(" ".join(c[1] for c in src["cells"]))}
    titles = [r["title"] for r in rows]
    attributed = {}
    for c in rec.get("calcs") or []:
        if not isinstance(c, dict):
            continue
        d = _calc_date(c)
        lab = str(c.get("label") or "")
        if d is None or not lab:
            continue
        k = row_block.match_row(lab, titles)
        if k is not None:
            rows[k]["calc"].add(d)
            attributed[d] = titles[k]
    for r in rows:
        r["own"] = r["dates"] | r["calc"]
    return rows, attributed


def units_of(value: str) -> list:
    """[(sentence, [(the words around a date, date)], {dates})] of one memo field's text. The words around a date: up to six before it, up to
    six after it (each cut at the next date), and the sentence's lead-in (its words before a colon in its first eight)."""
    out = []
    for s in _SPLIT.split(str(value or "")):
        ds = dated(s)
        if not ds:
            continue
        lead = ""
        head = s.split(":", 1)
        if len(head) == 2 and len(head[0].split()) <= 8 and not dated(head[0]):
            lead = head[0]
        items = []
        prev = 0
        for i, (st, en, d) in enumerate(ds):
            before = " ".join(s[prev:st].split()[-6:])
            nxt = ds[i + 1][0] if i + 1 < len(ds) else len(s)
            after = " ".join(s[en:nxt].split()[:4])
            items.append(([x for x in (lead, before, after) if x], d, before))
            prev = en
        out.append((s, items, {d for _s, _e, d in ds}))
    return out


def contradictions(record: dict, found: dict, lone: list, concepts, clean=lambda v: str(v or "")) -> tuple:
    """([{field, row, memo_words, memo_date, list_dates}], [dates of the list no memo field states])."""
    from . import job_chain
    rows, attributed = list_dates(found, concepts)
    out = []
    stated = set()
    vals = {str(f.get("name")): str(f.get("value") or "") for f in record.get("fields") or []}
    for name in lone:
        v = clean(vals.get(name))
        if not v or v.lower() == job_chain.NOT_STATED.lower():
            continue
        for _sent, items, sdates in units_of(v):
            stated |= sdates
            for windows, d, _before in items:
                hits = []
                for words in windows:                      # the words before the date (with the sentence's lead-in), and those after it, one at a time
                    wc = concepts(words)
                    if len(wc) < 2:
                        continue
                    hits += [(len(wc & r["c"]) / float(len(wc | r["c"])), r, words) for r in rows if r["calc"] and _pair(wc, r["c"])]
                hits.sort(key=lambda x: -x[0])
                if not hits or (len(hits) > 1 and hits[0][0] == hits[1][0] and hits[0][1] is not hits[1][1]):
                    continue
                row, words = hits[0][1], hits[0][2]
                if sdates & row["own"]:                      # the sentence states the row's own date: it agrees
                    continue
                out.append({"field": name, "row": row["title"], "memo_words": words, "memo_date": _shown(d),
                            "list_dates": sorted(_shown(x) for x in row["own"])})
    for f, vv in vals.items():
        if f not in lone:
            continue
        stated |= {d for _s, _e, d in dated(vv)}
    missing = sorted(_shown(d) + " (" + t + ")" for d, t in attributed.items() if d not in stated)
    return out, missing


def reason(c: dict) -> str:
    return ("MEMO VS LIST: %s says %s beside '%s'; the checklist row '%s' worked out %s" %
            (c["field"], c["memo_date"], c["memo_words"], c["row"], " and ".join(c["list_dates"])))


def fix(c: dict) -> str:
    return ("%s: the memo says %s beside '%s'; the checklist row '%s' worked out %s; the two differ; say from the papers which date is right "
            "and make the memo and the checklist agree" % (c["field"], c["memo_date"], c["memo_words"], c["row"], " and ".join(c["list_dates"])))


def for_review(record: dict, deliverable, roots=None):
    """(found list, lone fields) when this deliverable is a memo made from a matter's filled list, else (None, []). The relation is the
    memo fill's own (memo_rows.find_list); the memo's template is not a table, and has lone fields."""
    try:
        from pathlib import Path
        from . import job_chain, memo_rows
        tpl = str(record.get("template_path") or record.get("template") or "")
        if not tpl:
            return None, []
        deals = [str(x) for x in (record.get("deals") or ([record["deal"]] if record.get("deal") else []))]
        names = [str(f.get("name")) for f in record.get("fields") or []]
        tabs = job_chain.table_fields(tpl, roots)
        lone = [n for n in names if n not in tabs]
        if not lone or len(lone) < len(names) // 2 + 1:
            return None, []
        found = memo_rows.find_list(deals, tpl, roots, out_dir=Path(deliverable).parent)
        return (found, lone) if found else (None, [])
    except Exception:  # noqa: BLE001
        return None, []
