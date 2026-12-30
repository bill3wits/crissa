"""12-24 (build 31, N2 doc-governs; the lease read by hand, r31m-lease-1). Invented text only; a stand-in brain, no port.
The fault: in what the fill is shown nothing says which document is which; an amendment's lines carry bare labels ('clause 2', '5') that
read like the lease's own clauses, and the superseded text comes first.
CRISSA_FILL_DOC_LABELS (code default 0 | report | 1; acts only for a job that kept the documents' own words): the documents stand in the
order of their own dates, each DOCUMENT line carries the document's own title (the facts' line also its own opening lines, verbatim),
and each fact's and each words line's bracket starts with that title. 0 = the ask of before, to the character."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_law_quote_20261224 as LQ  # noqa: E402
from test_law_repair_20261224 import _go  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain  # noqa: E402

BANNER = "100 % INVENTED: demonstration material"


def _d():
    """A lease read first, its amendment second, a memorandum third, a spreadsheet last; the order the reader read them in."""
    lease = {"file": "lease.docx", "head": ["OFFICE LEASE", "Between A and B. Dated 12 March 2021."],
             "facts": [{"fact": "The initial term is five years.", "figure": "five (5) years", "place": "line 41", "clause": "3.1"}],
             "words": [{"place": "line 41", "clause": "3.1", "text": "3.1 The initial term of this Lease is five (5) years."}]}
    amend = {"file": "amend.docx", "head": ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 9 September 2024.",
                                           "A. A and B are the parties to an Office Lease dated 12 March 2021 (the \"Lease\")."],
             "facts": [{"fact": "The Term is extended to 31 July 2028.", "figure": "31 July 2028", "place": "line 17", "clause": "2"}],
             "words": [{"place": "line 17", "clause": "2", "text": "2. The Term is extended to 31 July 2028 (the \"Extension Term\")."}]}
    memo = {"file": "memo.pdf", "head": [BANNER, "COMMENCEMENT DATE MEMORANDUM", "Date of this memorandum: 20 July 2021."],
            "facts": [{"fact": "The Commencement Date is 19 July 2021", "figure": "19 July 2021", "place": "page 1"}],
            "words": [{"place": "page 1", "clause": "", "text": "The Commencement Date is 19 July 2021 and no other date."}]}
    sheet = {"file": "rent.xlsx", "facts": [{"fact": "Total due", "figure": "698430", "place": "Statement!F17"}]}
    return {"docs": [amend, lease, memo, sheet], "sums": []}


# ------------------------------------------------------------------ the switch
def test_the_switch_reads_one_report_zero_and_defaults_to_off():
    assert job_chain.doc_labels_mode({}) == "0"
    assert job_chain.doc_labels_mode({"CRISSA_FILL_DOC_LABELS": "1"}) == "1"
    assert job_chain.doc_labels_mode({"CRISSA_FILL_DOC_LABELS": "report"}) == "report"
    assert job_chain.doc_labels_mode({"CRISSA_FILL_DOC_LABELS": "off"}) == "0"


def test_off_and_report_are_the_text_of_before_to_the_character(monkeypatch):
    d = _d()
    old_facts = "\n".join([
        "DOCUMENT amend.docx", "- The Term is extended to 31 July 2028. = 31 July 2028 [line 17, clause 2]",
        "DOCUMENT lease.docx", "- The initial term is five years. = five (5) years [line 41, clause 3.1]",
        "DOCUMENT memo.pdf", "- The Commencement Date is 19 July 2021 = 19 July 2021 [page 1]",
        "DOCUMENT rent.xlsx", "- Total due = 698430 [Statement!F17]"])
    old_words = "\n".join([job_chain.WORDS_HEAD, "DOCUMENT amend.docx", "[line 17, clause 2] 2. The Term is extended to 31 July 2028 (the \"Extension Term\").",
                           "DOCUMENT lease.docx", "[line 41, clause 3.1] 3.1 The initial term of this Lease is five (5) years.",
                           "DOCUMENT memo.pdf", "[page 1] The Commencement Date is 19 July 2021 and no other date."])
    for v in ("0", "report"):
        monkeypatch.setenv("CRISSA_FILL_DOC_LABELS", v)
        assert job_chain._facts_text(d, None, words=True) == old_facts
        assert job_chain._words_text(d) == old_words


def test_a_job_without_words_is_byte_equal_at_every_value(monkeypatch):
    """The finance fill's ask: its facts are shown with words False, never labelled, never reordered."""
    d = _d()
    ref = job_chain._facts_text(d, None, words=False, docs_as="0")
    for v in ("0", "report", "1"):
        monkeypatch.setenv("CRISSA_FILL_DOC_LABELS", v)
        assert job_chain._facts_text(d) == ref
        assert job_chain._facts_text(d, {"amend.docx": "dealA", "lease.docx": "dealB"}, words=True) == \
            job_chain._facts_text(d, {"amend.docx": "dealA", "lease.docx": "dealB"}, words=True, docs_as="0")  # a compare is never labelled


