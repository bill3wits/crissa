"""b31 S68 (CRISSA_REVIEW_NOT_STATED_PROOF): A ROW THAT READS NOT STATED IS PROVED BY THE SEARCH, NOT BY A QUOTATION.

The quotation proof (review_call.quote_proof) holds every row of a clause table that carries no run of three words that stands at a
cited clause. A row that reads Not stated has no clause to quote, so when Not stated is the right answer (an audit right the documents
never give) the hold is NO QUOTE with no clause named: the row-fix ask has no clause line to show for it and nothing tells the brain what
would satisfy the hold. The brain then writes the same words again or invents a quotation.

What a first-pass reviewer asks of such a row is the search. Here the kit makes the checks a program can make from the documents and the
job's own record; it reads no word of a standard or a finding beyond the kit's own Not stated wording:
  1. the finding reads Not stated, or the row's clause cell does (b31 S80: the cell is written in one fixed form; the kit's own constant, as the rest of the checker reads it);
  2. no clause of the documents read carries the row's subject: the row's title (what stands before its first colon, without brackets)
     is read by the kit's own meaning rule (review_call.concepts, the rule the period join and the template tie use) and a clause carries the
     subject when its words hold every concept of that title; a clause the row's own clause cell names also counts;
  3. every document read has a reader record in the job's own record (record['readers']) that lists this field as NOT FOUND: the same
     evidence the silent-row check asks for. A list with no readers (a list made in talk) is never proved here;
     A reader that lists EVERY field as not found while other rows of this list cite numbered lines of its document is contradicted by the
     list itself (the list shows the document states template fields): it did not read it, and its answer is no evidence (S75 mend). A
     document no row cites (an intake note) may have a reader that found nothing; the search of its clauses (2) stands for it;
  and a clause number the finding names that is no numbered line of a document read holds the row (a false citation is a fault whatever
  the answer). The finding is not required to name where it looked (S75: live, no fix round cleared a hold of that kind); the record gets
  `searched`, the documents the readers searched, so the kit can say where it looked.
All hold: would_pass (nothing is held at 1). A clause that carries the subject: would_hold_with_clause (the hold stays and names that
clause with its document, so the fix ask shows its words). Anything else: would_hold (the hold stays, with the unproved facts stated).

CAN WRONGLY PASS: a Not stated row whose subject a clause states in none of the title's words, while every reader of every document
also missed it (two misses together). Limits of the failed-reader check: a reader that missed MOST fields but listed one as found is trusted;
a document no other row cites is trusted whatever its reader found; the kit's reader of a citation may name the wrong document for a number
(then a right pass is held, the safe direction). Nothing here reads the meaning of a finding.

Switch CRISSA_REVIEW_NOT_STATED_PROOF: '1' = acts as above; 'report' = the checker is as before to the character and the list's record
carries what would differ (not_stated_proof_would); '0' = off, nothing recorded."""
from __future__ import annotations

import os
import re
from pathlib import Path

from . import fix_line_shown as _fls

NOT_STATED_PROOF_ENV = "CRISSA_REVIEW_NOT_STATED_PROOF"
PASS, HOLD_CLAUSE, HOLD = "would_pass", "would_hold_with_clause", "would_hold"
CLAUSES_SHOWN = 4            # at most this many clauses are named in one reason


