"""What a later clause does to the earlier clause it names, judged by the brain once and checked by code (b31 wave 11, S33).

The fact of writing that in_force_shown.changers proves is: a later document, tied to an earlier one by its opening lines, has a numbered
clause that NAMES a clause of the earlier document. Whether that later clause is a term the parties set or a paper reporting what the earlier document provides is a reading of
meaning, and no list of words decides it. Here the brain is asked for that reading, once per UNIT in a job's chain (S35: a unit is a later clause,
(earlier document, later document, later clause): the standing belongs to the later clause, whichever clause of the earlier document it names),
and code verifies the one thing it can: that the words the brain copies stand letter for letter in the later clause. Every pair a consumer can
form (the block, the proof, the fix lines) is admitted at 1 only when its unit was judged 'sets' with its words found.

ONE switch, CRISSA_FILL_LATER_EFFECT (code default and shipped value '1' since build 31, 26 Dec), which matters only where CRISSA_FILL_IN_FORCE_SHOWN is on
(without it no pair exists and no ask is made):
  report  the ask is made and the answers are kept in the job's record (later_effect, later_effect_would); every block, bracket, proof and
          fix line is exactly as it is without this module.
  1       a pair that is not 'sets' with found words is treated exactly as if the later paper did not tie: not shown first, no bracket,
          not offered to the proof, not named in any reason or fix line. ONE predicate (admits) decides it for the three readers.
  0       no ask is made; everything as before.
A list with no record of this kind (an old list) has no judged pair, so at 1 it has no pair.
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import re
import time

LATER_EFFECT_ENV = "CRISSA_FILL_LATER_EFFECT"
PAIRS_PER_CALL = 12            # units in one ask; the rest go in the next ask
CLAUSE_SHOWN_CHARS = 2500      # characters of one clause shown in the ask (the verification reads the whole clause)
HEADS_SHOWN_CHARS = 500
ANSWER_TOKENS = 1800
EFFECTS = ("sets", "reports", "unclear")

SYSTEM = (
    "You read clauses of legal documents and say what one clause does to another. You answer with one JSON object and nothing else."
)

ASK_HEAD = (
    "Each numbered item below holds the opening lines of an earlier document, the opening lines of a later document and one numbered clause of "
    "the later document. For each item, read the opening lines of the later document, which say what kind of paper it is and who makes it, then "
    "read the later clause and say what standing it has toward the earlier document. Give one value:\n"
    "\"sets\": the later clause is a term of an agreement or instrument: it replaces, deletes, adds to, alters or confirms what the earlier "
    "document provides, from some date.\n"
    "\"reports\": the later clause tells a reader what the earlier document provides, as a reminder, a summary or one side's reading of it, "
    "and the earlier document's terms stay as they are.\n"
    "\"unclear\": the opening lines and the later clause support neither reading.\n"
    "In \"words\" copy, letter for letter and in a row, the words of the later clause that show your value (at most 40 words).\n"
    "Reply with JSON of this shape, one entry for each item, numbered as the items are numbered: "
    "{\"items\": [{\"n\": 1, \"effect\": \"sets\", \"words\": \"...\"}]}"
)

SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "effect": {"type": "string", "enum": list(EFFECTS)}, "words": {"type": "string"}},
        "required": ["n", "effect", "words"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "later_clause_standing", "schema": SCHEMA, "strict": True}}


def mode(env=None) -> str:
    """(CRISSA_FILL_LATER_EFFECT, code default '1' since build 31, 26 Dec.) '1' | 'report' | '0'."""
    e = os.environ if env is None else env
    v = str(e.get(LATER_EFFECT_ENV, "1")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def key_of(earlier, later, later_clause) -> tuple:
    """The key of a UNIT: a later clause toward an earlier document."""
    return (str(earlier), str(later), str(later_clause))


# ------------------------------------------------------------------ the one predicate
_JUDGED: contextvars.ContextVar = contextvars.ContextVar("later_effect_judged", default=None)
_UNJUDGED: contextvars.ContextVar = contextvars.ContextVar("later_effect_unjudged", default=None)


def judged_map(records) -> dict:
    """{unit key: record} of the kept records (a list of dicts as the job's record writes them). A record of the older per-pair shape (no
    `names`) reads as unjudged."""
    out: dict = {}
    for r in records or []:
        if isinstance(r, dict) and r.get("later") is not None and "names" in r:
            out[key_of(r.get("earlier"), r.get("later"), r.get("later_clause"))] = r
    return out


def scope(judged, unjudged=None):
    """A context in which the readers (in_force_shown.changers, review_call.in_force_hit) see these judged units. judged None = no change of
    what is seen (a reader outside any scope at mode 1 sees no pair). unjudged: a list the readers append to (admits) each unit they met with
    no judgement."""
    if judged is None:
        return contextlib.nullcontext()

    @contextlib.contextmanager
    def _cm():
        tok = _JUDGED.set(judged)
        tok2 = _UNJUDGED.set(unjudged)
        try:
            yield
        finally:
            _UNJUDGED.reset(tok2)
            _JUDGED.reset(tok)
    return _cm()


def scope_of_record(record, unjudged=None):
    """The scope of a review record: its judged units, kept by the job that made the list (record['later_effect']); {} when it has none."""
    return scope(judged_map((record or {}).get("later_effect")) if isinstance(record, dict) else {}, unjudged)


def is_change(rec) -> bool:
    return isinstance(rec, dict) and rec.get("effect") == "sets" and bool(rec.get("found"))


def admits(earlier, clause, later, later_clause, env=None, where="") -> bool:
    """True when the pair (clause `clause` of `earlier`, clause `later_clause` of `later`) stands as a pair. The standing is the LATER CLAUSE's:
    the unit (earlier, later, later_clause) is looked up and `clause` is ignored. Always True unless the in-force switch and
    CRISSA_FILL_LATER_EFFECT are both at 1; then only a unit judged 'sets' with its words found. A unit with no judgement is not admitted at 1
    and, at 1 and at report, is appended (with `where`: block | proof | fix-line) to the scope's unjudged list."""
    from . import in_force_shown
    e = os.environ if env is None else env
    m = mode(e)
    if not in_force_shown.on(e) or m == "0":
        return True
    judged = _JUDGED.get()
    rec = (judged or {}).get(key_of(earlier, later, later_clause))
    if rec is None:
        col = _UNJUDGED.get()
        if col is not None and judged is not None:
            item = {"earlier": str(earlier), "clause": str(clause), "later": str(later), "later_clause": str(later_clause), "where": str(where)}
            if item not in col:
                col.append(item)
    if m != "1":
        return True
    return is_change(rec)


