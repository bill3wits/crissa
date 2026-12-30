"""The quotation as its own field of a finding (b31 wave 11, S57; CRISSA_FILL_QUOTE_FIELD 0 | 1; ships 0).

Why: whether a list's findings quote the documents at all was decided by the brain's leaning for the whole ask: it quoted in nearly every row or in
none (195 of 195 fills with no quotation in finding_1 had none in the list; 176 of 188 with one in finding_1 quoted on). The quotation proof is right
to hold a row that quotes nothing, and half the lists were held on every row for it. The fill's answer was free text for each cell, with the quotation
one of three parts the brain was asked to write into one sentence.

What this does at 1, for the rows the quotation proof judges: the template's own table rows whose DECLARED clause column and finding column both hold a field. Which column
is which comes from the template's own data (b31 quote-field-column, 12-27): a hidden file '.<template file name>.quote-columns.json' beside it holds the header cell of the clause
column and of the finding column. A template with no such file gets no treatment at all (a summary sheet's first field column is its VALUE; the first version took the first
field column for the clause and wrote a citation into every Value cell). No word of any template, document or answer is read; no position decides.
The fill's answer is a strict JSON schema: for each such row an entry {clause, quote, meaning}, and under "values" every other field as before. Code composes the cells:
  clause cell    the "clause" as the brain gave it;
  finding cell   '<clause> states "<quote>" <meaning>' (the form 133 of the stored quoting findings begin with); a finding whose meaning begins with
                 the kit's own Not stated wording keeps it first: '<meaning> <clause> covers "<quote>".'; an empty quote leaves the meaning alone.
No declaration at 1: the job's log gets one row quote_field_undeclared (the template's file name only) and the ask is the ask of 0.
The quotation proof is not touched: it still looks every quotation up in the documents, word for word, at the clause the row cites, so a made-up
quotation is still a MISQUOTE and a row with no quotation is still NO QUOTE. Unlike the typed rows (code pasted a span's text from an id, so the three
quotation flags could not fire), the brain copies the words here.

S63 (the qf read of two A / B rounds): (1) a bracket '[<document>: line N, clause X]' the brain copied from the lines it is shown is read out of every composed
cell (untag): the document's name stays beside the clause, the line number goes; (2) a row answers with a LIST of {clause, quote} pairs and one meaning, composed
'<clause 1> states "<quote 1>". <clause 2> states "<quote 2>". <meaning>' with the clause cell '<clause 1>; <clause 2>'; the old single {clause, quote, meaning}
reads as one pair; (3) a field outside the rows (a note) is an optional property of "values": it is written only where the answer has something for it.

S70 (the pairs carry their document): with the job's documents known each pair also has a required "document", a string from exactly the file names of the job's DOCUMENT lines (a strict
enum made per job); the clause cells then read 'Clause 5 (<file>); Clause 3.3 (<file>)', the form clause_doc's citation reader reads (a bare number gets the clause word: among a file name's
words a bare number after the first would read as a figure). A pair whose number is no numbered line of the document it names is kept as written; the checker judges it.

An answer-shape change has no report mode: either the schema is sent or it is not. 0 = the ask and the parse of the base, to the character.
"""
from __future__ import annotations

import os
import re

ENV = "CRISSA_FILL_QUOTE_FIELD"

# The reply sentence of the fill instruction (job_chain.FILL_SYSTEM's last sentence) as it reads at 1.
OLD_REPLY = "Reply with ONE compact JSON object and nothing else: {\"values\": {\"field_name\": \"text\", ...}} with every field name once."
REPLY = ("Reply with ONE compact JSON object and nothing else: {\"rows\": {\"finding_field_name\": {\"quotes\": [{\"clause\": \"...\", \"quote\": \"...\"}, ...], "
         "\"meaning\": \"...\"}, ...}, \"values\": {\"field_name\": \"text\", ...}}. \"rows\" has one entry for each field listed under ROWS ANSWERED IN "
         "\"rows\", named by that finding field. Its \"quotes\" has one clause and quote for each clause the row rests on: the clause in force first (where the "
         "lines shown put a later document's clause before the clause it changes, that later clause), and a clause that was changed only beside the clause that "
         "changes it. Each \"clause\" is the number of the clause, as its line gives it (with the document's name where the instructions ask for it); each "
         "\"quote\" is the shortest run of that line's words that decides the subject, copied letter for letter from the lines shown; the file puts the quotation "
         "marks around it. A \"quote\" is empty only when the finding is Not stated. Its \"meaning\" is what those words mean for the subject and whether that "
         "meets the row's printed text. \"values\" has each other field that has an answer, once; a field left out reads Not stated.")