def mode(env=None) -> str:
    """'1' | 'report' | '0' (code default and shipped value 'report')."""
    e = os.environ if env is None else env
    v = str(e.get(NOT_STATED_PROOF_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def subject_of(title: str) -> str:
    """The row's subject: its title before the first colon, with every bracketed part taken out (the part after a colon or in brackets
    explains the title: review_call._explanation_spans)."""
    t = re.sub(r"\([^()]*\)", " ", str(title or "")).split(":")[0]
    return " ".join(t.split())


def _name(f: str) -> str:
    return Path(str(f)).name


def clauses_with_subject(title: str, spans: dict, concepts) -> tuple:
    """([(file, label, place)], subject_has_concepts): the numbered clauses, in document order, whose own words hold every concept of the
    row's subject. A heading whose own sub-clauses are in the list is left out (they show it). A subject with no concept (every word
    generic) names no clause and the second value is False."""
    want = concepts(subject_of(title))
    if not want:
        return [], False
    out = []
    for f, sps in spans.items():
        for sp in sps:
            if sp.get("label") and want <= concepts(sp.get("text") or ""):
                out.append((f, str(sp["label"]), str(sp.get("place") or "")))
    return [c for c in out if not any(o[0] == c[0] and o[1].startswith(c[1] + ".") for o in out)], True      # a heading whose own sub-clauses carry the subject is not named: they are


def judge(*, title: str, finding: str, clause_cell: str, spans: dict, heads: dict, files: list, readers, field: str,
          named_docs: set, cited: list, concepts, resolve, fields=None, cited_by=None) -> dict:
    """The verdict for one row that reads Not stated. spans = {file: [{label, place, text}]} (the documents' own clauses), heads = {file:
    {label: unit}}, files = the documents read, readers = the record's reader list, field = the finding's cell name, named_docs = the files the
    finding's words name, cited = the clause numbers the finding names, concepts = review_call.concepts, resolve = review_call._sil_resolve, fields = the record's field names,
    cited_by = {file: [clause-cell field names of the OTHER rows that cite a numbered line of it]} (cited_by_rows). A reader that listed ALL the
    fields as not found AND whose document other rows of the list cite is contradicted by the list itself: it did not read it, so its answer is
    no evidence that the point is absent. A document no row cites (an intake note) may have a reader that found nothing.
    -> {verdict, clauses: [{file, clause, place}], why: [str], searched: [file names] (only on a pass)}"""
    why: list = []
    made, known = clauses_with_subject(title, spans, concepts)
    clauses = [{"file": f, "clause": lab, "place": pl} for f, lab, pl in made]
    own: list = []                                            # the clause the row's own clause cell names
    for lab in cited_of_cell(clause_cell):
        for f in files:
            u = resolve(lab, heads.get(f) or {})
            if u is not None and not any(c["file"] == f and c["clause"] == lab for c in clauses):
                own.append({"file": f, "clause": lab, "place": str(u.get("place") or "")})
                break
    clauses = own + clauses
    if clauses:
        return {"verdict": HOLD_CLAUSE, "clauses": clauses, "why": ["a clause carries the row's subject"]}
    if not known:
        why.append("the row's title names no subject the kit's meaning rule can read")
    bad = [lab for lab in cited if not any(resolve(lab, heads.get(f) or {}) is not None for f in files)]
    if bad:
        why.append("the finding names clause %s, which is no numbered line of a document read" % ", ".join(bad[:3]))
    by_file: dict = {}                                        # the readers' evidence is gathered before any hold is returned
    for rd in readers or []:
        if isinstance(rd, dict):
            by_file.setdefault(_name(rd.get("file") or ""), set()).update(str(x) for x in rd.get("not_found") or [])
    if not by_file:
        why.append("the record carries no reader answers")
    else:
        missing = [_name(f) for f in files if field not in by_file.get(_name(f), set())]
        if missing:
            why.append("the reader of %s did not report the point as not found" % ", ".join(missing[:3]))
        every = set(str(x) for x in fields or [] if x)
        cites = cited_by or {}
        nothing = [_name(f) for f in files if every and _name(f) not in missing and every <= by_file.get(_name(f), set()) and cites.get(f)]
        if nothing:
            rows_ = sorted({n for f in files if _name(f) in nothing for n in cites.get(f, [])})
            why.append("the reader of %s reported nothing as found, and rows %s of this list cite its clauses: its answer is no evidence that "
                       "the point is absent" % (", ".join(nothing[:3]), ", ".join(rows_[:6])))
    if why:
        return {"verdict": HOLD, "clauses": [], "why": why}
    return {"verdict": PASS, "clauses": [], "why": [], "searched": sorted({_name(f) for f in files})}


def cited_of_cell(cell: str) -> list:
    """The clause numbers a clause cell names, first seen first (clause_doc's reader of a citation, then review_call.cell_labels for a
    bare reference)."""
    from . import clause_doc, review_call
    out: list = []
    for lab in list(clause_doc.cited_labels(str(cell or ""))) + list(review_call.cell_labels(str(cell or ""))):
        if lab and lab not in out:
            out.append(lab)
    return out


def named_clauses_words(clauses: list) -> str:
    """'clause 5.3 of a.docx, line 85; clause 6 of b.docx, line 9' for the reason (at most CLAUSES_SHOWN)."""
    parts = []
    for c in clauses[:CLAUSES_SHOWN]:
        parts.append("clause %s of %s%s" % (c["clause"], c["file"], (", " + c["place"]) if c.get("place") else ""))
    return "; ".join(parts) + ("; and %d more" % (len(clauses) - CLAUSES_SHOWN) if len(clauses) > CLAUSES_SHOWN else "")


def hold_words(field: str, title: str, clauses: list, not_stated: str) -> tuple:
    """(says, fix) of the hold that stays when a clause carries the row's subject: facts, and what to do."""
    where = named_clauses_words(clauses)
    says = "the row reads %s, and %s carries the row's subject, '%s'" % (not_stated, where, subject_of(title)[:60])
    fix = ("%s: give the clause number and, between double quotation marks, three words or more in a row of %s, copied letter for letter, "
           "then say whether those words state the row's subject (the row reads %s if they do not)%s" % (
               field, where, not_stated, _fls.AGAIN_TAIL))
    return says, fix


def unproved_words(field: str, why: list, not_stated: str) -> tuple:
    """(says, fix) of the hold for a Not stated row the search proof could not prove and no clause carries the subject of: the facts
    that were not proved, and the one thing that proves the row (the clause that comes nearest, quoted, and the question whether its words state
    the subject: the line asks and never tells which answer to give)."""
    says = "the row reads %s, and it is not proved: %s" % (not_stated, "; ".join(why))
    fix = ("%s: name the clause that comes nearest the row's subject and give, between double quotation marks, three words or more in a row "
           "of it, copied letter for letter, then say whether those words state the row's subject (the row reads %s if they do not)%s" % (field, not_stated, _fls.AGAIN_TAIL))
    return says, fix


def cited_by_rows(rows, ccol, vals, titles, heads, dfile, resolve) -> dict:
    """{file: [clause-cell field names]}: the documents the list's own rows cite. Each row's clause cell and findings are read through the kit's
    one reader of a citation (clause_doc) and resolved to a numbered line; the document the row's words name beside the number is the one, else
    the document under review (the order the quotation proof uses). A bare Not stated cell cites nothing."""
    from . import clause_doc
    out: dict = {}
    for r in rows:
        cname = next((n for c, n in r["fields"] if c == ccol), None)
        if cname is None:
            continue
        cc = str(vals.get(cname, "") or "")
        cc = "" if cc.lstrip().lower().startswith("not stated") else cc
        fv = [str(vals.get(n, "") or "") for c, n in r["fields"] if c != ccol and vals.get(n, "")]
        labs: list = []
        for lb in list(clause_doc.cell_cited(cc, titles)) + [x for v in fv for x in clause_doc.cited_labels(v, titles)]:
            if lb and lb not in labs:
                labs.append(lb)
        for lab in labs:
            have = {f for f in heads if resolve(lab, heads.get(f) or {}) is not None}
            if not have:
                continue
            f = clause_doc.row_document(lab, [cc] + fv, titles, have) or (dfile if dfile in have else sorted(have)[0])
            if cname not in out.setdefault(f, []):
                out[f].append(cname)
    return out
