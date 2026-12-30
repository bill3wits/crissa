"""b31 S67: TWO CHECKS OF THE CHECKER, MADE OF NUMBERS, BOTH REPORT-ONLY.

(1) CRISSA_REVIEW_SUM_INPUTS. The checker traces the RESULT of a calculation to a document or to a checked calculation; here every INPUT of
a calculation behind a figure of the list is traced the same way. An input is traced when (a) a document stands it WHOLE (review_call.find_number
with whole=True: the place shows every digit the input shows; the loose rule, which let 44.56 stand on "forty-five (45) days", is not used), or
(b) it is the result of an EARLIER calculation whose own inputs are all traced, or (c) it is one of the checker's own structural constants
(review_call.UNIT_CONSTANTS, the list the trace already exempts: a divisor, a percent base, a calendar number) or a count of rows the checker
counts (review_call.count_of_rows). A calculation is 'behind a figure' when a field carries its result or one of its untraced inputs; a
calculation no field carries is a scratch sum and is not named. The calculator's inputs are the ones review_call.calc_inputs reads (one reader).

(2) CRISSA_REVIEW_FIGURE_IN_FORCE. A figure of a field (an amount, a percent, a period, a date) that stands in the documents ONLY inside a clause
a later document replaced or deleted, and nowhere in text in force, is named. The replaced clauses come from the pairs the job's own brain judged
'sets' with its words found in the later clause (later_effect, the list the review record keeps) and from the clause spans the checker reads
(review_call.clause_spans): a pair names clauses of one earlier DOCUMENT, so a clause of the same number in another document is not displaced.
Text in force is every other place of every document read (and the form's printed words). A figure that also stands in text in force, or that a
calculation of the job gives (its result: a count of months the sum made is the sum's, wherever else the number stands), or that
a row gives BESIDE a figure of the later clause (the row names both), is not named. A clause number a field cites is no figure
(clause_doc.cited_spans), nor is a year or one of the checker's constants.

Both modes: '0' off, 'report' (default) the record only, '1' reserved for a hold that is not built: it records exactly as report does. The
would-lines a hold would carry are the functions *_hold_line and *_fix_line below (plain words, no judgement of meaning).
CAN WRONGLY NAME: a figure the row states as the earlier text's own ("the lease first said $76,500.00") with no figure of the later clause beside
it; a figure that a document spells in words only. CAN MISS: a replacement that names no clause number of the earlier text (no pair exists)."""
from __future__ import annotations

import calendar
import os
import re

SUM_INPUTS_ENV = "CRISSA_REVIEW_SUM_INPUTS"
FIGURE_IN_FORCE_ENV = "CRISSA_REVIEW_FIGURE_IN_FORCE"
_PCT_WORD = re.compile(r"\s*(?:percent|per cent|pct)\b", re.I)


def _word(v) -> str:
    v = str(v).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def sum_inputs_mode(env=None) -> str:
    """(CRISSA_REVIEW_SUM_INPUTS, code default and shipped value 'report'.) '0' off; 'report' / '1' the record sum_inputs_would."""
    e = os.environ if env is None else env
    return _word(e.get(SUM_INPUTS_ENV, "report"))


def figure_in_force_mode(env=None) -> str:
    """(CRISSA_REVIEW_FIGURE_IN_FORCE, code default and shipped value 'report'.) '0' off; 'report' / '1' the record figure_in_force_would."""
    e = os.environ if env is None else env
    return _word(e.get(FIGURE_IN_FORCE_ENV, "report"))


def _rc():
    from . import review_call
    return review_call


def exempt_inputs() -> set:
    """The whole numbers an input may be without a source: the checker's own list (the trace already exempts them; no second list)."""
    return _rc().UNIT_CONSTANTS


def _const(v: float) -> bool:
    return abs(v) in exempt_inputs() and float(v).is_integer()


def _clock_zero(t) -> bool:
    """The '00' the reader takes from a clock time ('15:00'): not a figure."""
    return t[0] == 0 and bool(re.fullmatch(r"0{2,}", re.sub(r"[^0-9.]", "", t[2])))


def _field_values(record: dict, strip=None) -> list:
    out = []
    for f in record.get("fields") or []:
        val = str(f.get("value") if f.get("value") is not None else "")
        if strip:
            val = strip(val)
        out.append((str(f.get("name")), val))
    return out


