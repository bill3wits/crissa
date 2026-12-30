"""b31 S71 (CRISSA_FILL_ABSENCE_CLAIMS 0 | report | 1; ships 0): AN ABSENCE CLAIM IS TURNED INTO A DATUM BY THE BRAIN AND CHECKED BY THE KIT.

The fault: a row QUOTES a real clause and then says in prose that the documents do not address some point, while another clause of the
documents carries the point (a stored lease: 'The Lease does not expressly allow affiliate or successor transfers without consent' beside a
Lease that allows them at 11.3; 'No return provision is stated' beside a 45-day return at 6.3). The row does not read Not stated, so the
search proof (not_stated_proof) never sees it, and the quotation proof passes it because the quotation it carries is true.

What a first-pass reviewer does: reads the finding's claim of silence and looks for the point in the documents. Here the two halves are split
by who can do them:
  1. THE BRAIN (one strict-schema question per list, after the fill and before the checker): for each finding cell, the points the finding
     says the documents do NOT address / do not state / are silent on, one short phrase each in the finding's own words (an empty list when
     the finding claims no absence). No word list in code decides what an absence claim is; the brain's answer in the schema does.
  2. THE KIT picks, for each point, the CANDIDATE clauses (the kit's own meaning rule, review_call.concepts, at least half the point's concepts).
  3. THE BRAIN (the second strict-schema question, S72) says for each candidate whether its words address the point. The checker reads only
     that answer: a clause found = the claim is doubted: recorded (absence_claims), and at 1 the row is held with the clause NAMED with its
     document and a fix line that asks for that clause's words quoted and whether they address the point. It never says which answer to keep.

THE LIMIT, MEASURED (S71, share RESULT-20261226-b31-absence-claims.md): a word tie cannot be the verdict. S72: the kit only picks CANDIDATE
clauses with a LOOSE tie (at least half the point's concepts, in the point's scoped document, in document order, at most CAND_CAP) and asks the
brain a SECOND strict-schema question (per list, in chunks): for each candidate, do its words ADDRESS the point (a closed enum). Only an
'addresses' answer makes the verdict clause_carries and, at 1, the hold, naming only those clauses. The first question also gives each point its
SCOPE (a closed enum: the job's own document names, or all); candidates are taken only from the scoped document.

Switch CRISSA_FILL_ABSENCE_CLAIMS (code default and shipped value '0'):
  0       nothing is asked, nothing is recorded: every ask, list and checker result is as without this module, to the character.
  report  the question is asked once for the list's cells that no earlier ask of the chain answered; the answer goes into the list's record
          (absence_asked, absence_unjudged, absence_cost); the checker records absence_claims [{field, point, verdict, clauses}] and
          absence_claims_status; nothing is held.
  1       the same, and a finding whose point a clause carries is held (kind ABSENCE CLAIM).
A refused or unreadable answer = no claim recorded and the fact kept (never a hold from a failed question). A list the job's chain did not
ask about (a list a talk turn wrote) holds nothing: the record says so."""
from __future__ import annotations

import hashlib
import os
import time

from . import fix_line_shown as _fls

ENV = "CRISSA_FILL_ABSENCE_CLAIMS"
KIND = "ABSENCE CLAIM"
CELLS_PER_CALL = 24            # finding cells in one ask; the rest go in the next ask
FINDING_CHARS = 1500           # characters of one finding shown in the ask
POINTS_PER_CELL = 6            # points kept for one finding
POINT_CHARS = 160              # characters of one point kept
ANSWER_TOKENS = 2500
CLAUSES_KEPT = 8               # clauses recorded for one point

NOT_ASKED = "not asked: the list holds no answer to the question (made outside the job's chain)"

SYSTEM = (
    "You read the findings of a filled checklist. You answer with one JSON object and nothing else."
)

ASK_HEAD = (
    "Below are the findings of a filled checklist, each with the title of its row. For each finding, give in \"absent\" every point that the finding "
    "says the documents do not address, do not state, or are silent on: \"point\" is one short phrase for the point, in the finding's own words, naming "
    "the subject matter alone, and \"scope\" is the one document the finding limits that claim to, or \"all\" when the claim is about the documents "
    "together. A finding that claims nothing of the kind gets an empty list, and so does a finding that reads only Not stated.\n"
    "Reply with JSON of this shape, one entry for each finding, numbered as the findings are numbered: "
    "{\"items\": [{\"n\": 1, \"absent\": [{\"point\": \"...\", \"scope\": \"all\"}]}]}"
)

