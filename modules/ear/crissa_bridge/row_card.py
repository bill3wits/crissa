"""The row card: which clauses speak to each checklist row, asked of the brain once per chain before the sums (b31 wave 11, S43; S44 slimmed it).

The rehearsals and the S39 replay showed that a checklist row's pointer ("where to look") names no clause in most rows, and that a pointer
that names one names it wrongly where the later papers speak to the same subject. Here the brain is asked, once for a chain, for each
checklist row: which clauses of which documents speak to the row's subject. Code reads no word of a standard; it checks the one fact a
program can check: that a named clause is one the document holds. (S44: the judgement of how a standard counts, its copied words and the
`would` line failed their round and left the card.)

ONE switch, CRISSA_FILL_ROW_CARD (code default and shipped value '0'):
  0       no ask; every ask and record is as without this module, to the character.
  report  the card is asked before the first sums ask of a chain's first job, and kept in the job's record (row_card, row_card_unjudged,
          row_card_cost) and in the list's review record; every other ask, list and check is as at 0, to the character.
No value acts: nothing is refused and no sum or text changes. A fix job of the chain reuses the card it finds in the held draft's record
and makes no ask.
"""
from __future__ import annotations

import os
import re
import time

ROW_CARD_ENV = "CRISSA_FILL_ROW_CARD"
ROWS_PER_CALL = 12            # rows in one ask; the rest go in the next ask
HEADING_CHARS = 70            # characters of a clause's heading line shown in the ask
HEADS_SHOWN_CHARS = 500       # characters of a document's opening lines shown in the ask
ANSWER_TOKENS = 4000
LISTING_WORD = re.compile(r"^\s*document\b\s*:?\s*", re.I)       # the word the listing opens each document with (S44: the brain copied it in front of a name)

SYSTEM = (
    "You read checklists and the documents a checklist is checked against. You answer with one JSON object and nothing else."
)

ASK_HEAD = (
    "Below are the documents of one job, then numbered checklist rows. Each document is listed with its name on a line of its own, its date, "
    "its opening lines and the labels of its numbered clauses, each label followed by the heading line of that clause. Each row is printed as "
    "the checklist prints it: its title, then its other printed cells (the standard and the place to look). For each row give "
    "\"clauses\": every clause of every document that speaks to the subject of the row, the later papers' clauses included, as a list of "
    "{\"doc\": the document's name as listed on its line, \"clause\": the label as listed}; an empty list when the documents hold nothing on the subject.\n"
    "Reply with JSON of this shape, one entry for each row, numbered as the rows are numbered: "
    "{\"items\": [{\"n\": 1, \"clauses\": [{\"doc\": \"...\", \"clause\": \"...\"}]}]}"
)

SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "n": {"type": "integer"},
            "clauses": {"type": "array", "items": {
                "type": "object", "properties": {"doc": {"type": "string"}, "clause": {"type": "string"}},
                "required": ["doc", "clause"], "additionalProperties": False}}},
        "required": ["n", "clauses"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "checklist_row_card", "schema": SCHEMA, "strict": True}}


def mode(env=None) -> str:
    """(CRISSA_FILL_ROW_CARD, code default '0'.) 'report' | '0'; any other value reads as '0' (no acting value exists)."""
    e = os.environ if env is None else env
    return "report" if str(e.get(ROW_CARD_ENV, "0")).strip().lower() == "report" else "0"


# ------------------------------------------------------------------ what a row is
def _norm(s) -> str:
    return " ".join(str(s or "").lower().split())


def row_view(row: dict) -> dict:
    """{title, standard}: the row's title and its other printed cells joined as the template prints them (the whole text, never cut)."""
    tn = _norm(row.get("title"))
    cells = [" ".join(str(t).split()) for t in row.get("printed") or [] if _norm(t) != tn]
    return {"title": " ".join(str(row.get("title") or "").split()), "standard": " | ".join(c for c in cells if c)}


def row_key(v: dict) -> tuple:
    return (str(v.get("title") or ""), str(v.get("standard") or ""))


# ------------------------------------------------------------------ the documents
def _cut(text, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n].rstrip() + " [cut]"


def _heading(label: str, text: str) -> str:
    line = str(text or "").splitlines()[0] if str(text or "").strip() else ""
    line = " ".join(line.split())
    if label and line.lower().startswith(label.lower()):
        line = line[len(label):].lstrip(" .:)-")
    return _cut(line, HEADING_CHARS)


def catalog(units: list, order: list | None = None) -> list:
    """[{file, date, heads, clauses: [(label, heading)]}] for the documents read, in `order` (names not read are left out; documents the order
    does not name follow in read order)."""
    from . import in_force_shown as ifs
    spans, dates, heads = ifs.context(units)
    names = [f for f in (order or []) if f in spans] + [f for f in spans if f not in (order or [])]
    out = []
    for f in names:
        out.append({"file": f, "date": ifs.date_words(dates.get(f)), "heads": list(heads.get(f) or []),
                    "clauses": [(str(sp["label"]), _heading(str(sp["label"]), sp.get("text"))) for sp in spans[f] if sp.get("label")]})
    return out