ROWS_HEAD = "ROWS ANSWERED IN \"rows\" (each by its finding field, with its clause field)"
# S70: the line under the rows line when the job's documents are known: each pair names the document its clause and words are copied from (the schema holds the closed list).
DOCS_LINE = "Each pair in \"quotes\" also has a \"document\": the DOCUMENT its clause and quote are copied from, named as its DOCUMENT line names it."


def on(env=None) -> bool:
    """(CRISSA_FILL_QUOTE_FIELD, code default '0'.) 1 = the fill and the row-fix fill ask for each judged row's clause, quote and meaning as fields of a strict schema."""
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


# ------------------------------------------------------------------ which rows
SIDECAR = ".%s.quote-columns.json"      # beside the template, hidden (no listing of the folder reads it as a paper): {"clause": "<header>", "finding": "<header>"}


def _norm(t) -> str:
    return " ".join(str(t or "").split()).lower()


def declared(template: str, roots=None):
    """(b31 quote-field-column) The template's OWN declaration of its quotation columns, or None. It is DATA beside the template, written by the template's
    author: a hidden file '.<template file name>.quote-columns.json' in the template's folder holding {"clause": "<the header cell of the clause column>",
    "finding": "<the header cell of the finding column>"}. No declaration, a broken one or a header the template does not hold = None: the template gets no
    quote-field treatment (the ask and the parse of 0). Which column is which is never read from a position or a word of the template."""
    try:
        import json
        from . import local_docs, review_call
        src, err = local_docs.resolve_readable_file(template, roots=review_call._copied_roots(template, roots))
        if err or src is None:
            return None
        side = src.with_name(SIDECAR % src.name)
        if not side.is_file():
            return None
        raw = json.loads(side.read_text(encoding="utf-8"))
        c, f = _norm(raw.get("clause")), _norm(raw.get("finding"))
        return {"clause": c, "finding": f} if c and f and c != f else None
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ which rows
def rows_of(template: str, fields: list, roots=None, only=None) -> list:
    """[{clause: field, finding: field}] for the template's table rows whose DECLARED clause column and DECLARED finding column (see declared) both hold a field
    among the fields: the rows the quotation proof judges. only (the row-fix ask): the finding fields the checker named; a row whose finding field is not
    among them is not asked in this form. [] for a template that declares no quotation columns (a summary sheet: its first field column is its value),
    for a declaration that names no header of the template, and on any trouble."""
    try:
        from . import review_call
        decl = declared(template, roots)
        if not decl:
            return []
        rows = review_call.template_rows(template, list(fields), roots=roots)
        heads, _own = review_call._template_header_text(template, roots=roots)
        ccols = {k for k, h in heads.items() if _norm(h) == decl["clause"]}
        fcols = {k for k, h in heads.items() if _norm(h) == decl["finding"]}
    except Exception:  # noqa: BLE001
        return []
    have = set(fields)
    keep = set(only) if only is not None else None
    out = []
    for r in rows:
        by_col = {col: name for col, name in r.get("fields") or []}
        cf = next((by_col[c] for c in by_col if c in ccols), "")
        ff = next((by_col[c] for c in by_col if c in fcols), "")
        if cf and ff and cf != ff and cf in have and ff in have and (keep is None or ff in keep):
            out.append({"clause": cf, "finding": ff})
    return out


# ------------------------------------------------------------------ a source reference is no value (kept for the review: reference_only)
# The shapes the kit's own lines carry a place in ('page 3', 'line 12', 'clause 5', 'Sheet!B7') beside the file it stands in: '<place> (<file name>)'. A text that is only such
# references (joined by ';') says WHERE, never WHAT.
_PLACE = r"(?:(?:page|line|clause|section|row)\s+[\w.\-]+|[^()!;]+!\s*[A-Za-z]{1,3}\d+(?::[A-Za-z]{1,3}\d+)?)"
_REF = re.compile(r"^\s*%s\s*\(\s*[^()]+\.[A-Za-z0-9]{2,5}\s*\)\s*$" % _PLACE, re.I)


