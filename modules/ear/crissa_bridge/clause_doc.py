"""b31 S58 (CRISSA_CLAUSE_WITH_DOCUMENT): A CITED CLAUSE IS LOOKED UP WITH ITS DOCUMENT.

A row's own words name a clause by number and often the document beside it ('4.2 (First Amendment)', 'clause 5 of 03_first_amendment.docx',
'Lease 3.3'). Looked up by the bare number, the first document that has a clause of that number won, so a row citing the amendment's clause 5
was shown, and checked against, the lease's clause 5. Here the document is read from the words next to the number and matched by the
kit's own document matcher (job_chain.docs_named_by_titles: a file name written in the words, or a word of a document's title that no
other document's title holds). Nothing here is a list of words: the window is cut at punctuation and at the next clause number, and a
window that names no document, or two, names none (the lookup is then the one of before).

Switch CRISSA_CLAUSE_WITH_DOCUMENT: '1' = the document the words name is the document the clause is taken from; 'report' = the lookup is the
one of before, to the character, and the records carry what would differ; '0' = off, nothing recorded."""
from __future__ import annotations

import os
import re

CLAUSE_WITH_DOCUMENT_ENV = "CRISSA_CLAUSE_WITH_DOCUMENT"
NO_DOCUMENT = "no document named"
AFTER_MAX = 90           # the words after a number that can name its document
BEFORE_MAX = 50          # the words before it
_QUOTES = "\"\u201c\u201d"
_PART_END = re.compile(r"[;\n]|\.(?=\s)")