# b31 S76 (CRISSA_REVIEW_CALL_AGAINST_SUMS): the same question, one more closed answer for each finding: the call it makes on the row's printed standard
CALL_ENV = "CRISSA_REVIEW_CALL_AGAINST_SUMS"
CALLS = ("meets", "does_not_meet", "no_call")
CALL_SENTENCE = (
    "For each finding also give in \"call\" what the finding says of the row's printed standard: \"meets\" when it says the documents meet the standard, "
    "\"does_not_meet\" when it says they do not meet it, and \"no_call\" when it makes no such statement (it reads Not stated, describes, or asks a question).\n"
)
ASK_HEAD_CALL = (ASK_HEAD.split("Reply with JSON")[0] + CALL_SENTENCE
                 + "Reply with JSON of this shape, one entry for each finding, numbered as the findings are numbered: "
                 "{\"items\": [{\"n\": 1, \"call\": \"no_call\", \"absent\": [{\"point\": \"...\", \"scope\": \"all\"}]}]}")


def call_mode(env=None) -> str:
    """(CRISSA_REVIEW_CALL_AGAINST_SUMS, code default and shipped value 'report'): '0' | 'report' | '1'."""
    e = os.environ if env is None else env
    v = str(e.get(CALL_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"

def response_format(names=(), call=False) -> dict:
    """The strict schema of the first answer: each point is {point, scope}, scope a closed enum = the job's own document names plus 'all'."""
    enum = ["all"] + [n for n in dict.fromkeys(str(x) for x in names or ()) if n and n != "all"]
    sch = {"type": "object",
           "properties": {"items": {"type": "array", "items": {
               "type": "object",
               "properties": dict({"n": {"type": "integer"}}, **({"call": {"type": "string", "enum": list(CALLS)}} if call else {}),
                                  absent={"type": "array", "items": {
                                      "type": "object", "properties": {"point": {"type": "string"}, "scope": {"type": "string", "enum": enum}},
                                      "required": ["point", "scope"], "additionalProperties": False}}),
               "required": ["n", "call", "absent"] if call else ["n", "absent"], "additionalProperties": False}}},
           "required": ["items"], "additionalProperties": False}
    return {"type": "json_schema", "json_schema": {"name": "finding_absence_points", "schema": sch, "strict": True}}


RESPONSE_FORMAT = response_format()


def document_names(d: dict) -> list:
    """The job's document names, the closed list a point's scope is chosen from: the ONE function the fill's pairs use (quote_field.document_names)."""
    from . import quote_field
    return quote_field.document_names(d)


def mode(env=None) -> str:
    """(CRISSA_FILL_ABSENCE_CLAIMS, code default '0'.) '0' | 'report' | '1'; any other value reads as '0'."""
    e = os.environ if env is None else env
    v = str(e.get(ENV, "0")).strip().lower()
    if v in ("1", "true", "yes", "on"):
        return "1"
    return "report" if v == "report" else "0"


def on(env=None) -> bool:
    """The question is asked and recorded (report and 1)."""
    return mode(env) != "0"


# ------------------------------------------------------------------ the cells asked about
def _plain(text) -> str:
    """The cell's words without the worked-out star and with its white space made single (the same text at the ask and at the check)."""
    s = str(text if text is not None else "")
    try:
        from . import review_stamp
        s = review_stamp.strip_star(s)[0]
    except Exception:  # noqa: BLE001
        pass
    return " ".join(s.split())


def sha(text) -> str:
    return hashlib.sha1(_plain(text).encode("utf-8")).hexdigest()[:16]


def cells(layout_rows: list, values: dict) -> list:
    """[{field, title, finding}] for the finding cell of each template row that holds an answer other than the bare Not stated (the search
    proof reads that one). layout_rows = verdict_checks.detect_columns_by_structure(...)['rows'] (the template's own structure)."""
    out = []
    for r in layout_rows or []:
        ff = str((r or {}).get("finding_field") or "")
        text = _plain(values.get(ff)) if ff else ""
        if not text or text.lower().strip(" .") == "not stated":
            continue
        out.append({"field": ff, "title": " ".join(str(r.get("title") or "").split()), "finding": text})
    return out


def todo(cell_list: list, prior: list, prior_unjudged=None, need_call: bool = False) -> list:
    """The cells no earlier answer of the chain covers: a cell is answered when a record holds its field and the hash of its words as they now
    stand (a cell a fix round rewrote is asked again; one it left alone keeps its answer)."""
    have = {(str(r.get("field")), str(r.get("sha"))) for r in prior or [] if isinstance(r, dict) and (not need_call or r.get("call") in CALLS)}
    return [c for c in cell_list if (c["field"], sha(c["finding"])) not in have]


def ask_text(chunk: list, call: bool = False) -> str:
    """The user message of one ask: the fixed head, then each finding as the checklist prints it (the row's title, then the finding)."""
    out = [ASK_HEAD_CALL if call else ASK_HEAD, "", "FINDINGS"]
    for n, c in enumerate(chunk, 1):
        t = str(c["finding"])
        out += ["FINDING %d" % n, "ROW: %s" % c["title"], "TEXT: %s" % (t if len(t) <= FINDING_CHARS else t[:FINDING_CHARS].rstrip() + " [cut]"), ""]
    return "\n".join(out).rstrip("\n")


# ------------------------------------------------------------------ the answer, checked by code
def _points(raw, names=()) -> tuple:
    """([point], [scope]) of one cell's answer: a point is a string, or {point, scope}; a scope that is no document name of the job reads as all."""
    ok = set(str(x) for x in names or ())
    pts: list = []
    scs: list = []
    for p in raw:
        sc = "all"
        if isinstance(p, dict):
            sc = str(p.get("scope") or "all")
            p = p.get("point")
        s = " ".join(str(p).split())[:POINT_CHARS].rstrip()
        if s and s.lower() not in [x.lower() for x in pts]:
            pts.append(s)
            scs.append(sc if sc in ok else "all")
        if len(pts) >= POINTS_PER_CELL:
            break
    return pts, scs


def read_answer(obj, chunk: list, names=(), call: bool = False) -> tuple:
    """(records, unjudged) for the cells of one ask. A cell the answer leaves out, or answers in a shape the schema does not allow, is unjudged
    ({field, error}); a record holds {field, row, sha, points, scopes}."""
    got: dict = {}
    for it in (obj.get("items") if isinstance(obj, dict) else None) or []:
        try:
            got[int(it.get("n"))] = it
        except (AttributeError, TypeError, ValueError):
            continue
    recs, unj = [], []
    for n, c in enumerate(chunk, 1):
        it = got.get(n)
        if not isinstance(it, dict):
            unj.append({"field": c["field"], "error": "no answer for this finding"})
            continue
        ab = it.get("absent")
        if not isinstance(ab, list) or any(not (isinstance(x, str) or (isinstance(x, dict) and isinstance(x.get("point"), str))) for x in ab):
            unj.append({"field": c["field"], "error": "the answer breaks the schema"})
            continue
        if call and it.get("call") not in CALLS:
            unj.append({"field": c["field"], "error": "the answer breaks the schema"})
            continue
        pts, scs = _points(ab, names)
        recs.append(dict({"field": c["field"], "row": c["title"], "sha": sha(c["finding"]), "points": pts, "scopes": scs}, **({"call": it["call"]} if call else {})))
    return recs, unj


def run(cell_list: list, prior: list, prior_unjudged: list, ask, names=(), call: bool = False) -> tuple:
    """(new records, unjudged, cost) for the cells no earlier answer covers. ask(system, user, response_format) -> the brain's answer as a dict; it
    may raise: every cell of that ask is then unjudged and the job goes on. cost = {calls, chars, seconds}."""
    pending = todo(cell_list, prior, prior_unjudged, need_call=call)
    cost = {"calls": 0, "chars": 0, "seconds": 0.0}
    new, unj = [], []
    rfmt = response_format(names, call=call)
    for i in range(0, len(pending), CELLS_PER_CALL):
        chunk = pending[i:i + CELLS_PER_CALL]
        user = ask_text(chunk, call=call)
        cost["calls"] += 1
        cost["chars"] += len(SYSTEM) + len(user)
        t0 = time.time()
        try:
            r, u = read_answer(ask(SYSTEM, user, rfmt), chunk, names, call=call)
            new += r
            unj += u
        except Exception as exc:  # noqa: BLE001 - a failed ask never ends the job: every cell of it is unjudged, the error kept
            unj += [{"field": c["field"], "error": type(exc).__name__} for c in chunk]
        cost["seconds"] = round(cost["seconds"] + (time.time() - t0), 3)
    return new, unj, cost


# ------------------------------------------------------------------ the checker's half: the kit's own subject match
# ------------------------------------------------------------------ the second question: do a candidate clause's words address the point?
CAND_CAP = 3                   # candidate clauses for one point: MEASURED on the stored rows (the missed clause stands at rank 1 for 8 of the 9 findable wrong rows, rank 3 for the 9th's second phrase; the 10th has no candidate): result page S72
POINTS_PER_CALL = 6            # points in one second ask; the rest go in the next ask (the clause lines ride along)
CLAUSE_CHARS = 700             # characters of one clause shown in the second ask
ANSWER2_TOKENS = 2500
ADDRESSES, DOES_NOT = "addresses", "does_not_address"

SYSTEM2 = (
    "You read points and clauses of documents. You answer with one JSON object and nothing else."
)

ASK2_HEAD = (
    "Below are points, each followed by numbered clauses taken from the documents. Each clause is shown with its document, its number and its own "
    "words. For each point, give in \"answers\" one entry for every clause: \"answer\" is \"addresses\" when the clause's words deal with the "
    "point, and \"does_not_address\" when they do not.\n"
    "Reply with JSON of this shape, one entry for each point, numbered as the points are numbered, with one answer for each clause, numbered as the "
    "clauses are numbered: {\"items\": [{\"n\": 1, \"answers\": [{\"clause\": 1, \"answer\": \"addresses\"}]}]}"
)

SCHEMA2 = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "answers": {"type": "array", "items": {
            "type": "object", "properties": {"clause": {"type": "integer"}, "answer": {"type": "string", "enum": [ADDRESSES, DOES_NOT]}},
            "required": ["clause", "answer"], "additionalProperties": False}}},
        "required": ["n", "answers"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}
RESPONSE_FORMAT2 = {"type": "json_schema", "json_schema": {"name": "clause_addresses_point", "schema": SCHEMA2, "strict": True}}


def candidates(point: str, scope: str, spans: dict, concepts, cap=None) -> tuple:
    """([{file, clause, place, text}], known): the numbered clauses, in document order, of the scoped document (every document when scope is all) whose
    own words hold at least HALF the concepts of the point (the kit's meaning rule, review_call.concepts: the looser form of the tie the search proof
    uses), at most `cap`. A heading whose own sub-clauses are in the list is left out (they show it). known is False for a point with no concept."""
    import math
    from . import not_stated_proof as nsp
    want = concepts(nsp.subject_of(point))
    if not want:
        return [], False
    need = max(1, math.ceil(len(want) / 2))
    out = []
    for f, sps in spans.items():
        if scope and scope != "all" and f != scope:
            continue
        for sp in sps:
            if sp.get("label") and len(want & concepts(sp.get("text") or "")) >= need:
                out.append({"file": f, "clause": str(sp["label"]), "place": str(sp.get("place") or ""), "text": str(sp.get("text") or "")})
    out = [c for c in out if not any(o["file"] == c["file"] and o["clause"].startswith(c["clause"] + ".") for o in out)]
    return out[:CAND_CAP if cap is None else cap], True


def _key(e: dict) -> tuple:
    return (str(e.get("field")), str(e.get("sha")), str(e.get("point")), str(e.get("scope") or "all"))


def plan(records: list, spans: dict, concepts, prior_judged: list) -> tuple:
    """(kept, todo): for every point of the first answer, the judged entry a held draft already holds for it (kept), or a new entry with its candidate
    clauses (todo, each candidate carries its text for the ask). A point with no concept, or with no candidate, is complete without an ask."""
    have = {_key(e): e for e in prior_judged or [] if isinstance(e, dict)}
    kept, new = [], []
    for r in records or []:
        for i, pt in enumerate(r.get("points") or []):
            sc = str((r.get("scopes") or [])[i] if i < len(r.get("scopes") or []) else "all")
            e = {"field": r["field"], "sha": r["sha"], "point": pt, "scope": sc}
            if _key(e) in have:
                kept.append(have[_key(e)])
                continue
            cl, known = candidates(pt, sc, spans, concepts)
            new.append(dict(e, no_concept=not known, candidates=[dict(c, answer=None) for c in cl]))
    return kept, new


def ask2_text(chunk: list) -> str:
    """The user message of one second ask: the fixed head, then each point with its candidate clauses (document, number, own words)."""
    out = [ASK2_HEAD, "", "POINTS"]
    for n, e in enumerate(chunk, 1):
        out += ["POINT %d" % n, "TEXT: %s" % e["point"], "CLAUSES:"]
        for k, c in enumerate(e["candidates"], 1):
            t = " ".join(str(c["text"]).split())
            out.append("%d. %s, clause %s: %s" % (k, c["file"], c["clause"], t if len(t) <= CLAUSE_CHARS else t[:CLAUSE_CHARS].rstrip() + " [cut]"))
        out.append("")
    return "\n".join(out).rstrip("\n")


def read_answer2(obj, chunk: list) -> tuple:
    """(done, unjudged): a point whose answer gives every candidate one of the two closed answers is done (each candidate's answer filled in); a point the
    answer leaves out, answers in another shape, or leaves a candidate unanswered is unjudged ({field, point, error}) and holds nothing."""
    got: dict = {}
    for it in (obj.get("items") if isinstance(obj, dict) else None) or []:
        try:
            got[int(it.get("n"))] = it
        except (AttributeError, TypeError, ValueError):
            continue
    done, unj = [], []
    for n, e in enumerate(chunk, 1):
        it = got.get(n)
        ans = it.get("answers") if isinstance(it, dict) else None
        if not isinstance(ans, list):
            unj.append({"field": e["field"], "point": e["point"], "error": "no answer for this point"})
            continue
        by: dict = {}
        for a in ans:
            try:
                if isinstance(a, dict) and a.get("answer") in (ADDRESSES, DOES_NOT):
                    by[int(a.get("clause"))] = a["answer"]
            except (TypeError, ValueError):
                continue
        if any(k not in by for k in range(1, len(e["candidates"]) + 1)):
            unj.append({"field": e["field"], "point": e["point"], "error": "a clause is left without one of the two answers"})
            continue
        done.append(dict(e, candidates=[{k: v for k, v in c.items() if k != "text"} | {"answer": by[k]} for k, c in enumerate(e["candidates"], 1)]))
    return done, unj


def run2(todo_entries: list, ask) -> tuple:
    """(judged, unjudged, cost) for the points planned. A point with no concept or no candidate is judged with no ask; the rest go in chunks of
    POINTS_PER_CALL. ask(system, user, response_format) may raise: every point of that ask is unjudged and the job goes on."""
    cost = {"calls": 0, "chars": 0, "seconds": 0.0}
    done = [{k: v for k, v in dict(e, candidates=[]).items()} for e in todo_entries if e["no_concept"] or not e["candidates"]]
    unj: list = []
    pend = [e for e in todo_entries if not e["no_concept"] and e["candidates"]]
    for i in range(0, len(pend), POINTS_PER_CALL):
        chunk = pend[i:i + POINTS_PER_CALL]
        user = ask2_text(chunk)
        cost["calls"] += 1
        cost["chars"] += len(SYSTEM2) + len(user)
        t0 = time.time()
        try:
            d, u = read_answer2(ask(SYSTEM2, user, RESPONSE_FORMAT2), chunk)
            done += d
            unj += u
        except Exception as exc:  # noqa: BLE001
            unj += [{"field": e["field"], "point": e["point"], "error": type(exc).__name__} for e in chunk]
        cost["seconds"] = round(cost["seconds"] + (time.time() - t0), 3)
    return done, unj, cost


# ------------------------------------------------------------------ the checker's half
def judge(records: list, values: dict, judged: list) -> dict:
    """{claims: [{field, point, scope, verdict, clauses}], stale: [field]}. verdict = clause_carries (the brain's second answer is 'addresses' for at
    least one candidate; clauses = those candidates only), no_clause (no candidate, or none addressed), no_concept (the kit's meaning rule reads nothing
    in the point). A point with no judged entry (the second question failed or was never asked) is not recorded. A record whose cell no longer reads as
    it did at the ask is stale and judged never."""
    have = {_key(e): e for e in judged or [] if isinstance(e, dict)}
    claims: list = []
    stale: list = []
    for r in records or []:
        if not isinstance(r, dict):
            continue
        f = str(r.get("field") or "")
        cur = values.get(f)
        if cur is None or sha(cur) != str(r.get("sha")):
            stale.append(f)
            continue
        for i, pt in enumerate(r.get("points") or []):
            sc = str((r.get("scopes") or [])[i] if i < len(r.get("scopes") or []) else "all")
            e = have.get(_key({"field": f, "sha": r.get("sha"), "point": pt, "scope": sc}))
            if e is None:
                continue
            yes = [c for c in e.get("candidates") or [] if c.get("answer") == ADDRESSES]
            verdict = "no_concept" if e.get("no_concept") else ("clause_carries" if yes else "no_clause")
            claims.append({"field": f, "point": pt, "scope": sc, "verdict": verdict,
                           "clauses": [{"file": c["file"], "clause": c["clause"], "place": c.get("place", "")} for c in yes[:CLAUSES_KEPT]]})
    return {"claims": claims, "stale": stale}


def status_for(record: dict, stale: list) -> str:
    """What the list's record says of the question when something kept it from judging every cell ('' when nothing did)."""
    asked = [r for r in (record or {}).get("absence_asked") or [] if isinstance(r, dict)]
    unj = [r for r in (record or {}).get("absence_unjudged") or [] if isinstance(r, dict)]
    if not asked and not unj:
        return NOT_ASKED
    parts = []
    if unj:
        parts.append("the question was refused or could not be read for %d finding(s): nothing is held for them" % len(unj))
    if stale:
        parts.append("%d finding(s) changed since the question: nothing is judged for them" % len(stale))
    have = {_key(e) for e in (record or {}).get("absence_judged") or [] if isinstance(e, dict)}
    miss = sum(1 for r in asked if r.get("field") not in stale for i, pt in enumerate(r.get("points") or [])
               if _key({"field": r.get("field"), "sha": r.get("sha"), "point": pt,
                        "scope": (r.get("scopes") or [])[i] if i < len(r.get("scopes") or []) else "all"}) not in have)
    if miss:
        parts.append("the second question was not answered for %d point(s): nothing is held for them" % miss)
    return "; ".join(parts)


def hold_words(field: str, claims: list) -> tuple:
    """(says, fix) of the hold for a finding whose point a clause carries: facts, and what to do. The line never says which answer to keep."""
    from . import not_stated_proof as nsp
    said, named, pts = [], [], []
    for c in claims:
        w = nsp.named_clauses_words(c["clauses"])
        said.append("'%s', and %s %s that point's words" % (c["point"], w, "carries" if len(c["clauses"]) == 1 else "carry"))
        pts.append("'%s'" % c["point"])
        for cl in c["clauses"]:
            if not any(n["file"] == cl["file"] and n["clause"] == cl["clause"] for n in named):
                named.append(cl)
    says = "the finding says the documents do not address " + "; and ".join(said)
    fix = ("%s: give, between double quotation marks, three words or more in a row of %s, copied letter for letter, then say whether those "
           "words address %s%s" % (field, nsp.named_clauses_words(named), " and ".join(pts), _fls.AGAIN_TAIL))
    return says, fix


# ------------------------------------------------------------------ b31 S76: the call, set beside the kit's own limit sums
NOT_ASKED_CALL = "not asked: the list holds no call of a finding (the question was not asked, or was asked without it)"
CALL_KIND = "CALL AGAINST SUMS"


def sums_by_field(hits: list, titles: dict) -> dict:
    """{finding field: [{label, result, inside}]}: the kit's limit sums (review_limits.limit_call hits, each sum once) whose label starts with the row's
    title (the form the sums step is told to give a label), set to the finding field of that row. `titles` = {finding field: row title}. `inside` is the
    kit's own verdict (calculate_call.calc_limit): True, False, or None where it gives none. No arithmetic is made here."""
    seen: set = set()
    sums: list = []
    for h in hits or []:
        k = (str(h.get("sum") or ""), str(h.get("says") or ""))
        if k not in seen:
            seen.add(k)
            sums.append({"label": k[0], "result": k[1], "inside": h.get("inside")})
    out: dict = {}
    for f, t in (titles or {}).items():
        t = " ".join(str(t or "").split()).casefold()
        mine = [s for s in sums if t and " ".join(s["label"].split()).casefold().startswith(t)]
        if mine:
            out[f] = mine
    return out


def call_against(records: list, values: dict, sums: dict) -> dict:
    """{would: [{field, call, sums}], noted: [{field, call, note}], stale: [field]}: for each finding whose call the brain gave, the call set beside the
    kit's own sums of its row. WOULD = every sum of the row gives the same inside / outside and the call says the opposite (meets beside outside, does_not_meet
    beside inside). Sums that disagree among themselves, a row with no sum, a sum with no inside / outside, and no_call are NOTED and nothing more.
    A finding whose words are not as they were at the ask is stale and judged never."""
    would: list = []
    noted: list = []
    stale: list = []
    for r in records or []:
        if not isinstance(r, dict) or r.get("call") not in CALLS:
            continue
        f = str(r.get("field") or "")
        cur = values.get(f)
        if cur is None or sha(cur) != str(r.get("sha")):
            stale.append(f)
            continue
        call = r["call"]
        mine = list((sums or {}).get(f) or [])
        if call == "no_call":
            noted.append({"field": f, "call": call, "note": "the finding makes no call"})
        elif not mine:
            noted.append({"field": f, "call": call, "note": "no limit sum was made for this row"})
        elif any(s.get("inside") is None for s in mine):
            noted.append({"field": f, "call": call, "note": "a sum of the row gives no inside or outside"})
        elif len({bool(s["inside"]) for s in mine}) > 1:
            noted.append({"field": f, "call": call, "note": "the row's sums disagree among themselves"})
        elif (call == "meets") == bool(mine[0]["inside"]):
            continue
        else:
            would.append({"field": f, "call": call, "sums": [{"label": s["label"], "result": s["result"], "inside": bool(s["inside"])} for s in mine]})
    return {"would": would, "noted": noted, "stale": stale}


def call_status(records: list, stale: list) -> str:
    """What the list's record says when the call could not be judged ('' when it could for every finding)."""
    if not any(isinstance(r, dict) and r.get("call") in CALLS for r in records or []):
        return NOT_ASKED_CALL
    return ("%d finding(s) changed since the question: nothing is judged for them" % len(stale)) if stale else ""


def call_hold_words(entry: dict) -> tuple:
    """(says, fix) of the hold for a call that every sum of its row says the opposite of: the call and each sum with its result, then what to do. Never says which
    answer to keep."""
    f = str(entry["field"])
    sums = entry["sums"]
    one = len(sums) == 1
    call = "meet" if entry["call"] == "meets" else "do not meet"
    seen = "; ".join("'%s': %s (%s)" % (s["label"], s["result"], "inside the limit" if s["inside"] else "outside the limit") for s in sums)
    says = "the finding says the documents %s the row's printed standard, and the limit sum%s made for this row %s: %s" % (
        call, "" if one else "s", "says" if one else "say", seen)
    fix = ("%s: read this row again against the limit sum%s above and the clause%s %s rest%s on: give, between double quotation marks, three words or more in a "
           "row of %s, copied letter for letter, then say what %s figures are and whether the call you wrote agrees with them%s") % (
        f, "" if one else "s", "" if one else "s", "it" if one else "they", "s" if one else "",
        "that clause" if one else "one of those clauses", "its" if one else "their", _fls.AGAIN_TAIL)
    return says, fix