def reference_only(text) -> bool:
    """True when the text is nothing but one or more source references in the form the kit's lines carry ('page 1 (a.pdf); Rent Roll!A1 (b.xlsx)')."""
    parts = [p for p in str(text if text is not None else "").split(";") if p.strip()]
    return bool(parts) and all(_REF.match(p) for p in parts)


# ------------------------------------------------------------------ the ask
def system(base: str) -> str:
    """The fill instruction with its reply sentence as it reads at 1 ('' stays '')."""
    return base.replace(OLD_REPLY, REPLY, 1) if OLD_REPLY in base else base


def rows_line(rows: list) -> str:
    return "%s: %s. Every other field that has an answer is given in \"values\"." % (ROWS_HEAD, ", ".join("%s (%s)" % (r["finding"], r["clause"]) for r in rows))


def docs_line() -> str:
    return DOCS_LINE


def document_names(d: dict) -> list:
    """The file names the job's DOCUMENT lines carry, in the order read, each once (the closed list a pair's "document" is chosen from); [] when the job holds none."""
    out: list = []
    for x in (d or {}).get("docs") or []:
        n = os.path.basename(str((x or {}).get("file") or "")) if isinstance(x, dict) else ""
        if n and n != "?" and n not in out:
            out.append(n)
    return out


def add_rows_line(user: str, rows: list, docs=None) -> str:
    """The user message with the rows line (and, when the job's documents are given, the line about each pair's document) under its FIELDS line (the first blank line after it)."""
    add = rows_line(rows) + (("\n" + DOCS_LINE) if docs else "")
    i = user.find("FIELDS: ")
    j = user.find("\n\n", i) if i >= 0 else -1
    if j < 0:
        return user + "\n\n" + add
    return user[:j] + "\n" + add + user[j:]


def schema(rows: list, fields: list, docs=None) -> dict:
    """The strict schema of the answer: rows by finding field, each {quotes: [{clause, quote}, ...], meaning}; values = every asked field that is not a row's own, each optional.
    docs (S70, the job's file names): each pair also has a required "document", a string from exactly that list (an enum made per job); none = the pair of before."""
    own = {x for r in rows for x in (r["clause"], r["finding"])}
    pair = {"type": "object", "properties": {k: {"type": "string"} for k in ("clause", "quote")}, "required": ["clause", "quote"], "additionalProperties": False}
    if docs:
        pair["properties"]["document"] = {"type": "string", "enum": list(docs)}
        pair["required"] = ["clause", "quote", "document"]
    entry = {"type": "object", "properties": {"quotes": {"type": "array", "items": pair}, "meaning": {"type": "string"}},
             "required": ["quotes", "meaning"], "additionalProperties": False}
    rest = [f for f in fields if f not in own]
    return {"type": "object",
            "properties": {"rows": {"type": "object", "properties": {r["finding"]: entry for r in rows}, "required": [r["finding"] for r in rows],
                                    "additionalProperties": False},
                           "values": {"type": "object", "properties": {f: {"type": "string"} for f in rest}, "required": [], "additionalProperties": False}},
            "required": ["rows", "values"], "additionalProperties": False}


def response_format(rows: list, fields: list, docs=None) -> dict:
    return {"type": "json_schema", "json_schema": {"name": "checklist_fill_rows", "schema": schema(rows, fields, docs), "strict": True}}


# ------------------------------------------------------------------ the cells, composed by code
_MARKS = "\"\u201c\u201d\u201e\u201f\u00ab\u00bb"


def _text(v) -> str:
    return " ".join(str(v if v is not None else "").split())


def _quote(v) -> str:
    """The brain's quote as text between marks: its own outer pair of marks off, a mark inside it as the document writes a quotation inside one
    ('Base Year'), a trailing , ; : off (the words are the clause's, the stop is the sentence's)."""
    q = _text(v)
    if len(q) > 1 and q[0] in _MARKS and q[-1] in _MARKS:
        q = q[1:-1]
    elif sum(q.count(ch) for ch in _MARKS) % 2:
        q = q[1:] if q[:1] in _MARKS else (q[:-1] if q[-1:] in _MARKS else q)
    for ch in _MARKS:
        q = q.replace(ch, "'")
    return q.strip().rstrip(",;: ")