# ------------------------------------------------------------------ (1) every input of a sum
def sum_inputs(record: dict, units: list, strip=None) -> list:
    """[{field, label, input, why}] one per (field, calculation label, input): an input of a calculation behind a figure of the list that no
    document stands whole, that no earlier traced calculation gives and that is no structural constant."""
    rc = _rc()
    fields = _field_values(record, strip)
    fnums = {n: [t for t in rc.numbers(v) if not rc._year(t[2]) and not _const(t[0]) and not _clock_zero(t)] for n, v in fields}
    fall = {n: [t for t in rc.numbers(v) if not rc._year(t[2]) and not _clock_zero(t)] for n, v in fields}      # every figure, constants too
    good: list = []                                  # [(index, number tuples)] the results of earlier calculations whose inputs are all traced
    bad: dict = {}                                   # index -> its label (a calculation with an untraced input)
    seen_results: list = []                          # [(index, number tuples)] every earlier result, traced or not
    hits: list = []
    keys: set = set()
    for i, c in enumerate(record.get("calcs") or [], 1):
        args = c.get("args") or {}
        label = str(args.get("label") or args.get("action") or "calculation")
        untraced: list = []
        for v, d, raw in rc.calc_inputs(args):
            if _const(v):
                continue
            if v == 0:                                  # a zero is cleared by no document and no result: any zero cell or any difference of 0 would clear it
                untraced.append((v, d, raw, "is a zero that no document or earlier result gives (a zero input stands for nothing found)"))
                continue
            if rc.find_number(v, d, units, raw, whole=True):
                continue
            if float(v).is_integer() and "$" not in raw and "%" not in raw and rc.count_of_rows(v, units, label):
                continue
            if any(rc._match(v, d, raw, g, gd, graw, True) for _j, nums in good for g, gd, graw in nums):
                continue
            src = next((j for j, nums in seen_results if any(rc._match(v, d, raw, g, gd, graw, True) for g, gd, graw in nums)), 0)
            if src:
                why = "is the result of calculation %d, which has an input in no document the job read" % src
            else:
                loose = rc.find_number(v, d, units, raw)
                why = "is in no document the job read, and no earlier calculation gives it"
                if loose:
                    why = ("stands in the documents only as a figure with fewer digits (%s, %s), and no earlier calculation gives it"
                           % (loose.get("file"), loose.get("place")))
            untraced.append((v, d, raw, why))
        res_nums = [t for t in rc.numbers(str(c.get("result") or "")) if not rc._year(t[2]) and not _const(t[0])]
        if untraced:
            bad[i] = label
            ins = rc.calc_inputs(args)                 # a result figure that only repeats an input (a limit check prints its limit) names no field
            made = [t for t in res_nums if not _clock_zero(t) and not any(rc._match_exact(*t, *i) for i in ins)]
            given = [(v, d, raw) for v, d, raw, _w in untraced]
            allfig = [t for t in rc.numbers(str(c.get("result") or "")) + ins if not rc._year(t[2]) and not _clock_zero(t)]
            score: dict = {}
            for name, nums in fnums.items():
                if (any(rc._match_exact(*p, *n) for p in given for n in nums)          # an input: the very same number (a rounder 45 is not 44.56)
                        or any(rc._match(*n, *p, True) for p in made for n in nums)):  # a result: the field may show it rounded
                    score[name] = sum(1 for t in allfig if any(rc._match_exact(*t, *n) for n in fall[name]))
            top = max(score.values()) if score else 0
            for name in [n for n, sc in score.items() if sc == top]:                           # the field that carries most of this sum's figures
                for v, d, raw, why in untraced:
                    k = (name, label, raw)
                    if k not in keys:
                        keys.add(k)
                        hits.append({"field": name, "label": label, "input": raw, "why": "calculation %d: %s" % (i, why)})
        else:
            good.append((i, rc.numbers(str(c.get("result") or ""))))
        seen_results.append((i, rc.numbers(str(c.get("result") or ""))))
    return hits


def sum_inputs_hold_line(h: dict) -> str:
    """What a hold would say for one sum_inputs_would entry."""
    return "SUM INPUT NOT TRACED: %s: the calculation \"%s\" uses %s, which %s" % (
        h["field"], h["label"], h["input"], h["why"].split(": ", 1)[-1])


def sum_inputs_fix_line(h: dict) -> str:
    """What the fix line of that hold would say."""
    return ("%s: the calculation \"%s\" uses %s, and no document read and no earlier calculation of yours gives it: read the document that "
            "states the figure, or work it out from figures you read, then fill again under a new name" % (h["field"], h["label"], h["input"]))


