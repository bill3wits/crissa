"""12-26 (build 31 wave 11, S58). A CITED CLAUSE IS LOOKED UP WITH ITS DOCUMENT, NOT BY THE BARE NUMBER (the first document no longer wins).
The stored fxl rehearsals (invented lease): the row-fix ask showed, under the renewal row, 'Clause 5 reads (the lease): 5. Operating Expenses'
for a row that cited clause 5 of the First Amendment, and the checker read the rent-charged row's '4.2 (First Amendment)' as the lease's 4.2.
ONE new switch CRISSA_CLAUSE_WITH_DOCUMENT (0 | report | 1; code default and shipped value report): report = every ask and every reason is as at
0 to the character and the records carry what WOULD differ; 1 = the document the row's own words name (matched by the kit's existing
document matcher: a file name, or a word of a title no other document's title holds) is the document the clause is taken from.
Invented text only; no brain, no port."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_fix_sources_20261224 as FS  # noqa: E402
import test_in_force_shown_20261225 as IFS  # noqa: E402
import test_later_effect_20261225 as LE  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain, review_call  # noqa: E402

SW = "CRISSA_CLAUSE_WITH_DOCUMENT"
FL = "CRISSA_REVIEW_FIX_LINE_IN_FORCE"

LEASE = {"file": "lease.docx", "head": ["OFFICE LEASE", "Dated 1 March 2024"],
         "clauses": [{"label": "3.3", "text": "3.3 Renewal option: the Tenant may renew on notice given not earlier than twelve (12) months and not later than nine (9) months before the term ends."},
                     {"label": "5", "text": "5. Operating Expenses are shared between the parties in proportion to their floor areas, and are billed each quarter."},
                     {"label": "4.2", "text": "4.2 Rent Commencement Date. Rent commences on the Go-Live Date and is payable monthly in advance."}]}
AMEND = {"file": "amend.docx", "head": ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 1 September 2025"],
         "clauses": [{"label": "5", "text": "5. Section 3.3 of the Lease is deleted and replaced: notice is given not earlier than eighteen (18) months and not later than twelve (12) months before the term ends."},
                     {"label": "4.2", "text": "4.2 Base Rent for the Extension Term is forty-one dollars per square foot a year, payable monthly in advance."},
                     {"label": "4.3", "text": "4.3 Section 4.2 of the Lease (Rent Commencement Date) does not apply to the Extension Term."}]}
JOB = {"docs": [LEASE, AMEND]}
HELD = {"clause_2": "Clause 5 (First Amendment)", "finding_2": "Does not meet. The renewal window is set by clause 5 of the First Amendment."}


def _lines(monkeypatch, mode, held=HELD, reason=None, job=JOB, field="finding_2"):
    if mode is None:
        monkeypatch.delenv(SW, raising=False)
    else:
        monkeypatch.setenv(SW, mode)
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "0")
    return job_chain._row_clause_lines(json.loads(json.dumps(job)), held, field, reason or {"kind": "NO QUOTE", "says": "the row carries no exact words of clause 5 of amend.docx (line 32)", "where": "amend.docx, line 32"})


def _heads(text):
    return [ln.split(": ", 1)[0] for ln in text.split("\n") if ln]


# ------------------------------------------------------------------ the switch
def test_the_switch_ships_report_and_reads_its_three_values():
    from crissa_bridge import clause_doc
    assert clause_doc.mode({}) == "report"
    assert clause_doc.mode({SW: "1"}) == "1" and clause_doc.mode({SW: "on"}) == "1"
    assert clause_doc.mode({SW: "0"}) == "0" and clause_doc.mode({SW: "off"}) == "0"
    assert clause_doc.mode({SW: "zzz"}) == "report"
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"][SW] == "1" and len(cfg["why"][SW]) > 200          # armed 12-28 (round sp6)


# ------------------------------------------------------------------ (a) the fix ask's per-row clause lines
def test_today_the_first_document_wins_the_lease_clause_five_stands_under_a_row_that_cites_the_amendments(monkeypatch):
    out = _lines(monkeypatch, "0")
    assert _heads(out) == ["  Clause 5 reads (lease.docx)"], out            # the base: the wrong clause's words
    assert "Operating Expenses" in out and "deleted and replaced" not in out


def test_at_report_and_at_zero_the_lines_are_the_lines_of_today_to_the_character(monkeypatch):
    z = _lines(monkeypatch, "0")
    assert _lines(monkeypatch, "report") == z
    assert _lines(monkeypatch, None) == z


def test_armed_the_clause_the_reason_names_with_its_document_is_that_documents_clause(monkeypatch):
    out = _lines(monkeypatch, "1")
    assert _heads(out) == ["  Clause 5 reads (amend.docx)"], out
    assert "deleted and replaced" in out and "Operating Expenses" not in out


def test_armed_the_document_the_clause_cell_names_by_a_word_of_its_title_is_the_document(monkeypatch):
    out = _lines(monkeypatch, "1", reason={"kind": "NO QUOTE", "says": "the row carries no exact words of the documents", "where": "lease.docx"})
    assert _heads(out) == ["  Clause 5 reads (amend.docx)"], out            # '5 (First Amendment)': 'First' and 'Amendment' are in no other title


def test_armed_the_document_the_held_value_names_beside_the_clause_is_the_document(monkeypatch):
    held = {"clause_2": "5", "finding_2": "Does not meet. Clause 5 of the First Amendment replaces clause 3.3 of the Lease."}
    out = _lines(monkeypatch, "1", held=held, reason={"kind": "NO QUOTE", "says": "no words", "where": ""})
    assert "  Clause 5 reads (amend.docx)" in _heads(out) and "  Clause 3.3 reads (lease.docx)" in _heads(out), out


def test_armed_a_reason_that_names_two_clauses_each_with_its_file_shows_each_from_its_own_file(monkeypatch):
    reason = {"kind": "NO QUOTE", "where": "amend.docx, line 32; the earlier text: lease.docx, line 45",
              "says": "the row carries no exact words of clause 5 of amend.docx (line 32), the later text that sets this subject; clause 3.3 of lease.docx (line 45) is the earlier text"}
    held = {"clause_2": "3.3", "finding_2": "Meets."}
    out = _lines(monkeypatch, "1", held=held, reason=reason)
    assert _heads(out) == ["  Clause 5 reads (amend.docx)", "  Clause 3.3 reads (lease.docx)"], out
    assert "Operating Expenses" not in out


def test_armed_no_document_named_the_lines_are_the_lines_of_today(monkeypatch):
    held = {"clause_2": "5", "finding_2": "Does not meet."}
    reason = {"kind": "NO QUOTE", "says": "the row carries no exact words of clause 5", "where": ""}
    assert _lines(monkeypatch, "1", held=held, reason=reason) == _lines(monkeypatch, "0", held=held, reason=reason)


def test_armed_a_document_named_that_has_no_such_clause_is_today(monkeypatch):
    held = {"clause_2": "3.3 (First Amendment)", "finding_2": "Meets."}
    reason = {"kind": "NO QUOTE", "says": "no words", "where": ""}
    assert _lines(monkeypatch, "1", held=held, reason=reason) == _lines(monkeypatch, "0", held=held, reason=reason)


def test_armed_two_documents_named_beside_one_number_name_no_document(monkeypatch):
    held = {"clause_2": "5", "finding_2": "Does not meet. Clause 5 of lease.docx or amend.docx decides it."}
    reason = {"kind": "NO QUOTE", "says": "no words", "where": ""}
    assert _lines(monkeypatch, "1", held=held, reason=reason) == _lines(monkeypatch, "0", held=held, reason=reason)


def test_the_record_of_the_job_says_what_would_differ_at_report_and_at_one_and_nothing_at_zero(monkeypatch):
    for mode, kept in (("report", True), ("1", True), ("0", False)):
        monkeypatch.setenv(SW, mode)
        monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "0")
        d = json.loads(json.dumps(JOB))
        job_chain._row_clause_lines(d, HELD, "finding_2", {"kind": "NO QUOTE", "says": "no exact words of clause 5 of amend.docx", "where": ""})
        assert ("clause_with_document" in d) is kept, mode
        if kept:
            e = d["clause_with_document"]["finding_2"]
            assert e["today"] == ["5 | lease.docx"] and e["with_document"] == ["5 | amend.docx"], e
            assert e["documents"] == {"5": "amend.docx"}


def test_the_record_says_no_document_named_where_none_is(monkeypatch):
    monkeypatch.setenv(SW, "report")
    d = json.loads(json.dumps(JOB))
    job_chain._row_clause_lines(d, {"clause_2": "5", "finding_2": "x"}, "finding_2", {"says": "no words of clause 5", "where": ""})
    assert d["clause_with_document"]["finding_2"]["documents"] == {"5": "no document named"}


def test_armed_a_reason_that_carries_a_later_clause_shows_that_clause_own_words_first(monkeypatch):
    held = {"clause_2": "3.3", "finding_2": "Meets. Clause 3.3 renews."}
    reason = {"kind": "QUOTE NOT IN FORCE", "says": "the only quotation is from lease.docx", "where": "lease.docx", "later": "amend.docx", "later_clause": "5"}
    out = _lines(monkeypatch, "1", held=held, reason=reason)
    assert _heads(out)[0] == "  Clause 5 reads (amend.docx)", out and "  Clause 3.3 reads (lease.docx)" in _heads(out)
    assert _lines(monkeypatch, "0", held=held, reason=reason) == "  Clause 3.3 reads (lease.docx): " + LEASE["clauses"][0]["text"][:500]


def test_the_document_matcher_is_the_one_the_kit_has_and_gives_the_same_answers_as_before():
    assert job_chain.docs_named(JOB, "the First Amendment sets rent") == {"amend.docx"}
    assert job_chain.docs_named(JOB, "see amend.docx") == {"amend.docx"}
    assert job_chain.docs_named(JOB, "the Lease sets rent") == set()
    titles = {"lease.docx": "OFFICE LEASE", "amend.docx": "FIRST AMENDMENT TO OFFICE LEASE"}
    assert job_chain.docs_named_by_titles(titles, "the First Amendment sets rent") == {"amend.docx"}


# ------------------------------------------------------------------ (b) the checker's resolve
LEASE_TXT = ["OFFICE LEASE", "Dated 1 March 2024",
             "3. Term and Renewal",
             "3.1 This Lease continues for an initial term of three (3) years from the Go-Live Date.",
             "4. Rent", "4.1 Base rent is thirty-seven dollars per square foot a year, payable monthly in advance.",
             "4.2 Rent Commencement Date. Rent commences on the Go-Live Date."]
AMEND_TXT = ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 1 September 2025",
             "A. Landlord and Tenant are the parties to an Office Lease dated 1 March 2024 (the \"Lease\").",
             "4. Rent",
             "4.2 Base Rent for the Extension Term is forty-one dollars per square foot a year, payable monthly in advance.",
             "4.3 Section 4.2 of the Lease (Rent Commencement Date) does not apply to the Extension Term."]
NO_WORDS = "Meets. The base rent for the Extension Term is as stated."
JUDGED = [LE._j("amend.docx", "4.3", "sets", names=("4.2",))]


def _rec(home, monkeypatch, mode, fl="1", clause="4.2 (First Amendment)"):
    IFS._prep(monkeypatch, "1", "report")
    monkeypatch.setenv(LE.LE, "1")
    monkeypatch.setenv(FL, fl)
    if mode is None:
        monkeypatch.delenv(SW, raising=False)
    else:
        monkeypatch.setenv(SW, mode)
    monkeypatch.setattr(FS, "LEASE_TXT", LEASE_TXT)
    monkeypatch.setattr(FS, "AMEND_TXT", AMEND_TXT)
    rec, draft = FS._lease_record(home, NO_WORDS, clause=clause)
    rec["later_effect"] = JUDGED
    return rec, draft


def _check(home, monkeypatch, mode, **kw):
    rec, draft = _rec(home, monkeypatch, mode, **kw)
    return review_call.check(rec, draft, roots=[home / "documents", home])


def _bare(res):
    """The result without the records of this switch (the would-differ entry; the later clauses a reason carries at 1)."""
    out = {k: v for k, v in res.items() if k != "clause_with_document_would"}
    out["why"] = [{k: v for k, v in w.items() if k != "later_clauses"} for w in out["why"]]
    return json.dumps(out, sort_keys=True, default=str)


def _why(res):
    return next(w for w in res["why"] if w["field"] == "finding_3")


def test_today_the_rent_row_that_cites_the_amendments_4_2_is_resolved_to_the_leases_and_the_line_calls_4_3_the_later_text(home, monkeypatch):
    res = _check(home, monkeypatch, "0")
    why = _why(res)
    assert why["kind"] == "NO QUOTE" and why["where"].startswith("amend.docx, ") and "the earlier text: lease.docx" in why["where"], why     # the base: clause 4.2 is the lease's
    assert "clause 4.2 of lease.docx" in why["says"] and "is the earlier text" in why["says"], why


def test_at_report_every_reason_and_fix_line_is_as_at_zero_to_the_character_and_the_record_says_what_would_differ(home, monkeypatch):
    z = _check(home, monkeypatch, "0")
    r = _check(home, monkeypatch, "report")
    strip = lambda res: json.dumps({k: v for k, v in res.items() if k != "clause_with_document_would"}, sort_keys=True, default=str)  # noqa: E731
    assert strip(z) == strip(r)
    assert "clause_with_document_would" not in z
    w = r["clause_with_document_would"]
    assert [x["field"] for x in w] == ["finding_3"]
    assert w[0]["document_named"] == "amend.docx" and w[0]["today"]["file"] == "lease.docx" and w[0]["with_document"]["file"] == "amend.docx", w
    assert w[0]["pairs_today"] and w[0]["pairs_with_document"] == []


def test_armed_the_clause_cell_that_names_the_amendment_is_resolved_in_the_amendment_and_no_later_text_is_claimed(home, monkeypatch):
    res = _check(home, monkeypatch, "1")
    why = _why(res)
    assert why["kind"] == "NO QUOTE", why
    assert why["where"].startswith("amend.docx, line") and "lease.docx" not in why["where"], why
    assert "later text" not in why["says"] + why["where"] and "4.3" not in why["says"] + why["where"], why
    assert "clause 4.2" in why["says"], why
    fix = next(x for x in res["fixes"] if x.startswith("finding_3"))
    assert "4.3" not in fix and "later text" not in fix and "lease.docx" not in fix, fix


def test_armed_a_row_that_cites_the_leases_own_4_2_keeps_the_pair_and_the_wording(home, monkeypatch):
    on = _check(home, monkeypatch, "1", clause="4.2")                 # no document named: today's resolve (the lease, first)
    off = _check(home, monkeypatch, "0", clause="4.2")
    assert _bare(on) == _bare(off)


def test_armed_a_row_that_names_the_lease_by_its_file_and_cites_the_lease_clause_keeps_the_pair(home, monkeypatch):
    on = _check(home, monkeypatch, "1", clause="4.2 (lease.docx)")
    off = _check(home, monkeypatch, "0", clause="4.2 (lease.docx)")
    assert _bare(on) == _bare(off)
    assert "clause 4.3 of amend.docx" in next(x for x in on["fixes"] if x.startswith("finding_3"))


def test_the_review_record_carries_the_would_differ_entry_at_report_and_at_one_and_none_at_zero(home, monkeypatch):
    for mode, kept in (("report", True), ("1", True), ("0", False)):
        rec, draft = _rec(home, monkeypatch, mode)
        review_call.record_path(draft).write_text(json.dumps(rec), encoding="utf-8")
        review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
        saved = json.loads(review_call.record_path(draft).read_text())
        assert ("clause_with_document_would" in saved) is kept, mode
        if kept:
            assert saved["clause_with_document_would"][0]["field"] == "finding_3"


def test_the_fix_line_in_force_docstring_names_the_later_text_that_sets_not_a_change():
    doc = review_call.fix_line_in_force_mode.__doc__
    assert "changes" not in doc and "later text that sets" in doc


# ------------------------------------------------------------------ the words next to a number
def test_the_document_beside_a_number_is_read_inside_its_own_sentence_and_part():
    from crissa_bridge import clause_doc
    titles = {"lease.docx": "OFFICE LEASE", "amend.docx": "FIRST AMENDMENT TO OFFICE LEASE"}
    have = lambda lab: {"lease.docx", "amend.docx"}                         # noqa: E731
    f = "Section 4.1 of the Lease set Base Rent in a table. The First Amendment clause 4.2 replaced the table for the Extension Term."
    assert clause_doc.document_for_label(f, "4.1", titles, have("4.1")) is None             # 'The First Amendment' belongs to the next sentence's number
    assert clause_doc.document_for_label(f, "4.2", titles, have("4.2")) == "amend.docx"
    assert clause_doc.document_for_label("Office Lease, Clause 3.1; First Amendment to Office Lease, Clause 2", "2", titles, have("2")) == "amend.docx"
    assert clause_doc.document_for_label("First Amendment, Clause 2", "2", titles, have("2")) == "amend.docx"      # a name before the number, nothing earlier in its part
    assert clause_doc.document_for_label("Clause 5 of the First Amendment replaces clause 3.3", "3.3", titles, have("3.3")) is None  # the words between two numbers belong to the first
    assert clause_doc.document_for_label('Clause 5: "the First Amendment" says', "5", titles, have("5")) is None                  # words inside quotation marks are the document's
    assert clause_doc.document_for_label("4.2 (First Amendment)", "4.2", titles, {"lease.docx"}) is None                       # that document has no such clause


def test_the_label_finder_is_the_one_clause_labels_reads():
    from crissa_bridge import clause_doc
    for v in ("Clause 6.2 and Schedule B clause B.2", "Dated 14 December 2026, clause 3.1", "$2,000,000 and 99.9%", "4.2 (First Amendment)"):
        assert [m[0] for m in clause_doc.label_matches(v)] == review_call.clause_labels(v), v


def test_the_clause_cell_trace_finds_a_cell_that_names_a_document_in_that_document_only_when_armed(home, monkeypatch):
    out = {}
    for mode in ("0", "report", "1"):
        rec, draft = _rec(home, monkeypatch, mode)
        units, _n = review_call.source_units(list(rec["reads"]), [home / "documents", home], template_path=str(rec["template_path"]))
        out[mode] = review_call.clause_cell_trace(rec, units, [home / "documents", home])["clause_3"]["found"]["4.2"]
    assert out["0"][0] == "lease.docx" and out["report"] == out["0"]
    assert out["1"][0] == "amend.docx" and out["1"] != out["0"]


# ------------------------------------------------------------------ MEND 2: one reader of "is this number a citation"; figures are not labels at 1
def test_one_reader_of_a_citation_the_two_cannot_drift(monkeypatch):
    import re
    from crissa_bridge import clause_doc
    assert not hasattr(clause_doc, "_CLAUSE_WORD")                                   # no second pattern in clause_doc
    v = "Does not meet. Section 5 of the First Amendment, twelve (12) months, clause B.2 and 4.2"
    assert job_chain._cited_labels(v) == clause_doc.cited_labels(v) == ["5", "b.2", "4.2"]
    start = v.index("5 of")
    assert clause_doc.is_citation(v, start, "5") and not clause_doc.is_citation(v, v.index("12"), "12")
    monkeypatch.setattr(review_call, "_Q_CLAUSE_WORD", re.compile(r"\b(?:articles?)\s+([A-Za-z]?\.?\d+(?:\.\d+)*)", re.I))      # both answer through the same object
    assert job_chain._cited_labels(v) == clause_doc.cited_labels(v) == ["b.2", "4.2"]
    assert not clause_doc.is_citation(v, start, "5")


FIG_LEASE = {"file": "lease.docx", "head": ["OFFICE LEASE", "Dated 1 March 2024"],
             "clauses": [{"label": lb, "text": "%s. Article %s of the lease sets out its own terms in full and in order." % (lb, lb)} for lb in ("3.3", "5", "9", "12", "18")]}
FIG_JOB = {"docs": [FIG_LEASE, AMEND]}
FIG_HELD = {"clause_2": "5 (First Amendment)",
            "finding_2": "Does not meet. The window is not later than nine (9) months, replaced by twelve (12) months and eighteen (18) months in clause 5 of the First Amendment."}
FIG_REASON = {"kind": "NO QUOTE", "says": "the row carries no exact words of clause 5", "where": ""}


def test_armed_a_figure_in_running_words_is_no_clause_label_and_shows_no_article(monkeypatch):
    z = _lines(monkeypatch, "0", held=FIG_HELD, reason=FIG_REASON, job=FIG_JOB)
    assert {"9", "12", "18"} <= {h.split()[1] for h in _heads(z)}, z                # today: the lease's articles 9, 12 and 18 stand under the row
    out = _lines(monkeypatch, "1", held=FIG_HELD, reason=FIG_REASON, job=FIG_JOB)
    assert _heads(out) == ["  Clause 5 reads (amend.docx)"], out
    assert _lines(monkeypatch, "report", held=FIG_HELD, reason=FIG_REASON, job=FIG_JOB) == z


def test_the_record_names_the_labels_it_would_drop_as_figures_at_report_and_at_one(monkeypatch):
    for mode in ("report", "1"):
        monkeypatch.setenv(SW, mode)
        monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "0")
        d = json.loads(json.dumps(FIG_JOB))
        job_chain._row_clause_lines(d, FIG_HELD, "finding_2", FIG_REASON)
        assert d["clause_with_document"]["finding_2"]["dropped_as_figures"] == ["9", "12", "18"], mode