_TAG = re.compile(r"\s*\[(?:(?P<label>[^\[\]]*?):\s+)?(?:line|page)\s+\d+(?:\s*\[OCR\])?(?:,\s*clause\s+(?P<clause>[^\]\s,]+))?\]")


def untag(text) -> str:
    """The text with each bracket the lines shown to the fill carry ('[<document>: line N, clause X]', written by job_chain._facts_text and _words_text) read out:
    the document's name stays beside the clause, the line number goes (it is a place in the kit's reading, a figure no fact holds). The clause the bracket names
    is added only when the words before it do not already name it (review_call.cell_labels, the kit's reader of a clause cell): 'Section 3.3 [B: line 32,
    clause 5]' -> 'Section 3.3 (B, clause 5)'; 'Section 3.1 [A: line 41, clause 3.1]' -> 'Section 3.1 (A)' (A and B stand for a document's name). Text with no bracket is returned as it is."""
    s = str(text if text is not None else "")
    if not _TAG.search(s):
        return s
    out, pos = "", 0
    for m in _TAG.finditer(s):
        out += s[pos:m.start()]
        pos = m.end()
        label, x = (m.group("label") or "").strip(), (m.group("clause") or "").strip().strip(".").lower()
        redundant = not x
        if x and not out.strip():
            out, redundant = out.rstrip() + "Clause " + x, True
        elif x:
            try:
                from . import review_call
                redundant = x in review_call.cell_labels(out)
            except Exception:  # noqa: BLE001
                redundant = False
        inner = ([label] if label else []) + ([] if redundant else ["clause " + (m.group("clause") or "").strip().strip(".")])
        if inner:
            out += " (%s)" % ", ".join(inner)
    return " ".join((out + s[pos:]).split())


def _place(clause: str, document: str) -> str:
    """S70: a clause number with the document the brain named for it, in the form clause_doc's citation reader reads ('Clause 5 (<file>)'; a cell that holds a file name holds words, so a bare number after the first would be read as a figure). A clause that already carries the
    file name, or a pair with no clause number or no document, is written as it is."""
    if not clause or not document:
        return clause
    named = document.lower() in clause.lower()
    if not re.search(r"[^\W\d_]", re.sub(r"\([^()]*\)", "", clause.lower().replace(document.lower(), ""))):     # a bare number ('5', '3.3', '5 (a name)') takes the clause word: among words a number is a citation only after it
        clause = "Clause " + clause
    return clause if named else "%s (%s)" % (clause, document)


def _pairs(entry: dict) -> list:
    """[(clause, quote)] of a row's answer: its list of pairs, or the one {clause, quote} of the first shape. A pair that names its document (S70) carries it in its clause."""
    q = entry.get("quotes")
    if isinstance(q, list):
        return [(_place(untag(_text(p.get("clause"))), _text(p.get("document"))), _quote(p.get("quote"))) for p in q if isinstance(p, dict)]
    return [(untag(_text(entry.get("clause"))), _quote(entry.get("quote")))]


def cells(entry: dict) -> tuple:
    """(clause cell, finding cell, note): the composed cells of one row's answer, {quotes: [{clause, quote}, ...], meaning} (the first shape {clause, quote,
    meaning} is one pair); note is 'empty_quote_not_stated' when no pair has words and the meaning does not begin with the kit's Not stated wording, else ''.
    The clause cell is the pairs' clauses, each once, joined by '; '. The finding is '<clause 1> states "<quote 1>". <clause 2> states "<quote 2>". <meaning>';
    a finding whose meaning begins with Not stated keeps it first, '<meaning> <clause 1> covers "<quote 1>". <clause 2> covers "<quote 2>".'; a pair with no
    words adds its clause to the clause cell and no quotation. A bracket of a shown line is read out of every cell (untag)."""
    try:
        from .job_chain import NOT_STATED
    except Exception:  # noqa: BLE001
        NOT_STATED = "Not stated"
    pairs, meaning = _pairs(entry), untag(_text(entry.get("meaning")))
    clauses: list = []
    for c, _q in pairs:
        if c and c not in clauses:
            clauses.append(c)
    clause = "; ".join(clauses)
    stated = meaning.lower().startswith(NOT_STATED.lower())
    said: list = []
    for c, q in pairs:
        if q and (c, q) not in said:
            said.append((c, q))
    if not said:
        return clause, meaning, ("" if (stated or not meaning) else "empty_quote_not_stated")
    marked = [(c, '"%s"%s' % (q, "" if q[-1] in ".!?" else ".")) for c, q in said]
    if stated:
        return clause, " ".join(x for x in [meaning] + [(("%s covers %s" % (c, mk)) if c else mk) for c, mk in marked] if x), ""
    return clause, " ".join(x for x in [(("%s states %s" % (c, mk)) if c else mk) for c, mk in marked] + [meaning] if x), ""