# ------------------------------------------------------------------ the ask
def _cut(text: str, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n].rstrip() + " [cut]"


def candidates(ctx: tuple, pairs: list) -> list:
    """The units to judge, each with the texts the ask shows. ctx = in_force_shown.context(units); pairs = [(earlier file, earlier clause label,
    changer dict {later, clause, date})]: the unit is (earlier file, later, later clause) and keeps the earlier labels it names (`names`)."""
    from . import helpers_call as hc
    from . import in_force_shown as ifs
    spans, dates, heads = ctx
    out: list = []
    at: dict = {}
    for f, lab, ch in pairs:
        k = key_of(f, ch["later"], ch["clause"])
        if k in at:
            if str(lab) not in at[k]["names"]:
                at[k]["names"].append(str(lab))
            continue
        at[k] = {
            "earlier": f, "later": ch["later"], "later_clause": ch["clause"], "names": [str(lab)],
            "earlier_date": ifs.date_words(dates.get(f)), "later_date": ifs.date_words(ch.get("date") or dates.get(ch["later"])),
            "earlier_heads": list(heads.get(f) or []),
            "later_text": " ".join(str(sp.get("text") or "") for sp in hc._wh_block(spans.get(ch["later"]) or [], ch["clause"])),
            "later_heads": list(heads.get(ch["later"]) or [])}
        out.append(at[k])
    return out