def head_text(cat: list) -> str:
    """The ask's documents section, once for every document of the job."""
    out = ["DOCUMENTS"]
    for c in cat:
        out.append("DOCUMENT")
        out.append(str(c["file"]))                                  # S44: the name stands alone on its line, to be copied whole
        if c.get("date"):
            out.append("DATED: %s" % c["date"])
        out.append("OPENING LINES: %s" % _cut(" | ".join(c.get("heads") or []), HEADS_SHOWN_CHARS))
        out.append("CLAUSES:")
        out += ["%s %s" % (lab, hd) for lab, hd in c["clauses"]]
        out.append("")
    return "\n".join(out)


def ask_text(cat: list, chunk: list) -> str:
    """The user message of one ask: the fixed head, the documents, then each row as the checklist prints it."""
    out = [ASK_HEAD, "", head_text(cat), "ROWS"]
    for n, v in enumerate(chunk, 1):
        out += ["ROW %d" % n, "TITLE: %s" % v["title"], "PRINTED: %s" % (v["standard"] or "")]
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------ the answer, checked by code
def _label_key(s) -> str:
    return str(s or "").strip().lower().strip(".")


def _record(v: dict, n_row: int, clauses: list, not_found: list, asked_at: float) -> dict:
    return {"row": n_row, "title": v["title"], "standard": v["standard"], "clauses": clauses, "not_found": not_found, "asked_at": asked_at}


def _listed(name: str, low: dict):
    """The listed document a `doc` of the answer names: the name as listed (any capitals), else the name with the listing's own leading word
    taken off ('DOCUMENT <name>': S44). None when it is neither."""
    n = str(name).strip().lower()
    if n in low:
        return low[n]
    m = LISTING_WORD.match(str(name))
    if m:
        return low.get(str(name)[m.end():].strip().lower())
    return None


def read_answer(obj, chunk: list, rows: list, cat: list, asked_at: float) -> tuple:
    """(records, unjudged) for the rows of one chunk (rows = the 1-based numbers of the chunk's rows in the checklist). A row the answer
    leaves out, or answers in a shape the schema does not allow, is unjudged ({row, title, error}); a clause the document list does not hold
    goes to not_found."""
    held = {c["file"]: {_label_key(lab) for lab, _h in c["clauses"]} for c in cat}
    low = {f.lower(): f for f in held}
    got: dict = {}
    for it in (obj.get("items") if isinstance(obj, dict) else None) or []:
        try:
            got[int(it.get("n"))] = it
        except (AttributeError, TypeError, ValueError):
            continue
    recs: list = []
    unj: list = []
    for n, v in enumerate(chunk, 1):
        row = rows[n - 1]
        it = got.get(n)
        if not isinstance(it, dict):
            unj.append({"row": row, "title": v["title"], "standard": v["standard"], "error": "no answer for this row"})
            continue
        cl = it.get("clauses")
        bad = (not isinstance(cl, list)
               or any(not isinstance(x, dict) or not isinstance(x.get("doc"), str) or not isinstance(x.get("clause"), str) for x in cl))
        if bad:
            unj.append({"row": row, "title": v["title"], "standard": v["standard"], "error": "the answer breaks the schema"})
            continue
        kept: list = []
        lost: list = []
        for x in cl:
            f = _listed(x["doc"], low)
            pair = [f if f else x["doc"].strip(), x["clause"].strip()]
            if f and _label_key(x["clause"]) in held[f]:
                if pair not in kept:
                    kept.append(pair)
            elif pair not in lost:
                lost.append(pair)
        recs.append(_record(v, row, kept, lost, asked_at))
    return recs, unj


def todo(views: list, prior: list, prior_unjudged: list) -> list:
    """[(row number, view)] of the rows no earlier ask of the chain answered or failed (a row is asked once per chain)."""
    have = {row_key(r) for r in (prior or []) + (prior_unjudged or []) if isinstance(r, dict)}
    return [(i, v) for i, v in enumerate(views, 1) if row_key(v) not in have]


def run(views: list, cat: list, prior: list, prior_unjudged: list, ask, now=None) -> tuple:
    """(new records, new unjudged, cost) for the rows the chain has not asked yet. ask(system, user, response_format) -> the brain's answer as a
    dict; it may raise: every row of that call is then unjudged and the job goes on. cost = {calls, chars, seconds}."""
    pending = todo(views, prior, prior_unjudged)
    cost = {"calls": 0, "chars": 0, "seconds": 0.0}
    new: list = []
    unj: list = []
    at = float(now if now is not None else time.time())
    for i in range(0, len(pending), ROWS_PER_CALL):
        part = pending[i:i + ROWS_PER_CALL]
        chunk = [v for _n, v in part]
        user = ask_text(cat, chunk)
        cost["calls"] += 1
        cost["chars"] += len(SYSTEM) + len(user)
        t0 = time.time()
        try:
            obj = ask(SYSTEM, user, RESPONSE_FORMAT)
            r, u = read_answer(obj, chunk, [n for n, _v in part], cat, at)
            new += r
            unj += u
        except Exception as exc:  # noqa: BLE001 - a failed ask never ends the job: every row of it is unjudged, the error kept
            unj += [{"row": n, "title": v["title"], "standard": v["standard"], "error": type(exc).__name__} for n, v in part]
        cost["seconds"] = round(cost["seconds"] + (time.time() - t0), 3)
    return new, unj, cost