# ------------------------------------------------------------------ (2) a figure that stands only in replaced text
def _blank(text: str, spans: list) -> str:
    t = str(text)
    for a, b in sorted(spans, reverse=True):
        t = t[:a] + " " * (b - a) + t[b:]
    return t


def _figures(text: str, rd, rc, cd) -> dict:
    """The figures a text states: {'money': [(v, d, raw)], 'pct': [...], 'num': [...], 'count': [(n, unit, words)], 'date': {date}}; a cited
    clause number, a date's own numbers, a count's number and a year are no number here."""
    t = _blank(text, [(s, e) for _l, s, e in cd.cited_spans(text)])
    dates = rd.dates_in(t)
    t = rd.blank_dates(t)
    counts = rd.counts_in(t)
    t = rd._COUNT.sub(lambda m: " " * len(m.group(0)), t)
    out: dict = {"money": [], "pct": [], "num": [], "count": counts, "date": dates}
    for v, d, raw, s, e in rc.numbers_pos(t):
        if rc.year_like(raw) or _const(v):
            continue
        kind = "money" if "$" in raw else ("pct" if ("%" in raw or _PCT_WORD.match(t[e:e + 12])) else "num")
        out[kind].append((v, d, raw))
    return out


def _date_words(d) -> str:
    return "%d %s %d" % (d.day, calendar.month_name[d.month], d.year)


def _stands(kind: str, fig, pool: dict, rc) -> bool:
    if kind == "date":
        return fig in pool["date"]
    if kind == "count":
        return any(u == fig[1] and abs(n - fig[0]) < 1e-9 for n, u, _w in pool["count"])
    v, d, raw = fig
    toks = pool["pct"] if kind == "pct" else pool["money"] + pool["num"]
    return any(rc._match(v, d, raw, tv, td, traw) for tv, td, traw in toks)


def _pool(texts: list, rd, rc, cd) -> dict:
    pool: dict = {"money": [], "pct": [], "num": [], "count": [], "date": set()}
    for t in texts:
        f = _figures(t, rd, rc, cd)
        for k in ("money", "pct", "num", "count"):
            pool[k] += f[k]
        pool["date"] |= f["date"]
    return pool