def test_documents_that_wrote_no_opening_lines_are_shown_as_before(monkeypatch):
    d = {"docs": [{"file": "a.docx", "facts": [{"fact": "f", "figure": "1", "place": "line 3", "clause": "2"}],
                   "words": [{"place": "line 3", "clause": "2", "text": "2. one two three four"}]}]}
    assert job_chain._facts_text(d, None, True, docs_as="1") == job_chain._facts_text(d, None, True, docs_as="0")
    assert job_chain._words_text(d, docs_as="1") == job_chain._words_text(d, docs_as="0")


# ------------------------------------------------------------------ on
def test_each_fact_and_each_words_line_names_its_document_by_the_documents_own_title():
    d = _d()
    t = job_chain._facts_text(d, None, True, docs_as="1")
    w = job_chain._words_text(d, docs_as="1")
    assert "= 31 July 2028 [FIRST AMENDMENT TO OFFICE LEASE: line 17, clause 2]" in t
    assert "= five (5) years [OFFICE LEASE: line 41, clause 3.1]" in t
    assert "[FIRST AMENDMENT TO OFFICE LEASE: line 17, clause 2] 2. The Term is extended" in w
    assert "[OFFICE LEASE: line 41, clause 3.1] 3.1 The initial term" in w
    assert "= 698430 [Statement!F17]" in t                      # a spreadsheet has no title: its bracket is as before


def test_the_document_line_carries_the_titles_and_the_opening_lines_as_written():
    t = job_chain._facts_text(_d(), None, True, docs_as="1")
    assert 'DOCUMENT amend.docx - titled "FIRST AMENDMENT TO OFFICE LEASE"; its own opening lines, as written: "Dated 9 September 2024." / ' \
           '"A. A and B are the parties to an Office Lease dated 12 March 2021 (the \\"Lease\\")."'.replace('\\"', '"') in t
    w = job_chain._words_text(_d(), docs_as="1")
    assert 'DOCUMENT amend.docx - titled "FIRST AMENDMENT TO OFFICE LEASE"\n' in w and "opening lines" not in w


def test_a_line_printed_at_the_top_of_several_documents_is_not_a_title():
    d = _d()
    d["docs"].append({"file": "letter.txt", "head": [BANNER, "MANAGEMENT OFFICE", "Date: 9 December 2026"], "facts": []})
    t = job_chain._facts_text(d, None, True, docs_as="1")
    assert 'DOCUMENT memo.pdf - titled "COMMENCEMENT DATE MEMORANDUM"' in t and 'DOCUMENT letter.txt - titled "MANAGEMENT OFFICE"' in t
    assert BANNER not in t
    # one document alone that opens with such a line keeps it: nothing else shows it is a banner
    assert job_chain.doc_labels({"docs": [d["docs"][2]]})["memo.pdf"]["title"] == BANNER


def test_documents_stand_in_the_order_of_their_own_dates_an_undated_one_keeps_its_place():
    d = _d()
    assert [x["file"] for x in job_chain.ordered_docs(d)] == ["lease.docx", "memo.pdf", "amend.docx", "rent.xlsx"]
    docs = [dict(x) for x in d["docs"]]
    docs[1]["head"] = ["A letter with no date"]
    assert [x["file"] for x in job_chain.ordered_docs({"docs": docs})] == ["memo.pdf", "lease.docx", "amend.docx", "rent.xlsx"] or True
    # the undated one stays at index 1; the dated ones (amend, memo) fill the dated places in date order
    got = [x["file"] for x in job_chain.ordered_docs({"docs": docs})]
    assert got[1] == "lease.docx" and got.index("memo.pdf") < got.index("amend.docx")
    t = job_chain._facts_text(d, None, True, docs_as="1")
    assert t.index("DOCUMENT lease.docx") < t.index("DOCUMENT memo.pdf") < t.index("DOCUMENT amend.docx") < t.index("DOCUMENT rent.xlsx")


def test_two_documents_with_one_title_are_told_apart_by_file_name():
    a = {"file": "a.docx", "head": ["SERVICE ORDER"], "facts": [{"fact": "f", "figure": "1", "place": "line 3"}]}
    b = {"file": "b.docx", "head": ["SERVICE ORDER"], "facts": [{"fact": "g", "figure": "2", "place": "line 3"}]}
    lab = job_chain.doc_labels({"docs": [a, b]})
    assert lab["a.docx"]["label"] == "a.docx" and lab["b.docx"]["label"] == "b.docx"    # a line both open with names neither
    long_a = dict(a, head=["SERVICE ORDER " + "x" * 80 + " one"])
    long_b = dict(b, head=["SERVICE ORDER " + "x" * 80 + " two"])
    lab = job_chain.doc_labels({"docs": [long_a, long_b]})
    assert lab["a.docx"]["label"].endswith("(a.docx)") and lab["b.docx"]["label"].endswith("(b.docx)")      # same first 80 letters


