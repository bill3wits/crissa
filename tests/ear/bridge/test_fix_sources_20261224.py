"""12-24 (build 31 wave 10, S4 fix-keeps-sources). Invented text only; a stand-in brain, no port.
The fault (22 CHECKED law lists read by hand): the row-fix round shows only the held value, the checker's reason and the one clause the reason
names, so an answer can drop the amendment a held row cites (2 rows made worse, 1 written wrong); and CHECKED proves a quotation, not that it
is from the document in force (lease rows 1, 2 and 4 quote only the old lease in all six CHECKED lists).

1. CRISSA_FIX_ROWS_SOURCES (code default 0): the row-fix ask shows every document's line of each clause the held row cites, newest document
   first, each named; a new value that drops a document or clause the held value named is not taken (fix_rows.kept_for_source).
2. CRISSA_REVIEW_QUOTE_IN_FORCE (default report; 1 holds; 0 off): a row whose only proved quotation is from a document that a later one
   names at the cited clause is named.
3. CRISSA_FILL_CITE_NAMES_DOC (code default 0): with two documents that have numbered clauses, the quote instruction asks for the
   document's name beside the clause number."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
import test_law_not_stated_20261224 as NS  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
import test_fill_fix_rows_20261224 as FX  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain, review_call  # noqa: E402

# ---- a lease and the amendment that replaces its clause 4.1 (invented)
LEASE = {"file": "lease.docx", "head": ["COMMERCIAL LEASE AGREEMENT", "Dated 1 March 2024"],
         "clauses": [{"label": "2", "text": "2. Term of the Lease runs five years."},
                     {"label": "4.1", "text": "4.1 Base rent is $37.00 per square foot a year, rising to $38.00 in the second year."}]}
AMEND = {"file": "amend.docx", "head": ["FIRST AMENDMENT TO LEASE", "Dated 1 September 2025"],
         "clauses": [{"label": "2", "text": "2. Section 4.1 of the Lease is deleted and replaced as follows."},
                     {"label": "4.2", "text": "4.2 Base rent is $42.00 per square foot a year, rising to $43.26 in the second year."}]}
JOB = {"docs": [LEASE, AMEND]}                      # read in this order: the order of the files
HELD = {"clause_5": "Clause 4.1; First Amendment clause 4.2",
        "finding_5": "Clause 4.1 of the Lease: \"Base rent is $37.00\". First Amendment 4.2: rent is $42.00, a 3.00 % rise."}
REASON = {"kind": "FIGURE NOT TRACED", "field": "finding_5", "says": "has 2.7% inside its text", "where": "finding_5"}


# ------------------------------------------------------------------ 1. the ask
def test_the_switches_read_and_their_code_default_is_off():
    assert job_chain.fix_sources_on({}) is False and job_chain.fix_sources_on({"CRISSA_FIX_ROWS_SOURCES": "1"}) is True
    assert job_chain.cite_names_doc_on({}) is False and job_chain.cite_names_doc_on({"CRISSA_FILL_CITE_NAMES_DOC": "on"}) is True
    assert review_call.quote_in_force_mode({}) == "report"
    assert review_call.quote_in_force_mode({"CRISSA_REVIEW_QUOTE_IN_FORCE": "1"}) == "1"
    assert review_call.quote_in_force_mode({"CRISSA_REVIEW_QUOTE_IN_FORCE": "off"}) == "0"


def test_off_the_ask_shows_the_first_document_only_as_before(monkeypatch):
    monkeypatch.delenv("CRISSA_FIX_ROWS_SOURCES", raising=False)
    out = job_chain._row_clause_lines(JOB, {"clause_2": "Clause 2", "finding_2": "Clause 2 gives the term."}, "finding_2", {"says": "no words of clause 2"})
    assert out.count("\n") == 0 and out.startswith("  Clause 2 reads (lease.docx): ")      # the amendment's clause 2 is the lost one


def test_on_every_document_that_has_the_clause_is_shown_newest_first_and_named(monkeypatch):
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "1")
    both = {"clause_2": "Clause 2", "finding_2": "Clause 2 gives the term."}
    out = job_chain._row_clause_lines(JOB, both, "finding_2", {"says": "no words of clause 2"})
    lines = out.split("\n")
    assert len(lines) == 2
    assert lines[0].startswith("  Clause 2 reads (FIRST AMENDMENT TO LEASE, amend.docx)")           # the later document first
    assert lines[1].startswith("  Clause 2 reads (COMMERCIAL LEASE AGREEMENT, lease.docx)")
    out = job_chain._row_clause_lines(JOB, HELD, "finding_5", REASON)
    assert "Clause 4.1 reads (COMMERCIAL LEASE AGREEMENT, lease.docx)" in out and "Clause 4.2 reads (FIRST AMENDMENT TO LEASE, amend.docx)" in out


def test_on_the_ask_is_bounded(monkeypatch):
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "1")
    docs = [{"file": "d%d.docx" % i, "head": ["DOC %d" % i, "Dated %d March 2024" % (i + 1)],
             "clauses": [{"label": "7", "text": "7. Clause seven of the document number %d, with words enough." % i}]} for i in range(30)]
    out = job_chain._row_clause_lines({"docs": docs}, {"finding_1": "Clause 7"}, "finding_1", {"says": "clause 7"})
    assert out.count("\n") + 1 == job_chain.FIX_SOURCES_LINES_MAX


# ------------------------------------------------------------------ 1b. a row that loses a source is not taken
def test_a_value_that_drops_the_amendment_loses_a_source():
    held = HELD["finding_5"]
    drop = "Clause 4.1 of the Lease: \"Base rent is $37.00\", a 2.7 % rise."
    lost = job_chain.lost_sources(JOB, held, drop, REASON)
    assert lost["clauses"] == ["4.2"] and lost["documents"] == ["amend.docx"]
    keep = "Clause 4.1 of the Lease: \"Base rent is $37.00\". First Amendment 4.2: \"$42.00\" rising to $43.26, 3.00 %."
    assert job_chain.lost_sources(JOB, held, keep, REASON) == {"clauses": [], "documents": []}


def test_the_clause_the_checker_asked_to_put_right_may_change():
    held = "Clause 6.2: \"payable within thirty days\""
    reason = {"kind": "QUOTE NOT AT THE CITED CLAUSE", "says": "the quoted words are at lease.docx, line 3, not at clause 6.2", "where": ""}
    d = {"docs": [{"file": "x.docx", "clauses": [{"label": "6.2", "text": "6.2 Invoices are payable in thirty days."}, {"label": "b.2", "text": "B.2 Forty-five days."}]}]}
    assert job_chain.lost_sources(d, held, "Clause B.2: \"payable within forty-five days\"", reason) == {"clauses": [], "documents": []}
    assert job_chain.lost_sources(d, held, "Clause B.2: \"payable within forty-five days\"", {"says": "no words"})["clauses"] == ["6.2"]


def test_a_sub_clause_or_its_clause_holds_the_number():
    assert job_chain.lost_sources(JOB, "Clause 4.1 says", "Clause 4.1.2 says")["clauses"] == []
    assert job_chain.lost_sources(JOB, "Clause 4.1 says", "Clause 4 says")["clauses"] == []
    assert job_chain.lost_sources(JOB, "Clause 4.1 says", "Clause 5 says")["clauses"] == ["4.1"]
    assert job_chain.lost_sources({"docs": []}, "Clause 4.1 says", "Clause 5 says")["clauses"] == []      # no document read has a clause 4.1: nothing to keep
    assert job_chain.lost_sources(JOB, "a 3.00 % rise", "a rise")["clauses"] == []                           # '3.00 %' is a figure, not a clause


def test_a_document_is_named_by_its_file_or_a_word_of_a_title_no_other_has():
    assert job_chain.docs_named(JOB, "the First Amendment sets rent") == {"amend.docx"}
    assert job_chain.docs_named(JOB, "see amend.docx") == {"amend.docx"}
    assert job_chain.docs_named(JOB, "the Lease sets rent") == set()          # 'Lease' is in both titles: it names neither


def _round(jc, monkeypatch, answer, switch):
    """A held draft whose finding_6 cites clause 6.2 and Schedule B, B.2 (the reason names only 6.2's lack of words), and a fix answer."""
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    first = dict(LQ._values(), **FX.BARE)
    first["finding_6"] = "Does not meet. The payment terms: clause 6.2 and Schedule B, B.2 conflict."
    first["clause_6"] = "Clause 6.2; Schedule B, B.2"
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    monkeypatch.delenv("CRISSA_FIX_ROWS_SOURCES", raising=False)
    FX._go(jc, monkeypatch, first=first)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", switch)
    _f, fixes, side, _st = FX._go(jc, monkeypatch, first=first, answers=[answer])
    return fixes, side, FX._rec(jc, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")


def _law(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    monkeypatch.setenv("CRISSA_FILL_REPAIR_SEES", "1")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_REVIEW_CLAUSE_CELL", "1")
    LQ._issues(jc)
    RL._docx(jc / "documents" / "msa.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in NS.MSA))
    return jc


DROPS = {"finding_4": LQ.BAR["finding_4"], "finding_8": LQ.BAR["finding_8"],
         "finding_6": "Does not meet. Clause 6.2: \"payable within thirty (30) days of the invoice date\"; the terms conflict."}   # Schedule B dropped
KEEPS = dict(DROPS, finding_6=LQ.BAR["finding_6"])                                                                                  # both kept


def test_on_a_fix_that_drops_schedule_b_leaves_the_held_row(jc, monkeypatch):
    _law(jc, monkeypatch)
    fixes, side, rec = _round(jc, monkeypatch, DROPS, "1")
    held_6 = "Does not meet. The payment terms: clause 6.2 and Schedule B, B.2 conflict."
    assert FX._vals(rec)["finding_6"] == held_6
    kept = rec["fix_rows"]["kept_for_source"]
    assert [k["field"] for k in kept] == ["finding_6"] and kept[0]["clauses"] == ["b.2"]
    assert "finding_6" not in rec["fix_rows"]["fixed"] and "finding_6" in rec["fix_rows"]["held"]
    assert side["fix_rows"]["kept_for_source"] == kept


def test_on_a_fix_that_keeps_both_is_taken(jc, monkeypatch):
    _law(jc, monkeypatch)
    _fixes, _side, rec = _round(jc, monkeypatch, KEEPS, "1")
    assert FX._vals(rec)["finding_6"] == LQ.BAR["finding_6"]
    assert rec["fix_rows"]["kept_for_source"] == []


def test_off_the_same_fix_is_taken_and_the_record_has_no_such_key(jc, monkeypatch):
    _law(jc, monkeypatch)
    _fixes, _side, rec = _round(jc, monkeypatch, DROPS, "0")
    assert FX._vals(rec)["finding_6"] == DROPS["finding_6"]
    assert "kept_for_source" not in rec["fix_rows"]


# ------------------------------------------------------------------ 3. the quote instruction names the document
def test_the_instruction_names_the_document_only_with_the_switch(jc, monkeypatch):
    LQ._issues(jc)
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    plain = job_chain.fill_rules("issues.xlsx")
    assert job_chain.fill_rules("issues.xlsx", names_doc=False) == plain
    named = job_chain.fill_rules("issues.xlsx", names_doc=True)
    assert named != plain and "with the name of the document that line stands in" in named and len(named) - len(plain) < 140
    assert named.replace(job_chain._CITE_NAMED, job_chain._CITE_PLAIN) == plain
    monkeypatch.delenv("CRISSA_FILL_QUOTE", raising=False)
    assert job_chain.fill_rules("issues.xlsx", names_doc=True) == job_chain.fill_rules("issues.xlsx")      # no quote instruction, nothing to change


def test_only_a_job_with_two_documents_that_have_numbered_clauses_asks_for_the_name():
    assert job_chain.docs_with_clauses(JOB) == 2
    assert job_chain.docs_with_clauses({"docs": [LEASE, {"file": "letter.docx", "clauses": []}]}) == 1


def test_the_fill_ask_is_unchanged_with_one_document_even_with_the_switch(jc, monkeypatch):
    _law(jc, monkeypatch)
    monkeypatch.setenv("CRISSA_FILL_CITE_NAMES_DOC", "1")
    fills, _x, _s, _st = FX._go(jc, monkeypatch)
    assert job_chain._CITE_NAMED not in fills[0][0] and job_chain._CITE_PLAIN in fills[0][0]


# ------------------------------------------------------------------ 2. the checker
LEASE_TXT = ["COMMERCIAL LEASE AGREEMENT", "Dated 1 March 2024",
             "3. Term and Renewal",
             "3.1 This Lease continues for an initial term of three (3) years from the Go-Live Date.",
             "4. Rent", "4.1 Base rent is thirty-seven dollars per square foot a year, payable monthly in advance."]
AMEND_TXT = ["FIRST AMENDMENT TO LEASE", "Dated 1 September 2025",
             "1. Section 3.1 of the Lease is deleted and replaced: the initial term is five (5) years from the Go-Live Date."]


def _lease_record(h, finding, clause="3.1", amend=True):
    d = h / "documents"
    d.mkdir(exist_ok=True)
    RL._docx(d / "lease.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in LEASE_TXT))
    if amend:
        RL._docx(d / "amend.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in AMEND_TXT))
    RL._xlsx(d / "checklist.xlsx", {"Checklist": [["#", "Checklist item", "Firm's standard position", "Where to look"],
                                                  [3, "Term", "A term of at least three years", "Clause 3.1"],
                                                  [4, "Rent", "Rent stated per year", "Clause 4.1"]]})
    RL._xlsx(d / "issues.xlsx", {"Issue list": [NS.HEAD] + [[n, t, s, "{{clause_%d}}" % n, "{{finding_%d}}" % n, "{{note_%d}}" % n]
                                                           for n, t, s in ((3, "Term", "A term of at least three years"), (4, "Rent", "Rent stated per year"))]})
    out = h / "outputs"
    out.mkdir(exist_ok=True)
    fields = [{"name": "clause_3", "value": clause}, {"name": "finding_3", "value": finding}, {"name": "note_3", **NS.BLANK, "value": ""},
              {"name": "clause_4", "value": "4.1"},
              {"name": "finding_4", "value": "Meets. Clause 4.1: \"Base rent is thirty-seven dollars per square foot a year\"."},
              {"name": "note_4", **NS.BLANK, "value": ""}]
    vals = {f["name"]: f["value"] for f in fields}
    draft = out / "issue-list-DRAFT.xlsx"
    RL._xlsx(draft, {"Issue list": [NS.HEAD] + [[n, t, s, vals["clause_%d" % n], vals["finding_%d" % n], vals["note_%d" % n]]
                                                for n, t, s in ((3, "Term", "A term of at least three years"), (4, "Rent", "Rent stated per year"))]})
    reads = [{"kind": "read", "path": str(d / n)} for n in (("lease.docx", "amend.docx") if amend else ("lease.docx",))] + [{"kind": "read", "path": str(d / "checklist.xlsx")}]
    rec = {"template": "issues.xlsx", "template_path": str(d / "issues.xlsx"), "output": draft.name, "status": "DRAFT", "reviews": 0,
           "fields": fields, "reads": reads, "calcs": [], "marks": {"on": True, "notes": []}}
    return rec, draft


OLD_ONLY = "Meets. Clause 3.1: \"continues for an initial term of three (3) years from the Go-Live Date\"."
NEW_QUOTE = "Meets. Clause 3.1 as replaced: \"the initial term is five (5) years from the Go-Live Date\"."


def _kinds(res):
    return sorted((w["kind"], w["field"]) for w in res.get("why") or [] if w.get("kind") == review_call.IN_FORCE_KIND)


def _clean(monkeypatch):
    for k in ("CRISSA_REVIEW_SILENT_PROOF", "CRISSA_REVIEW_CLAUSE_CELL"):
        monkeypatch.setenv(k, "0")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    monkeypatch.setenv("CRISSA_FILL_IN_FORCE_SHOWN", "0")       # S42: these tests are of the reading before that switch (it now ships 1; its own tests set it)


def test_doc_dates_read_the_first_date_each_document_writes(home):
    rec, draft = _lease_record(home, OLD_ONLY)
    units = []
    for r in rec["reads"][:2]:
        units += review_call.units_of(Path(r["path"]))
    assert review_call.doc_dates(units) == {"lease.docx": (2024, 3, 1), "amend.docx": (2025, 9, 1)}


def test_report_names_the_row_that_quotes_only_the_replaced_lease_and_holds_nothing(home, monkeypatch):
    _clean(monkeypatch)
    monkeypatch.delenv("CRISSA_REVIEW_QUOTE_IN_FORCE", raising=False)
    rec, draft = _lease_record(home, OLD_ONLY)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert res["flags"] == [], res["flags"]
    assert res["quote_in_force_would"] == ["finding_3"]
    r = res["quote_in_force_reasons"][0]
    assert (r["clause"], r["file"], r["later"]) == ("3.1", "lease.docx", "amend.docx")
    assert any("in force" in n for n in res["notes"])


def test_armed_the_row_is_held_with_a_plain_reason_and_a_fix_line(home, monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_IN_FORCE", "1")
    rec, draft = _lease_record(home, OLD_ONLY)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert _kinds(res) == [(review_call.IN_FORCE_KIND, "finding_3")], res["flags"]
    f = next(x for x in res["flags"] if "finding_3" in x)
    assert "lease.docx" in f and "amend.docx" in f and "3.1" in f
    assert any("amend.docx" in x and "3.1" in x for x in res["fixes"])


def test_a_row_that_quotes_the_amendment_is_not_named(home, monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_IN_FORCE", "1")
    rec, draft = _lease_record(home, NEW_QUOTE)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert _kinds(res) == [], res["flags"]


def test_a_clause_no_later_document_names_is_not_named(home, monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_IN_FORCE", "1")
    rec, draft = _lease_record(home, OLD_ONLY)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert [f for _k, f in _kinds(res)] == ["finding_3"]          # row 2 (rent, clause 4.1, which the amendment does not name) is not in it


def test_with_one_document_nothing_is_named(home, monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_IN_FORCE", "1")
    rec, draft = _lease_record(home, OLD_ONLY, amend=False)
    assert _kinds(review_call.check(rec, draft, roots=[home / "documents", home])) == []


def test_off_the_check_is_not_made_and_the_record_has_no_key(home, monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_IN_FORCE", "0")
    rec, draft = _lease_record(home, OLD_ONLY)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert res["quote_in_force_would"] == [] and res["flags"] == []


def test_it_runs_alone_with_the_quotation_check_off(home, monkeypatch):
    _clean(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "0")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_IN_FORCE", "report")
    rec, draft = _lease_record(home, OLD_ONLY)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert res["quote_in_force_would"] == ["finding_3"] and res["quote_would"] == []


def test_in_force_hit_needs_every_proof_to_be_superseded():
    spans = {"a.docx": [], "b.docx": [{"label": "1", "place": "x", "text": "1. Section 3.1 is replaced."}]}
    dates = {"a.docx": (2024, 1, 1), "b.docx": (2025, 1, 1)}
    assert review_call.in_force_hit([("a.docx", "3.1")], dates, spans)["later"] == "b.docx"
    assert review_call.in_force_hit([("a.docx", "3.1"), ("b.docx", "")], dates, spans) is None       # one proof from the later document
    assert review_call.in_force_hit([("a.docx", "4.1")], dates, spans) is None                          # the later document does not name 4.1
    assert review_call.in_force_hit([("a.docx", "")], dates, spans) is None                             # no clause was cited for it
    assert review_call.in_force_hit([("a.docx", "3.1")], {"a.docx": (2024, 1, 1)}, spans) is None       # no later document


def test_a_bare_figure_in_the_held_words_is_not_a_cited_clause(monkeypatch):
    """The stored lease fix ask (r31n-lease-2, row 5) pulled the intake note's clauses 1 and 3 in for 'Lease Year 1' and 'a 3 percent rise'."""
    assert job_chain._cited_labels("Lease Year 1 pays $37.00; a 3 percent rise; Clause 4.1 and First Amendment 4.2 and B.2") == ["4.1", "4.2", "b.2"]
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "1")
    d = {"docs": [LEASE, AMEND]}
    out = job_chain._row_clause_lines(d, {"finding_5": "Lease Year 2 pays more: 3 percent."}, "finding_5", {"says": "figure not traced"})
    assert out == ""
