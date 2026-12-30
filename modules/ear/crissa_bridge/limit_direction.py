"""Which way a checklist row's limit runs (b31 wave 11, S55; CRISSA_FILL_LIMIT_DIRECTION 0 | report | 1; ships 0). REPORT BUILD.

Why: the brain picks the kind of a limit sum (at_most, at_least, more_than, less_than) afresh in every listing, and every guard after that only
compares one pick with another. In 42 stored runs 122 of 1,242 listed limit relations ran the wrong way, and the fix round's prior guard
took the first job's pick as the reference although that pick was the wrong one in 18 of its 33 drops. Nothing the job holds says which way the row's
limit runs; only the brain can read that. Here the brain is asked ONCE per chain, for each row whose printed standard holds a number, to work
EXAMPLES in the clause's own count: the limit and its unit, what a clause's number counts, one number that meets the standard, one that fails it,
and whether a number equal to the limit meets. CODE derives the kind from where the examples stand against the limit (arithmetic only, no word of
any document or answer is read):
  meets < limit < fails   at_most (less_than when the limit itself fails)
  fails < limit < meets   at_least (more_than when the limit itself fails)
  anything else           unknown, with the reason (both examples on one side, an example on the limit that contradicts the flag, a missing figure)

CRISSA_FILL_LIMIT_DIRECTION (code default and shipped value '0'):
  0       no ask; every ask and record is as without this module, to the character.
  report  the ask is made before the first sums ask of a chain's first job (after the row card, when that is on), and kept in the job's record
          (limit_direction, limit_direction_unjudged, limit_direction_cost) and in the list's review record. Every number limit sum the brain lists
          gets one limit_direction_would line (the row's derived kind against the listed kind: agree / would_override / unknown), and every drop by
          the fix round's prior guard gets limit_direction_drops (which side agrees with the row's kind). NOTHING is enforced; no other ask moves.
  1       the report's record AND the acting road (b31 S60): a number limit sum of a row whose derived kind matches the sum's limit RUNS with the row's kind
          (the sums step and the sum repair; every fix round is a sums step); the brain's own kind is kept beside it (limit_direction_applied: label, row,
          listed, used) and the result line says which kind ran and which was listed. The fix round's prior guard keeps the sum that AGREES with the row's
          kind. A row with no kind, a sum with no row and a limit the row's answer does not hold keep today's road, untouched.
  1 (b31 S80): the acting road needs the row's CLAUSE LINES: the record keeps clauses_shown (how many clause lines the row's ask carried); a row asked with none (the row card off)
          gives no kind ('no clause lines'): its sums run as listed, the prior guard is today's, and direction_not_judged keeps each such sum. A record with no count reads as before.
  Both values: an entry whose limit is no figure of the row's printed standard is unknown ('limit not printed') and never gives a kind; a number limit
  sum that names no row is counted 'no_row'; every number limit sum the calculation cap cut gets a would line marked cut.
A fix job of the chain reuses the answer it finds in the held draft's record and makes no ask.
"""
from __future__ import annotations

import os
import time

ENV = "CRISSA_FILL_LIMIT_DIRECTION"
ROWS_PER_CALL = 7             # rows in one ask; the rest go in the next ask (the clause lines ride along)
CLAUSE_CHARS = 700            # characters of one clause shown in the ask
CLAUSES_PER_ROW = 4           # clauses of the card shown for one row
ANSWER_TOKENS = 3000

SYSTEM = (
    "You read checklist rows: each row's printed standard and the clauses of the documents that speak to it. "
    "You answer with one JSON object and nothing else."
)

ASK_HEAD = (
    "Below are checklist rows. Each row is printed as the checklist prints it (its title, then its other printed cells), followed by the lines of the "
    "clauses of the documents that speak to it. For each row, give one entry of \"limits\" for every number with a unit that the printed standard "
    "holds: \"limit\": that number; \"limit_unit\": its unit as the standard writes it; \"counted_as\": in a few words, what a clause's number counts "
    "for this row, as the clause counts it; \"meets\": a number, counted that way, that meets the standard; \"fails\": a number, counted that way, "
    "that fails the standard; \"limit_itself_meets\": true when a clause number exactly equal to the limit meets the standard, false when it fails. "
    "A row whose standard holds only words gets an empty list.\n"
    "Reply with JSON of this shape, one entry for each row, numbered as the rows are numbered: "
    "{\"items\": [{\"n\": 1, \"limits\": [{\"limit\": 0, \"limit_unit\": \"...\", \"counted_as\": \"...\", \"meets\": 0, \"fails\": 0, "
    "\"limit_itself_meets\": true}]}]}"
)