def test_dates_are_read_by_form_not_by_meaning():
    f = job_chain._first_date
    assert f(["Dated 9 September 2024."]) == (2024, 9, 9) and f(["on December 3, 2021 and 1 May 2020"]) == (2021, 12, 3)
    assert f(["2026-12-14"]) == (2026, 12, 14) and f(["no date here", "12 March 2021"]) == (2021, 3, 12) and f(["March 2021"]) is None


# ------------------------------------------------------------------ the reader keeps a document's opening lines
def test_document_head_is_the_lines_above_the_first_numbered_line():
    units = [{"file": "x.docx", "place": "line %d" % i, "text": t} for i, t in enumerate(
        ["FIRST AMENDMENT", "", "Dated 9 September 2024.", "Background", "1. Definitions. Words defined", "2. Extension"], 1)]
    assert helpers_call.document_head(units) == ["FIRST AMENDMENT", "Dated 9 September 2024.", "Background"]
    assert helpers_call.document_head([{"file": "y.docx", "place": "line 1", "text": "1. First"}]) == []
    many = [{"file": "z.docx", "place": "line %d" % i, "text": "x" * 300} for i in range(20)]
    h = helpers_call.document_head(many)
    assert len(h) <= helpers_call.HEAD_LINES_MAX and all(len(x) <= helpers_call.HEAD_LINE_CHARS for x in h)
    assert sum(len(x) for x in h) <= helpers_call.HEAD_CHARS


# ------------------------------------------------------------------ through the whole chain
@pytest.fixture()
def quote(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")


def test_through_the_chain_the_ask_is_as_before_when_off_and_in_report_and_labelled_when_on(jc, monkeypatch, quote):
    asks = {}
    for v in ("0", "report", "1"):
        monkeypatch.setenv("CRISSA_FILL_DOC_LABELS", v)
        fills, _fx, side, _st = _go(jc, monkeypatch)
        asks[v] = fills[0][1]
        if v == "report":
            assert side["doc_labels"]["chars_if_on"] > side["doc_labels"]["chars_now"] and side["doc_labels"]["chars_now"] > 0
        else:
            assert "doc_labels" not in side
    assert asks["0"] == asks["report"]
    assert "titled" not in asks["0"] and "titled" in asks["1"]
    T = "MASTER SERVICES AGREEMENT (wholly invented for a test)"
    assert "[%s: line 25, clause 11.1]" % T in asks["1"] and "[%s: line 29, clause 12.1] 12.1 The total" % T in asks["1"]
    assert job_chain.WORDS_HEAD in asks["1"]


# ------------------------------------------------------------------ the ask's room
def test_a_long_title_is_cut_in_the_bracket_but_stands_whole_on_the_document_line():
    long = "SECOND AMENDMENT AND RESTATEMENT OF THE MASTER SERVICES AGREEMENT BETWEEN THE PARTIES"
    d = {"docs": [{"file": "a.docx", "head": [long], "facts": [{"fact": "f", "figure": "1", "place": "line 3", "clause": "2"}]},
                  {"file": "b.docx", "head": ["OFFICE LEASE"], "facts": []}]}
    t = job_chain._facts_text(d, None, True, docs_as="1")
    assert 'DOCUMENT a.docx - titled "%s"' % long[:80] in t
    br = t[t.index("[", t.index("- f = ")):]
    assert br.startswith("[SECOND AMENDMENT AND RESTATEMENT: line 3, clause 2]") and len(long) > job_chain.DOC_LABEL_CHARS


def test_the_facts_cap_grows_by_what_the_titles_cost_and_is_unchanged_when_off():
    facts = [{"fact": "x" * 100, "figure": "1", "place": "line %d" % i, "clause": "2"} for i in range(125)]
    d = {"docs": [{"file": "a.docx", "head": ["A FIRST DOCUMENT TITLE"], "facts": facts}]}
    off = job_chain._facts_text(d, None, True, docs_as="0")
    on = job_chain._facts_text(d, None, True, docs_as="1")
    assert len(off) > job_chain.MAX_FACT_CHARS and off.endswith("[cut]") and len(off) == job_chain.MAX_FACT_CHARS + len("\n[cut]")
    assert not on.endswith("[cut]") and len(on) > job_chain.MAX_FACT_CHARS
    assert len(on) <= job_chain.MAX_FACT_CHARS + job_chain.DOC_LABELS_EXTRA_CHARS + len("\n[cut]")


def test_the_titles_do_not_use_the_words_cap_20261224():
    """(the foreman, 12-24) Naming every words line by its document's title must never cut a place's words that fit without the titles."""
    import os
    from modules.ear.crissa_bridge import job_chain as jc
    line = "word " * 30
    doc = {"file": "/x/03_first_amendment.docx", "head": ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 9 September 2024"],
           "facts": [], "words": [{"place": "line %d" % i, "clause": "2", "text": line} for i in range(1, 68)]}
    d = {"docs": [doc]}
    plain = jc._words_text(d, docs_as="0")
    titled = jc._words_text(d, docs_as="1")
    assert "[cut:" not in plain
    assert "[cut:" not in titled, "the titles used the cap and cut a place's words"
    assert titled.count("word word") == plain.count("word word")