def figure_in_force(record: dict, units: list, strip=None) -> list:
    """[{field, figure, where, later}] one per (field, figure): the figure stands only in a clause a later document replaced or deleted."""
    from . import clause_doc as cd, later_effect as le, review_dates as rd
    rc = _rc()
    recs = record.get("later_effect") if le.subject_reading() else le.plain(record.get("later_effect"))      # b31 12-28: subject pairs only where the readers may see them
    changes = [r for r in le.judged_map(recs).values() if le.is_change(r)]
    if not changes:
        return []
    spans = rc._proof_spans(rc.clause_spans(units))
    disp: list = []                                  # (file, place, label, text, [pairs that replace it])
    live: list = []                                  # texts in force
    for f, sps in spans.items():
        for sp in sps:
            lab = sp.get("label") or ""
            body = sp["text"][len(lab):] if lab and sp["text"].lower().startswith(lab) else sp["text"]
            pairs = [r for r in changes if r.get("earlier") == f and lab and any(rc._under(lab, n) for n in (r.get("names") or []))]
            if pairs:
                disp.append((f, sp["place"], lab, body, pairs))
            else:
                live.append(body)
    for u in units:                                  # the places the clause reading leaves out (cells, the form's printed words): in force
        if u.get("form") or rc._Q_CELL.match(str(u.get("place") or "")):
            live.append(str(u.get("text") or ""))
    if not disp:
        return []
    live_pool = _pool(live, rd, rc, cd)
    calc_pool = _pool([str(c.get("result") or "") for c in record.get("calcs") or []], rd, rc, cd)          # a figure a calculation of the job gives is the sum's
    later_text: dict = {}                            # (file, clause) -> the later clause's words

    def later_words(pair) -> str:
        k = (pair["later"], pair["later_clause"])
        if k not in later_text:
            later_text[k] = " ".join(sp["text"] for sp in spans.get(pair["later"]) or [] if rc._under(sp.get("label") or "", pair["later_clause"]))
        return later_text[k]

    titles = cd.span_titles(spans)
    fvals = _field_values(record, strip)

    def row_texts(name: str) -> list:
        """The texts of the row a field belongs to (the fields that end in the same _N, in the record's order; the field alone when it has no number)."""
        m = re.search(r"_(\d+)$", name)
        return [v for n, v in fvals if m and (n == name or re.search(r"_%s$" % m.group(1), n))] or [dict(fvals).get(name, "")]

    hits: list = []
    keys: set = set()
    for name, val in fvals:
        fig = _figures(val, rd, rc, cd)
        items = ([("money", x, x[2]) for x in fig["money"]] + [("pct", x, x[2]) for x in fig["pct"]]
                 + [("count", x, x[2]) for x in fig["count"]] + [("date", x, _date_words(x)) for x in sorted(fig["date"])])
        for kind, x, shown in items:
            if _stands(kind, x, live_pool, rc) or _stands(kind, x, calc_pool, rc):
                continue
            where = [(f, pl, lab, pairs) for f, pl, lab, body, pairs in disp if _stands(kind, x, _pool([body], rd, rc, cd), rc)]
            if not where:
                continue
            pairs = [p for _f, _pl, _lab, ps in where for p in ps]
            beside = False
            for p in pairs:                           # the row names the later clause beside it: a figure of the later clause, or its own words
                lp = _pool([later_words(p)], rd, rc, cd)
                for k2, y, _s in items:
                    if (k2, y) != (kind, x) and _stands(k2, y, lp, rc):
                        beside = True
                if cd.row_document(p["later_clause"], row_texts(name), titles) == p["later"]:      # the row cites that clause of that document (clause_doc)
                    beside = True
                if any(len(rc.quote_toks(q)) >= rc.QUOTE_MIN and rc.exact_run(q, later_words(p)) for q in rc.quoted_runs(val)):
                    beside = True
            if beside:
                continue
            f0, pl0, lab0, ps0 = where[0]
            k = (name, shown)
            if k in keys:
                continue
            keys.add(k)
            hit = {"field": name, "figure": shown, "where": "%s, clause %s, %s" % (f0, lab0, pl0),
                   "later": "%s, clause %s" % (ps0[0]["later"], ps0[0]["later_clause"])}
            if le.is_subject(ps0[0]) and all(le.is_subject(p) for p in pairs):       # b31 12-28: replaced only by a pair the row card made (no number named)
                hit.update(by="subject", earlier_file=f0, earlier_clause=lab0, later_file=ps0[0]["later"], later_clause=ps0[0]["later_clause"])
            hits.append(hit)
    return hits


def figure_in_force_hold_line(h: dict) -> str:
    """What a hold would say for one figure_in_force_would entry."""
    return "FIGURE NOT IN FORCE: %s gives %s, which stands only in %s, text that %s replaced or deleted" % (
        h["field"], h["figure"], h["where"], h["later"])


def figure_in_force_fix_line(h: dict) -> str:
    """What the fix line of that hold would say."""
    return ("%s: %s stands only in %s, which %s replaces: read %s and give the figure that governs today (or say in plain words that "
            "the earlier figure was replaced); then fill again under a new name" % (h["field"], h["figure"], h["where"], h["later"], h["later"]))


def figure_subject_hold_line(h: dict, dates: dict) -> str:
    """The hold for a figure_in_force entry made by a subject pair (CRISSA_FILL_SUBJECT_PAIRS 1): both provisions, each with its paper and date; facts only.
    dates = {file: date words}."""
    def at(f):
        return (", dated %s" % dates[f]) if dates.get(f) else ""
    return ("FIGURE NOT IN FORCE: %s gives %s, which stands only in clause %s of %s%s; clause %s of %s%s, a later paper, is listed on the same checklist row "
            "and the cell does not give its figure" % (h["field"], h["figure"], h["earlier_clause"], h["earlier_file"], at(h["earlier_file"]),
                                                       h["later_clause"], h["later_file"], at(h["later_file"])))


def figure_subject_fix_line(h: dict, dates: dict) -> str:
    """The fix line of that hold: where to look; no figure is named as the right one."""
    def at(f):
        return (", dated %s" % dates[f]) if dates.get(f) else ""
    return ("%s: %s stands only in clause %s of %s%s, and clause %s of %s%s, a later paper, is listed on the same checklist row: read that clause and "
            "give the figure that governs today (or say in plain words that the earlier figure still governs)" % (
                h["field"], h["figure"], h["earlier_clause"], h["earlier_file"], at(h["earlier_file"]), h["later_clause"], h["later_file"], at(h["later_file"])))