def ask_text(chunk: list) -> str:
    """The user message of one ask: the fixed head, then each unit as facts."""
    out = [ASK_HEAD, ""]
    for n, c in enumerate(chunk, 1):
        out += ["ITEM %d" % n,
                "EARLIER DOCUMENT: %s%s" % (c["earlier"], (", dated %s" % c["earlier_date"]) if c.get("earlier_date") else ""),
                "OPENING LINES OF THE EARLIER DOCUMENT: %s" % _cut(" | ".join(c.get("earlier_heads") or []), HEADS_SHOWN_CHARS),
                "LATER DOCUMENT: %s%s" % (c["later"], (", dated %s" % c["later_date"]) if c.get("later_date") else ""),
                "OPENING LINES OF THE LATER DOCUMENT: %s" % _cut(" | ".join(c.get("later_heads") or []), HEADS_SHOWN_CHARS),
                "LATER CLAUSE %s: %s" % (c["later_clause"], _cut(c["later_text"], CLAUSE_SHOWN_CHARS)),
                ""]
    return "\n".join(out)


def words_found(words: str, later_text: str) -> bool:
    """True when the words stand letter for letter in a row in the later clause (the token reading the quotation proof uses: every word and
    number, capitals, spaces and punctuation left out of the comparison). Two words or more."""
    from . import review_call
    q = review_call.quote_toks(words)
    if len(q) < 2:
        return False
    for text in (later_text, review_call.document_words_only(later_text)):
        if review_call._run_at(q, review_call.quote_toks(text)) >= 0:
            return True
    return False


def _record(c: dict, effect: str, words: str, found: bool, asked_at: float, **extra) -> dict:
    return dict({"earlier": c["earlier"], "later": c["later"], "later_clause": c["later_clause"], "names": list(c.get("names") or []),
                 "effect": effect, "words": words, "found": bool(found), "asked_at": asked_at}, **extra)


def read_answer(obj, chunk: list, asked_at: float) -> list:
    """One record per unit of the chunk from the brain's answer; a unit the answer misses or reads wrongly is 'unclear'. 'sets' whose words
    are not found in the later clause is stored 'unclear' (claimed kept)."""
    got: dict = {}
    for it in (obj.get("items") if isinstance(obj, dict) else None) or []:
        try:
            got[int(it.get("n"))] = it
        except (AttributeError, TypeError, ValueError):
            continue
    out: list = []
    for n, c in enumerate(chunk, 1):
        it = got.get(n)
        if not isinstance(it, dict):
            out.append(_record(c, "unclear", "", False, asked_at, error="no answer for this item"))
            continue
        eff = str(it.get("effect") or "").strip().lower()
        words = re.sub(r"\s+", " ", str(it.get("words") or "")).strip()[:600]
        if eff not in EFFECTS:
            out.append(_record(c, "unclear", words, False, asked_at, error="no usable value"))
            continue
        found = words_found(words, c["later_text"])
        if eff == "sets" and not found:
            out.append(_record(c, "unclear", words, False, asked_at, claimed="sets"))
        else:
            out.append(_record(c, eff, words, found, asked_at))
    return out


def judge(cands: list, prior: list, ask, now=None) -> tuple:
    """(new records, cost) for the candidate units the chain has not judged yet. ask(system, user, response_format) -> the brain's answer as a
    dict; it may raise: every unit of that call is then 'unclear' with the error kept and the job goes on. A unit is asked once per chain: the
    prior records (also those that failed) are never asked again. cost = {calls, chars, pairs} (pairs = units asked)."""
    have = set(judged_map(prior))
    todo = [c for c in cands if key_of(c["earlier"], c["later"], c["later_clause"]) not in have]
    new: list = []
    cost = {"calls": 0, "chars": 0, "pairs": len(todo)}
    at = float(now if now is not None else time.time())
    for i in range(0, len(todo), PAIRS_PER_CALL):
        chunk = todo[i:i + PAIRS_PER_CALL]
        user = ask_text(chunk)
        cost["calls"] += 1
        cost["chars"] += len(SYSTEM) + len(user)
        try:
            obj = ask(SYSTEM, user, RESPONSE_FORMAT)
            new += read_answer(obj, chunk, at)
        except Exception as exc:  # noqa: BLE001 - a failed ask never ends the job: every unit of it is unclear, the error kept
            new += [_record(c, "unclear", "", False, at, error=type(exc).__name__) for c in chunk]
    return new, cost