def mode(env=None) -> str:
    """'1' | 'report' | '0' (code default and shipped value 'report')."""
    e = os.environ if env is None else env
    v = str(e.get(CLAUSE_WITH_DOCUMENT_ENV, "report")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return "0"
    return "1" if v in ("1", "true", "yes", "on") else "report"


def label_matches(value: str) -> list:
    """[(label, start, end)] of every clause number clause_labels reads in value (the same finder, with its place)."""
    from . import review_call, review_dates
    return [(m.group(1).lower(), m.start(), m.end()) for m in review_call._SIL_LABEL.finditer(review_dates.blank_dates(value))]


def _cut_quotes(words: str, keep_tail: bool) -> str:
    """The part of a window outside a quotation: before the first quotation mark (words after a number) or after the last (words before it)."""
    idx = [i for i, ch in enumerate(words) if ch in _QUOTES]
    if not idx:
        return words
    return words[idx[-1] + 1:] if keep_tail else words[:idx[0]]


def windows(value: str, matches: list, i: int) -> tuple:
    """(after, before): the words after and before match i of `matches` ([(label, start, end)] over value), inside its own part of the text
    (a part ends at a semicolon, a line end or a sentence's full stop), after to the next clause number, before only when no number stands earlier in the part, cut at quotation marks."""
    v = str(value or "")
    _lab, s, e = matches[i]
    stops = [m.end() for m in _PART_END.finditer(v)]              # the end of a part: a semicolon, a line end, a sentence's full stop
    seg_start = max([x for x in stops if x <= s] or [0])
    seg_end = min([m.start() for m in _PART_END.finditer(v, e)] or [len(v)])
    nxt = [m[1] for m in matches[i + 1:] if m[1] >= e]
    after = v[e:min([seg_end] + nxt[:1])][:AFTER_MAX]
    in_part = [m for m in matches[:i] if m[2] > seg_start]
    before = "" if in_part else v[seg_start:s][-BEFORE_MAX:]       # words between two numbers of one part belong to the first
    return _cut_quotes(after, False), _cut_quotes(before, True)


def document_named(value: str, matches: list, i: int, titles: dict, have=None):
    """The one document the words next to match i name (after the number first, else before it), or None: no match, two documents named, or
    a document that has no clause of that number (`have`, a set of file names, when given). At 1 (S62) the two windows are both read: a window
    that names one document and the other window naming ANOTHER (a title's word that stands in the row's prose: 'Expiration Date' after a number
    whose name stands before it) leave the number with no document, as two names in one window do; the row's other mentions of that number
    then decide (job_chain._row_lines_with_document). A document named by the word right before the number ('Amendment 5') is that number's document
    whatever else the part holds."""
    if not titles:
        return None
    from . import job_chain, review_call
    if mode() == "1":                                      # S62: the word that stands directly before the number names a document ('Amendment 5'): that is the document
        w = review_call._GOV_WORD.search(str(value or "")[:matches[i][1]])
        adj = job_chain.docs_named_by_titles(titles, w.group(1)) if w else set()
        if len(adj) == 1:
            f = next(iter(adj))
            return f if (have is None or f in have) else None
    found: list = []
    for words in windows(value, matches, i):
        named = job_chain.docs_named_by_titles(titles, words)
        if len(named) == 1:
            found.append(next(iter(named)))
            if mode() != "1":
                break
    if not found:
        return None
    if len(set(found)) > 1:
        return None
    f = found[0]
    return f if (have is None or f in have) else None


def cited_spans(value: str, titles: dict | None = None) -> list:
    """[(label, start, end)] of every number in value that is CITED: a number after the clause word (review_call._Q_CLAUSE_WORD) or a dotted /
    lettered one (review_call._Q_DOTTED). A bare whole number in running words ('five (5) Lease Years', 'a 3 percent rise') is a figure, not a
    citation. THE ONE READER: job_chain._cited_labels and is_citation both answer through it, so the two cannot drift.
    S62: with `titles` ({file: the document's own title}, the job's own documents) a bare number that stands right after the NAME OF ONE of those
    documents ('Amendment 7', '(Amendment 3)'; the kit's matcher: a word of a title no other title holds, or the file name) is a citation too.
    Without titles the answer is the one of before."""
    from . import review_call
    out: list = []
    for m in list(review_call._Q_CLAUSE_WORD.finditer(str(value or ""))) + list(review_call._Q_DOTTED.finditer(str(value or ""))):
        lb = m.group(1).lower().strip(".")
        if lb:
            out.append((lb, m.start(1), m.end(1)))
    if titles:
        from . import job_chain
        v = str(value or "")
        have = {s for _l, s, _e in out}
        for lb, s, e in label_matches(v):
            if s in have:
                continue
            w = review_call._GOV_WORD.search(v[:s])           # the word that stands directly before the number
            if w and len(job_chain.docs_named_by_titles(titles, w.group(1))) == 1:
                out.append((lb, s, e))
    return out


def cited_labels(value: str, titles: dict | None = None) -> list:
    """The clause numbers a value cites, first seen first (cited_spans, without repeats)."""
    out: list = []
    for lb, _s, _e in cited_spans(value, titles):
        if lb not in out:
            out.append(lb)
    return out


def is_citation(value: str, start: int, lab: str, titles: dict | None = None) -> bool:
    """True when the number lab standing at `start` of value is a citation (cited_spans)."""
    return any(lb == lab and s <= start < e for lb, s, e in cited_spans(value, titles))


def cell_cited(value: str, titles: dict | None = None) -> list:
    """The clause numbers a clause-column CELL names, read through the one reader of a citation (cited_labels): of the numbers
    review_call.cell_labels reads, those that reader cites, and the number the cell begins with, stay, and a figure in the cell's words ('eighteen (18) months') is no label; the numbers
    that follow the name of one of the job's own documents ('as replaced by Amendment 5') join them. A cell that holds no word at all (bare reference
    numbers and separators: '5', '5; 9', '3.3, 5') is its reference: review_call.cell_labels reads it as it was."""
    from . import review_call
    base = review_call.cell_labels(value)
    if not re.search(r"[^\W\d_]{2,}", str(value or "")):
        return base
    plain = cited_labels(value)
    begins = review_call.leading_labels(value)              # the number a cell begins with is its reference ('5 (First Amendment)')
    out = [lb for lb in base if lb in plain or lb in begins]
    for lb in cited_labels(value, titles):
        if lb not in plain and lb not in out:
            out.append(lb)
    return out


def document_for_label(value: str, lab: str, titles: dict, have=None, cited_only: bool = False):
    """The document the words of value name beside clause number lab (the first place the number stands; with cited_only, the first place
    it stands as a citation), or None. A clause-column cell is read with cited_only False (a bare '5' there is the reference)."""
    ms = label_matches(value)
    for i, m in enumerate(ms):
        if m[0] == lab and (not cited_only or is_citation(value, m[1], lab, titles)):
            return document_named(value, ms, i, titles, have)
    return None


def row_document(lab: str, texts: list, titles: dict, have=None):
    """The document a row's own cells name beside clause number lab: the first cell, in the order given, that names exactly one. The first
    text is the clause cell; the others are the row's findings, read for citations only."""
    for k, t in enumerate(texts):
        f = document_for_label(t, lab, titles, have, cited_only=k > 0)
        if f:
            return f
    return None


def span_titles(spans: dict) -> dict:
    """{file: its own title} for the documents the checker read: the first opening line no other document's opening lines repeat (the reading
    job_chain.doc_labels makes of the job's own documents)."""
    from . import in_force_shown as ifs
    heads = ifs.heads_of(spans)
    return {f: ifs._own_title(f, heads) for f in heads}