_ENTRY = {
    "type": "object",
    "properties": {"limit": {"type": "number"}, "limit_unit": {"type": "string"}, "counted_as": {"type": "string"},
                   "meets": {"type": "number"}, "fails": {"type": "number"}, "limit_itself_meets": {"type": "boolean"}},
    "required": ["limit", "limit_unit", "counted_as", "meets", "fails", "limit_itself_meets"], "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "limits": {"type": "array", "items": _ENTRY}},
        "required": ["n", "limits"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "checklist_row_limit_direction", "schema": SCHEMA, "strict": True}}


def mode(env=None) -> str:
    """(CRISSA_FILL_LIMIT_DIRECTION, code default '0'.) '0' | 'report' | '1' (not built: reads as report in the job, with a record); any other value reads as '0'."""
    e = os.environ if env is None else env
    v = str(e.get(ENV, "0")).strip().lower()
    return v if v in ("report", "1") else "0"


def on(env=None) -> bool:
    """The ask is made and recorded (report and 1)."""
    return mode(env) != "0"


# ------------------------------------------------------------------ what a row is (the row card's own reading of a template row)
def _num(v):
    """A float for a number the brain gave (an int or a float; never a bool, never text), else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if f == f and abs(f) != float("inf") else None


def derive(e) -> tuple:
    """(kind, why): the kind from where the two examples stand against the limit. why is '' for a kind and the reason for 'unknown'. (The limit's being a
    figure of the printed standard is judged by the caller, with the row: see printed.)"""
    if not isinstance(e, dict):
        return "unknown", "the entry is not an object"
    limit, m, f = _num(e.get("limit")), _num(e.get("meets")), _num(e.get("fails"))
    itself = e.get("limit_itself_meets")
    if limit is None or m is None or f is None:
        return "unknown", "a figure is missing"
    if not isinstance(itself, bool):
        return "unknown", "whether the limit itself meets is not true or false"
    if m == f:
        return "unknown", "the number that meets and the number that fails are the same"
    if m == limit and not itself:
        return "unknown", "the number that meets is the limit, and the limit itself is said to fail"
    if f == limit and itself:
        return "unknown", "the number that fails is the limit, and the limit itself is said to meet"
    sides = set()
    for x, meets in ((m, True), (f, False)):
        if x != limit:
            under = x < limit
            sides.add("upper" if under == meets else "lower")       # a meeting number under the limit, or a failing one over it: met by values under
    if len(sides) != 1:
        return "unknown", "both examples stand on one side of the limit"
    up = sides == {"upper"}
    return ("at_most" if itself else "less_than") if up else ("at_least" if itself else "more_than"), ""


NOT_PRINTED = "limit not printed"


def printed(standard, limit) -> bool:
    """True when the limit is a figure of the row's printed standard (review_call.numbers, the reader the ask's row choice uses), or when the standard
    holds no figure at all (nothing to check against: the row was not asked by this rule)."""
    from . import review_call
    lv = _num(limit)
    figs = [v for v, _d, _r in review_call.numbers(str(standard or ""))]
    if not figs:
        return True
    return lv is not None and any(abs(lv - f) <= 1e-9 * max(1.0, abs(lv), abs(f)) for f in figs)


def canon(word) -> str:
    """The kind a limit_kind word names, in the four canonical words ('' for a word that is none)."""
    from . import calculate_call
    k = calculate_call.limit_kind_of(word)
    return {"most": "at_most", "least": "at_least"}.get(k, k)


def row_views(rows: list) -> list:
    from . import row_card
    return [row_card.row_view(r) for r in rows or []]


def todo(views: list, prior: list, prior_unjudged: list) -> list:
    """[(row number, view)] of the rows whose printed standard holds a figure (the figure reader the limit proof uses) and that no earlier ask of the
    chain answered or failed (a row is asked once per chain)."""
    from . import review_call, row_card
    have = {row_card.row_key(r) for r in (prior or []) + (prior_unjudged or []) if isinstance(r, dict)}
    return [(i, v) for i, v in enumerate(views, 1) if row_card.row_key(v) not in have and review_call.numbers(str(v.get("standard") or ""))]


# ------------------------------------------------------------------ the clauses shown with a row
def _cut(text, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n].rstrip() + " [cut]"


def clause_line(doc: str, label: str, text: str) -> str:
    return "%s %s: %s" % (doc, label, _cut(text, CLAUSE_CHARS))


def clause_texts(units: list, pairs: list) -> list:
    """[(document, label, the clause's text)] for the (document, label) pairs the row card names, in the card's order, for the clauses the documents hold."""
    from . import in_force_shown as ifs
    spans = ifs.context(units)[0]
    out = []
    for p in pairs or []:
        try:
            doc, lab = str(p[0]), str(p[1])
        except (IndexError, TypeError):
            continue
        for sp in spans.get(doc) or []:
            if str(sp.get("label") or "").strip().lower().strip(".") == lab.strip().lower().strip("."):
                out.append((doc, lab, str(sp.get("text") or "")))
                break
        if len(out) >= CLAUSES_PER_ROW:
            break
    return out


def ask_text(rows: list) -> str:
    """The user message of one ask: the fixed head, then each row as the checklist prints it with its clause lines. A row = a view plus 'clauses' [(doc, label, text)]."""
    out = [ASK_HEAD, "", "ROWS"]
    for n, v in enumerate(rows, 1):
        out += ["ROW %d" % n, "TITLE: %s" % v["title"], "PRINTED: %s" % (v["standard"] or ""), "CLAUSES:"]
        out += [clause_line(*c) for c in v.get("clauses") or []]
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------ the answer, checked by code
NO_CLAUSES = "no clause lines"


def _record(v: dict, n_row: int, limits: list, asked_at: float) -> dict:
    rec = {"row": n_row, "title": v["title"], "standard": v["standard"], "limits": limits, "asked_at": asked_at}
    if mode() == "1":                                                   # b31 S80: how many clause lines this row's ask carried (the cure needs them to act)
        rec["clauses_shown"] = len(v.get("clauses") or [])
    return rec


def read_answer(obj, chunk: list, rows: list, asked_at: float) -> tuple:
    """(records, unjudged) for the rows of one chunk (rows = the 1-based numbers of the chunk's rows in the checklist). A row the answer leaves out,
    or answers in a shape the schema does not allow, is unjudged ({row, title, error}); an entry kept holds the answer's own values and the derived kind."""
    got: dict = {}
    for it in (obj.get("items") if isinstance(obj, dict) else None) or []:
        try:
            got[int(it.get("n"))] = it
        except (AttributeError, TypeError, ValueError):
            continue
    recs, unj = [], []
    for n, v in enumerate(chunk, 1):
        row = rows[n - 1]
        it = got.get(n)
        if not isinstance(it, dict):
            unj.append({"row": row, "title": v["title"], "standard": v["standard"], "error": "no answer for this row"})
            continue
        lim = it.get("limits")
        bad = not isinstance(lim, list) or any(not isinstance(x, dict) or not {"limit", "limit_unit", "counted_as", "meets", "fails", "limit_itself_meets"} <= set(x) for x in lim)
        if bad:
            unj.append({"row": row, "title": v["title"], "standard": v["standard"], "error": "the answer breaks the schema"})
            continue
        ents = []
        for x in lim:
            kind, why = derive(x)
            if kind != "unknown" and not printed(v.get("standard"), x.get("limit")):
                kind, why = "unknown", NOT_PRINTED                         # b31 S60: an invented limit is never a kind
            ents.append({"limit": x.get("limit"), "limit_unit": str(x.get("limit_unit") or ""), "counted_as": str(x.get("counted_as") or ""), "meets": x.get("meets"),
                         "fails": x.get("fails"), "limit_itself_meets": x.get("limit_itself_meets"), "kind": kind, "why": why})
        recs.append(_record(v, row, ents, asked_at))
    return recs, unj


def run(views: list, clauses_of, prior: list, prior_unjudged: list, ask, now=None) -> tuple:
    """(new records, new unjudged, cost) for the rows the chain has not asked yet. clauses_of(view) -> [(doc, label, text)] for the row; ask(system, user,
    response_format) -> the brain's answer as a dict; it may raise: every row of that call is then unjudged and the job goes on. cost = {calls, chars, seconds}."""
    pending = todo(views, prior, prior_unjudged)
    cost = {"calls": 0, "chars": 0, "seconds": 0.0}
    new, unj = [], []
    at = float(now if now is not None else time.time())
    for i in range(0, len(pending), ROWS_PER_CALL):
        part = pending[i:i + ROWS_PER_CALL]
        chunk = [v for _n, v in part]
        try:
            shown = [dict(v, clauses=list(clauses_of(v) or [])) for v in chunk]
        except Exception:  # noqa: BLE001 - a row's clauses that cannot be read are none
            shown = [dict(v, clauses=[]) for v in chunk]
        user = ask_text(shown)
        cost["calls"] += 1
        cost["chars"] += len(SYSTEM) + len(user)
        t0 = time.time()
        try:
            obj = ask(SYSTEM, user, RESPONSE_FORMAT)
            r, u = read_answer(obj, shown, [n for n, _v in part], at)
            new += r
            unj += u
        except Exception as exc:  # noqa: BLE001 - a failed ask never ends the job: every row of it is unjudged, the error kept
            unj += [{"row": n, "title": v["title"], "standard": v["standard"], "error": type(exc).__name__} for n, v in part]
        cost["seconds"] = round(cost["seconds"] + (time.time() - t0), 3)
    return new, unj, cost


# ------------------------------------------------------------------ the row's kind for a sum, and what report records
def kind_for(records: list, unjudged: list, title, limit) -> tuple:
    """(kind, why) the answer gives a sum of the row `title` whose limit is `limit`: the kind of the row's entry that holds that limit. 'unknown' with the
    reason when the row has no answer, no entry holds the limit, or two entries with that limit give different kinds."""
    if not title:
        return "unknown", "the sum names no row of the checklist"
    lv = _num(limit)
    rec = next((r for r in records or [] if isinstance(r, dict) and r.get("title") == title), None)
    if rec is None:
        why = "the row's ask failed" if any(isinstance(u, dict) and u.get("title") == title for u in unjudged or []) else "the answer holds no entry for the row"
        return "unknown", why
    if mode() == "1" and rec.get("clauses_shown") == 0:
        return "unknown", NO_CLAUSES                                        # b31 S80: the ask held the printed standard alone; a kind read from it is not acted on (a record with no count reads as before)
    if lv is None:
        return "unknown", "the sum's limit is not a number"
    hits = [e for e in rec.get("limits") or [] if _num(e.get("limit")) == lv]
    if not hits:
        return "unknown", "the answer holds no entry for this limit of the row"
    kinds = {e.get("kind") for e in hits}
    if len(kinds) > 1:
        return "unknown", "the row's answer gives this limit more than one kind"
    k = kinds.pop()
    if not printed(rec.get("standard"), lv):
        return "unknown", NOT_PRINTED                                       # b31 S60: a record kept before the mend is read the same way
    if k not in ("at_most", "at_least", "more_than", "less_than"):
        return "unknown", str(hits[0].get("why") or "the answer derives no kind")
    return k, ""


def would(records: list, unjudged: list, s: dict) -> dict:
    """One limit_direction_would line for a listed number limit sum s = {label, title (the row's title or None), value, limit, kind (the brain's limit_kind), and optionally unit / value_unit / limit_unit (b31 S65: would = agree | would_override (a reversed direction only) | strictness | unit | unknown | no_row)."""
    rk, why = kind_for(records, unjudged, s.get("title"), s.get("limit"))
    ak = canon(s.get("kind"))
    out = {"label": str(s.get("label") or "")[:120], "row": s.get("title"), "value": s.get("value"), "limit": s.get("limit"), "asked_kind": ak or str(s.get("kind") or ""),
           "row_kind": rk}
    if rk == "unknown" and not s.get("title"):
        out.update(would="no_row", why=why)                                 # b31 S60: a sum that names no row keeps today's road and is counted apart
    elif rk == "unknown":
        out.update(would="unknown", why=why)
    elif not ak:
        out.update(would="unknown", why="the listed kind is none of the four kinds")
    else:
        out["would"] = would_word(ak, rk, s)
    return out


def would_word(listed, row_kind, s: dict) -> str:
    """(b31 S65) 'agree' (the same kind), 'unit' (the sum's value unit is not its limit's unit as the calculator reads them: nothing would act), 'strictness' (the
    two kinds point one way and differ only in strictness: the listed kind would run) or 'would_override' (a REVERSED direction: the row's kind would run)."""
    from . import calculate_call
    if listed == row_kind:
        return "agree"
    if calculate_call.limit_units_differ(s):
        return "unit"
    return "would_override" if calculate_call.limit_direction(listed) != calculate_call.limit_direction(row_kind) else "strictness"


def drop_side(records: list, unjudged: list, title, limit, kept_kind, refused_kind) -> str:
    """Which side of a prior-guard drop agrees with the row's kind: 'kept' (job-1's sum), 'refused' (the fix round's), 'neither' (the row's kind is a third
    kind) or 'unknown' (the row's kind is not known)."""
    rk, _why = kind_for(records, unjudged, title, limit)
    if rk == "unknown":
        return "unknown"
    ck, cr = canon(kept_kind), canon(refused_kind)
    return "kept" if ck == rk else ("refused" if cr == rk else "neither")


def note(listed, used) -> str:
    """(b31 S60) The sentence a result line of an overridden sum ends with: facts only, one per line."""
    from . import calculate_call
    w = calculate_call._KIND_WORDS
    return " Kind used: %s, worked out once for this row from its printed standard (the listing gave %s)." % (w.get(used, used), w.get(listed, listed))