def would_drop(records: list) -> list:
    """The PAIRS mode 1 drops: [{earlier, clause, later, later_clause, effect}], one per earlier clause a unit names, of every unit that is not
    'sets' with found words."""
    return [{"earlier": r.get("earlier"), "clause": lab, "later": r.get("later"), "later_clause": r.get("later_clause"), "effect": r.get("effect")}
            for r in records or [] if isinstance(r, dict) and not is_change(r) for lab in (r.get("names") or [None])]


# ================================================================== SUBJECT PAIRS (b31 12-28, CRISSA_FILL_SUBJECT_PAIRS)
# A later paper may change a term WITHOUT naming the earlier clause's number (an amendment's section 8 sets the security deposit; the lease's clause 6.1
# states it). The number-naming reading above never makes that pair. The row card (row_card.py) already records which clauses of which documents speak to
# each checklist row; here a later clause that sits on a card row beside clauses of an earlier, tied document, and names none of them, becomes a SUBJECT
# UNIT. The brain is asked once, from a closed list (the earlier clauses the card row lists, plus the clause that defines a term both write), which of them
# the later clause changes; code keeps a pick only when a fact of writing backs it (see proof). The kept pair goes into the same record shape as above.
#   0       nothing is asked, nothing is kept; every ask, record and text is as without this section, to the character.
#   report  the ask is made and the records kept (later_effect_subject, later_effect_subject_cost, subject_pairs_would, and in the review record
#           figure_in_force_subject_would, quote_in_force_subject_would); no reader sees a subject pair.
#   1       the readers (the block, the quotation hold, the figure check, the limit rules) see the subject pairs as pairs.
# Needs CRISSA_FILL_ROW_CARD at report (the card is the subject record) and the in-force + later-effect switches on; without the card nothing is made.
SUBJECT_ENV = "CRISSA_FILL_SUBJECT_PAIRS"
SUBJECT_PER_CALL = 4            # units in one subject ask
SUBJECT_OFFERED_MAX = 8         # earlier clauses offered for one unit
SUBJECT_ANSWER_TOKENS = 1800

SUBJECT_ASK_HEAD = (
    "Each numbered item below holds the opening lines of an earlier document and of a later document, one numbered clause of the later document, and "
    "clauses of the earlier document that a checklist row lists beside it. For each item say what standing the later clause has toward the earlier document "
    "(\"sets\", \"reports\" or \"unclear\", as defined below), copy in \"words\" the later clause's own words that show it (at most 40 words, letter for letter), and "
    "give in \"changes\" the labels of the listed earlier clauses whose terms the later clause replaces, alters or deletes; an empty list when it changes none "
    "of them.\n"
    "\"sets\": the later clause is a term of an agreement or instrument: it replaces, deletes, adds to, alters or confirms what the earlier "
    "document provides, from some date.\n"
    "\"reports\": the later clause tells a reader what the earlier document provides, as a reminder, a summary or one side's reading of it, "
    "and the earlier document's terms stay as they are.\n"
    "\"unclear\": the opening lines and the later clause support neither reading.\n"
    "Reply with JSON of this shape, one entry for each item, numbered as the items are numbered: "
    "{\"items\": [{\"n\": 1, \"effect\": \"sets\", \"words\": \"...\", \"changes\": [\"6.1\"]}]}"
)

SUBJECT_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "effect": {"type": "string", "enum": list(EFFECTS)}, "words": {"type": "string"},
                       "changes": {"type": "array", "items": {"type": "string"}}},
        "required": ["n", "effect", "words", "changes"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}
SUBJECT_RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "later_clause_subject", "schema": SUBJECT_SCHEMA, "strict": True}}