def _row_ok(e) -> bool:
    if not isinstance(e, dict) or not isinstance(e.get("meaning"), str):
        return False
    q = e.get("quotes")
    if isinstance(q, list):
        return all(isinstance(p, dict) and isinstance(p.get("clause"), str) and isinstance(p.get("quote"), str) for p in q)
    return all(isinstance(e.get(k), str) for k in ("clause", "quote"))


def merge(answer: dict, rows: list, clause_ok=None, held=None) -> tuple:
    """(the answer's 'values' object with each asked row's cells composed into it, the record). A row the
    answer leaves out or breaks gets no cell here (the fill reads it as it reads any field the brain left out) and is named in 'missing'.
    clause_ok: the clause fields that may be written (the row-fix round writes only the fields it named; None = all). held: {clause field: its
    held cell}; a row whose clause the brain gave differently from a held clause cell that stays is named in 'clause_differs'."""
    out = dict((answer or {}).get("values") or {}) if isinstance((answer or {}).get("values"), dict) else {}
    out = {k: (untag(v) if isinstance(v, str) else v) for k, v in out.items()}
    ans = (answer or {}).get("rows") if isinstance((answer or {}).get("rows"), dict) else {}
    rec = {"asked": [r["finding"] for r in rows], "composed": [], "missing": [], "empty_quote_not_stated": [], "clause_differs": []}
    for r in rows:
        e = ans.get(r["finding"])
        if not _row_ok(e):
            rec["missing"].append(r["finding"])
            continue
        c, f, note = cells(e)
        out[r["finding"]] = f
        rec["composed"].append(r["finding"])
        if note:
            rec["empty_quote_not_stated"].append(r["finding"])
        if clause_ok is None or r["clause"] in clause_ok:
            out[r["clause"]] = c
        elif held is not None and r["clause"] in held:
            try:
                from . import review_call
                if set(review_call.cell_labels(c)) != set(review_call.cell_labels(str(held[r["clause"]]))):
                    rec["clause_differs"].append(r["finding"])
            except Exception:  # noqa: BLE001
                pass
    return out, rec


# ------------------------------------------------------------------ the figure repair of a row (b31 S69)
def repair_rows(template: str, fields: list, roots, held: dict, named: list) -> list:
    """The rows the figure repair re-asks in the schema: the named finding fields that the fill composed from pairs (their entries are in
    held, the job record's quote_field 'rows') and whose clause column is among the fields. [] at 0 and for a row the fill did not compose."""
    if not on() or not isinstance(held, dict) or not held:
        return []
    return [r for r in rows_of(template, fields, roots, only=list(named)) if isinstance(held.get(r["finding"]), dict)]


def repair_entry(answer, earlier):
    """The row's entry after the repair: the answer's own when it carries a pair with words; else the earlier pairs with the answer's meaning
    (the repair is asked about a figure of the meaning, so the meaning alone may change). None when the answer is no usable entry."""
    if not _row_ok(answer):
        return None
    have = [p for p in (answer.get("quotes") if isinstance(answer.get("quotes"), list) else [answer]) if isinstance(p, dict) and _text(p.get("quote"))]
    if have:
        return answer
    prior = earlier.get("quotes") if isinstance(earlier.get("quotes"), list) else [{"clause": earlier.get("clause", ""), "quote": earlier.get("quote", "")}]
    return {"quotes": [dict(p) for p in prior if isinstance(p, dict)], "meaning": answer["meaning"]}