def subject_mode(env=None) -> str:
    """(CRISSA_FILL_SUBJECT_PAIRS, code default '0'.) '0' | 'report' | '1'; any other value reads as '0'."""
    e = os.environ if env is None else env
    v = str(e.get(SUBJECT_ENV, "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report" if v == "report" else "0"


def is_subject(rec) -> bool:
    return isinstance(rec, dict) and rec.get("by") == "subject"


def plain(records) -> list:
    """The records without subject records (the number-naming reading's own)."""
    return [r for r in records or [] if not is_subject(r)]


def _canon(x) -> str:
    return str(x or "").lower().strip(". ")


def _norm_terms(text) -> str:
    from . import helpers_call as hc
    return " " + " ".join(hc._wh_sing(w) for w in hc._wh_norm(text).split()) + " "


def _block_text(spans: dict, f: str, lab: str) -> str:
    from . import helpers_call as hc
    return " ".join(str(sp.get("text") or "") for sp in hc._wh_block(spans.get(f) or [], lab))


def subject_candidates(ctx: tuple, files: list, card: list) -> list:
    """The SUBJECT UNITS: [{earlier, later, later_clause, rows, offered, defined, earlier_date, later_date, earlier_heads, later_heads, later_text,
    earlier_texts {label: text}}]. For each card row and each tied pair (earlier E, later L: L's first date is later, L's opening lines tie it to E): each
    clause of L the row lists that is not already a unit of the number-naming reading toward E. Offered = the clauses of E the same row lists, plus (one hop)
    the clause of E that DEFINES a term which both the later clause and an offered clause write (the document's own definition lines, helpers_call._wh_defs).
    ctx = in_force_shown.context(units); files = the documents in the order given; card = the job's row_card records. No word of a clause decides anything."""
    from . import helpers_call as hc
    from . import in_force_shown as ifs
    spans, dates, heads = ctx
    have = {key_of(c["earlier"], c["later"], c["later_clause"]) for c in hc.later_effect_cands(ctx, files)}
    defs = {f: hc._wh_defs(spans.get(f) or []) for f in files}
    labels = {f: {str(sp["label"]) for sp in (spans.get(f) or []) if sp.get("label")} for f in files}
    out: list = []
    at: dict = {}
    for row in card or []:
        if not isinstance(row, dict):
            continue
        cl = [(str(c[0]), str(c[1])) for c in row.get("clauses") or [] if isinstance(c, (list, tuple)) and len(c) == 2]
        for E in files:
            if E not in dates:
                continue
            for L in files:
                if L == E or L not in dates or dates[L] <= dates[E] or not ifs.ties(L, E, heads, dates):
                    continue
                offered = list(dict.fromkeys(l for f, l in cl if f == E and l in labels[E]))
                if not offered:
                    continue
                for lab in dict.fromkeys(l for f, l in cl if f == L and l in labels[L]):
                    k = key_of(E, L, lab)
                    if k in have:
                        continue
                    if k not in at:
                        at[k] = {"earlier": E, "later": L, "later_clause": lab, "rows": [], "offered": [], "defined": [],
                                 "earlier_date": ifs.date_words(dates.get(E)), "later_date": ifs.date_words(dates.get(L)),
                                 "earlier_heads": list(heads.get(E) or []), "later_heads": list(heads.get(L) or []),
                                 "later_text": _block_text(spans, L, lab), "earlier_texts": {}}
                        out.append(at[k])
                    u = at[k]
                    if row.get("row") is not None and row.get("row") not in u["rows"]:
                        u["rows"].append(row.get("row"))
                    for o in offered:
                        if o not in u["offered"]:
                            u["offered"].append(o)
    for u in out:
        E = u["earlier"]
        ltxt = _norm_terms(u["later_text"])
        for term, (dlab, _line) in sorted(defs.get(E, {}).items()):
            if dlab in u["offered"] or dlab not in labels[E] or (" " + term + " ") not in ltxt:
                continue
            if any((" " + term + " ") in _norm_terms(_block_text(spans, E, o)) for o in u["offered"]):
                u["offered"].append(dlab)
                u["defined"].append(dlab)
        u["offered"] = u["offered"][:SUBJECT_OFFERED_MAX]
        u["earlier_texts"] = {o: _block_text(spans, E, o) for o in u["offered"]}
    return out


def subject_ask_text(chunk: list) -> str:
    """The user message of one subject ask: the fixed head, then each unit as facts."""
    out = [SUBJECT_ASK_HEAD, ""]
    for n, c in enumerate(chunk, 1):
        out += ["ITEM %d" % n,
                "EARLIER DOCUMENT: %s%s" % (c["earlier"], (", dated %s" % c["earlier_date"]) if c.get("earlier_date") else ""),
                "OPENING LINES OF THE EARLIER DOCUMENT: %s" % _cut(" | ".join(c.get("earlier_heads") or []), HEADS_SHOWN_CHARS),
                "LATER DOCUMENT: %s%s" % (c["later"], (", dated %s" % c["later_date"]) if c.get("later_date") else ""),
                "OPENING LINES OF THE LATER DOCUMENT: %s" % _cut(" | ".join(c.get("later_heads") or []), HEADS_SHOWN_CHARS),
                "LATER CLAUSE %s: %s" % (c["later_clause"], _cut(c["later_text"], CLAUSE_SHOWN_CHARS))]
        out += ["EARLIER CLAUSE %s: %s" % (o, _cut(c["earlier_texts"].get(o), CLAUSE_SHOWN_CHARS)) for o in c["offered"]]
        out.append("")
    return "\n".join(out)


def proof(earlier_text: str, later_text: str, earlier_label: str, defs_of_earlier: dict) -> str:
    """'' or the fact of writing that backs a pick: (a) the two clauses each state a figure of the same unit (money, percent, a period with its whole unit:
    limit_source.figure_units; a bare date or a count of things is no unit), or (b) the later clause writes a term the earlier clause defines
    (defs_of_earlier = helpers_call._wh_defs of the earlier document: {term: (label of the defining clause, line)})."""
    from . import limit_source as ls
    common = sorted(ls.figure_units(earlier_text) & ls.figure_units(later_text))
    if common:
        return "unit " + ", ".join(common)
    lt = _norm_terms(later_text)
    for term, (dlab, _line) in sorted((defs_of_earlier or {}).items()):
        if _canon(dlab) == _canon(earlier_label) and (" " + term + " ") in lt:
            return "defines " + term
    return ""


def _subject_record(c: dict, effect: str, words: str, found: bool, asked_at: float, names=None, picked=None, unproved=None, proofs=None, **extra) -> dict:
    return dict({"earlier": c["earlier"], "later": c["later"], "later_clause": c["later_clause"], "names": list(names or []), "effect": effect,
                 "words": words, "found": bool(found), "by": "subject", "rows": list(c.get("rows") or []), "offered": list(c.get("offered") or []),
                 "picked": list(picked or []), "picked_unproved": list(unproved or []), "proof": dict(proofs or {}), "asked_at": asked_at}, **extra)


def read_subject_answer(obj, chunk: list, defs: dict, asked_at: float) -> list:
    """One record per unit from the brain's answer. Kept (names) = a label the item offered, in a unit whose effect is 'sets' with its words found in
    the later clause, and a proof (a fact of writing) backs; a pick that is offered but unproved is listed in picked_unproved and makes no pair. defs = {earlier
    document: helpers_call._wh_defs of it}."""
    got: dict = {}
    for it in (obj.get("items") if isinstance(obj, dict) else None) or []:
        try:
            got[int(it.get("n"))] = it
        except (AttributeError, TypeError, ValueError):
            continue
    out: list = []
    for n, c in enumerate(chunk, 1):
        it = got.get(n)
        if not isinstance(it, dict):
            out.append(_subject_record(c, "unclear", "", False, asked_at, error="no answer for this item"))
            continue
        eff = str(it.get("effect") or "").strip().lower()
        words = re.sub(r"\s+", " ", str(it.get("words") or "")).strip()[:600]
        if eff not in EFFECTS:
            out.append(_subject_record(c, "unclear", words, False, asked_at, error="no usable value"))
            continue
        found = words_found(words, c["later_text"])
        if eff == "sets" and not found:
            out.append(_subject_record(c, "unclear", words, False, asked_at, claimed="sets"))
            continue
        raw = it.get("changes") if isinstance(it.get("changes"), list) else []
        by_canon = {_canon(o): o for o in c["offered"]}
        picked = list(dict.fromkeys(by_canon[_canon(x)] for x in raw if isinstance(x, str) and _canon(x) in by_canon))
        names: list = []
        unproved: list = []
        proofs: dict = {}
        if eff == "sets" and found:
            for lab in picked:
                why = proof(c["earlier_texts"].get(lab, ""), c["later_text"], lab, defs.get(c["earlier"]) or {})
                if why:
                    names.append(lab)
                    proofs[lab] = why
                else:
                    unproved.append(lab)
        out.append(_subject_record(c, eff, words, found, asked_at, names, picked, unproved, proofs))
    return out


def judge_subject(cands: list, prior: list, defs: dict, ask, now=None) -> tuple:
    """(new records, cost) for the subject units the chain has not asked yet (a unit is asked once per chain; the prior records, also those that failed,
    are never asked again). ask(system, user, response_format) -> the brain's answer as a dict; it may raise: every unit of that call is then 'unclear'
    with the error kept. cost = {calls, chars, pairs}."""
    have = set(judged_map(prior))
    todo = [c for c in cands if key_of(c["earlier"], c["later"], c["later_clause"]) not in have]
    new: list = []
    cost = {"calls": 0, "chars": 0, "pairs": len(todo)}
    at = float(now if now is not None else time.time())
    for i in range(0, len(todo), SUBJECT_PER_CALL):
        chunk = todo[i:i + SUBJECT_PER_CALL]
        user = subject_ask_text(chunk)
        cost["calls"] += 1
        cost["chars"] += len(SYSTEM) + len(user)
        try:
            obj = ask(SYSTEM, user, SUBJECT_RESPONSE_FORMAT)
            new += read_subject_answer(obj, chunk, defs, at)
        except Exception as exc:  # noqa: BLE001 - a failed ask never ends the job: every unit of it is unclear, the error kept
            new += [_subject_record(c, "unclear", "", False, at, error=type(exc).__name__) for c in chunk]
    return new, cost


def subject_kept(records) -> list:
    """The subject records that make a pair: 'sets' with its words found and at least one proved label."""
    return [r for r in records or [] if is_subject(r) and is_change(r) and r.get("names")]


def subject_would(records) -> list:
    """What 1 would pair (labels, proofs and rows only): [{earlier, later, later_clause, names, proof, rows}]."""
    return [{"earlier": r.get("earlier"), "later": r.get("later"), "later_clause": r.get("later_clause"), "names": list(r.get("names") or []),
             "proof": dict(r.get("proof") or {}), "rows": list(r.get("rows") or [])} for r in subject_kept(records)]


def records(rec, env=None, force: bool = False) -> list | None:
    """The later-effect records the four readers use, from a job's record or a review record (both keep `later_effect` and `later_effect_subject`):
    the number-naming records alone unless CRISSA_FILL_SUBJECT_PAIRS is '1' (or force), then those plus the subject records that make a pair. At 0 and at
    report it is the SAME list object the record holds."""
    base = rec.get("later_effect") if isinstance(rec, dict) else None
    if not (force or subject_mode(env) == "1") or not isinstance(rec, dict):
        return base
    keep = subject_kept(rec.get("later_effect_subject"))
    if not keep:
        return base
    return plain(base) + [dict(r) for r in keep]


_FORCE: contextvars.ContextVar = contextvars.ContextVar("later_effect_subject_force", default=False)


@contextlib.contextmanager
def force_subject():
    """A context in which the readers see the subject pairs whatever the switch says (the would-lines at report only: what 1 would have done)."""
    tok = _FORCE.set(True)
    try:
        yield
    finally:
        _FORCE.reset(tok)


def subject_reading(env=None) -> bool:
    """True when the readers may see subject pairs: the switch at 1, or a forced would-reading."""
    return subject_mode(env) == "1" or bool(_FORCE.get())


def in_subject_scope(file: str, lab: str) -> list:
    """The subject records of the current scope that change clause `lab` of `file`: one that names the label itself, or a clause that `lab` stands
    under ('6.1.1' is under '6.1'). [] outside a scope and when the readers may not see subject pairs."""
    if not subject_reading():
        return []
    out = []
    for r in (_JUDGED.get() or {}).values():
        if is_subject(r) and is_change(r) and r.get("earlier") == file:
            for n in r.get("names") or []:
                want, have = _canon(n), _canon(lab)
                if have and want and (have == want or have.startswith(want + ".")):
                    out.append(r)
                    break
    return out
