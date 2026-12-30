"""12-25 (build 31 wave 11, S18 quote-proof-holes). Invented text only; no brain, no outside call.
(i)  the quotation proof must never skip itself in silence: a list whose clause cells are long ('First Amendment to Office Lease, Clause 3.1;
     ...') had no clause column found (the bare-reference count read only cells of 60 characters or less), `quote_seen` stayed empty, and
     the list could be stamped CHECKED with no quotation proof run. (1) the long cell is read by what it lists; (2) a proof that cannot
     run holds the list with a true reason (CRISSA_REVIEW_QUOTE_MUST_RUN, code default 0).
(ii) the reader's own markup ('| --- |' rule lines, [Header] / [Footer] markers) is no word of a document, on the PROOF side only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_nda_holds_20261225 as NH  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import review_call  # noqa: E402

MUST = "CRISSA_REVIEW_QUOTE_MUST_RUN"
DOC = "Mutual Non-Disclosure Agreement dated the Effective Date between the two parties"
LONG = {1: DOC + ", Clause 1 (the parties and the Effective Date)", 2: DOC + ", Clause 1.2; Side letter, Clause 2",
        4: DOC + ", Clause 1.3; Side letter, Clause 3"}                  # rows 1, 2, 4: over 60 characters; rows 6 and 14 stay short


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in (MUST, NH.RUN, NH.SAYS, NH.STRUCK, "CRISSA_REVIEW_QUOTE_PROOF", "CRISSA_REVIEW_SILENT_PROOF"):
        monkeypatch.delenv(k, raising=False)


def _units(h, rec):
    d = h / "documents"
    units, _n = review_call.source_units(rec["reads"], [d, h], template_path=rec["template_path"])
    return units, [d, h]


# ------------------------------------------------------------------ (i) (1) a long clause cell is read by what it lists
def test_a_long_cell_that_lists_documents_and_clauses_names_its_clauses():
    v = "Office Lease, Clause 3.1; First Amendment to Office Lease, Clause 2; Office Lease, Clause 1.7"
    assert len(v) > review_call.SILENT_REF_MAX
    assert review_call.cell_refs(v) == ["3.1", "2", "1.7"]
    assert review_call.cell_refs("Lease Document Name, Clauses 3.1, 3.2 and 3.3; Amendment, Section 4") == ["3.1", "3.2", "3.3", "4"]


def test_a_long_cell_of_words_or_a_finding_names_no_clause():
    assert review_call.cell_refs("Clause 6.2 does not apply to the agreement as drafted in this long form of words") == ["6.2"]   # begins with its number: as before
    assert review_call.cell_refs("The agreement says nothing about this point, see the definitions and the schedule for the other matters") == []
    assert review_call.cell_refs('Office Lease, Clause 19.2 states: "19.2 If Tenant stays in the Premises after the Expiration Date"; more') == []
    assert review_call.cell_refs("Office Lease for the term of 5 years, with an option to renew for 5 more years; see the schedule too") == []


def test_the_clause_column_is_found_when_its_cells_are_long(home):
    rec, _d = NH._record(home, cells=LONG)
    units, roots = _units(home, rec)
    found = review_call._clause_column(rec, units, roots)
    assert found is not None
    assert found[0] == ("Issue list", "D")                                             # the template's own clause column (the shortest cells), not the findings
    seen: dict = {}
    review_call.quote_proof(rec, units, roots, seen=seen)
    assert seen.get("rows", 0) >= 4, seen                                              # the proof RAN: it judged the rows


def test_the_findings_column_is_never_taken_for_the_clause_column(home):
    rec, _d = NH._record(home, cells=LONG)
    units, roots = _units(home, rec)
    assert review_call._clause_column(rec, units, roots)[0] != ("Issue list", "E")


# ------------------------------------------------------------------ (i) (2) a proof that cannot run holds the list, with a true reason
def _unreadable(home):
    """Long clause cells that name no clause in a way that can be read, beside two short ones: the column cannot be found."""
    cells = {1: "The parties and the effective date as the agreement is worded in its opening lines and its first section",
             2: "The mutual definitions as the agreement is worded in its definitions section, read with the other sections of it",
             4: "The representatives as the agreement is worded in its definitions section, read with the other sections of it",
             6: "6.2", 14: "11.1"}
    plain = "The agreement covers this in its own words and meets the standard of the firm on the point."
    return NH._record(home, cells=cells, f1=plain, f2=plain, f4=plain, f6=plain, f14=plain)


def test_a_list_whose_column_cannot_be_found_is_said_not_passed_in_silence(home, monkeypatch):
    rec, draft = _unreadable(home)
    units, roots = _units(home, rec)
    assert review_call._clause_column(rec, units, roots) is None
    assert review_call.quote_not_run(rec, units, roots)["kind"] == "QUOTATION PROOF NOT RUN"
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    off = review_call.check(rec, draft, roots=roots)                                   # code default 0: nothing new
    assert not [f for f in off["flags"] if f.startswith("QUOTATION PROOF NOT RUN")] and not off.get("quote_not_run_would")
    monkeypatch.setenv(MUST, "report")
    rep = review_call.check(rec, draft, roots=roots)
    assert rep["flags"] == off["flags"]                                               # report: nothing held
    assert rep["quote_not_run_would"] == ["the list"]
    assert rep["quote_not_run_reasons"][0]["proof"] == "quotation proof" and "clause references" in rep["quote_not_run_reasons"][0]["why"]
    monkeypatch.setenv(MUST, "1")
    on = review_call.check(rec, draft, roots=roots)
    held = [f for f in on["flags"] if f.startswith("QUOTATION PROOF NOT RUN")]
    assert held and "the quotations could not be checked" in held[0]
    assert any("short reference" in x for x in on["fixes"])


def test_a_list_whose_column_is_found_is_not_held_by_it(home, monkeypatch):
    monkeypatch.setenv(MUST, "1")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    rec, draft = NH._record(home, cells=LONG)
    units, roots = _units(home, rec)
    res = review_call.check(rec, draft, roots=roots)
    assert not [f for f in res["flags"] if f.startswith("QUOTATION PROOF NOT RUN")]
    rec, draft = NH._record(home)
    units, roots = _units(home, rec)
    assert not [f for f in review_call.check(rec, draft, roots=roots)["flags"] if f.startswith("QUOTATION PROOF NOT RUN")]


def test_a_proof_that_broke_is_held_too(home, monkeypatch):
    monkeypatch.setenv(MUST, "1")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    rec, draft = NH._record(home)
    units, roots = _units(home, rec)

    def boom(*a, **k):
        raise ValueError("stand-in")
    monkeypatch.setattr(review_call, "quote_proof", boom)
    res = review_call.check(rec, draft, roots=roots)
    held = [f for f in res["flags"] if f.startswith("QUOTATION PROOF NOT RUN")]
    assert held and "ValueError" in held[0]


def test_a_form_whose_cells_cite_no_clause_owes_no_quotation_proof(home):
    plain = "The agreement covers this in its own words and meets the standard of the firm on the point."
    rec, draft = NH._record(home, cells={1: "the parties", 2: "definitions", 4: "who may receive", 6: "the term", 14: "notices"},
                            f1=plain, f2=plain, f4=plain, f6=plain, f14=plain)
    RL._docx(home / "documents" / "nda.docx", "<w:p><w:r><w:t>Just a letter with no numbered clause at all.</w:t></w:r></w:p>")
    units, roots = _units(home, rec)
    assert review_call.quote_not_run(rec, units, roots) is None


def test_clause_cells_with_no_numbered_clause_to_look_them_up_in_are_said(home, monkeypatch):
    """The 15 stored lists whose sources were not read again (a talk-written list): the proof cannot run, and that is said."""
    rec, draft = NH._record(home)
    RL._docx(home / "documents" / "nda.docx", "<w:p><w:r><w:t>Just a letter with no numbered clause at all.</w:t></w:r></w:p>")
    units, roots = _units(home, rec)
    got = review_call.quote_not_run(rec, units, roots)
    assert got and "no document read has numbered clauses" in got["why"]


def test_the_record_carries_the_report(home, monkeypatch):
    monkeypatch.setenv(MUST, "report")
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "report")
    rec, draft = _unreadable(home)
    review_call._save_record(draft, rec)
    res = RL._bridge("review_deliverable", {"deliverable": draft.name})
    saved = json.loads(review_call.record_path(draft).read_text())
    assert saved["quote_not_run_would"] == ["the list"] and saved["quote_not_run_reasons"][0]["proof"] == "quotation proof"
    monkeypatch.setenv(MUST, "0")
    RL._bridge("review_deliverable", {"deliverable": draft.name})
    assert "quote_not_run_would" not in json.loads(review_call.record_path(draft).read_text())


# ------------------------------------------------------------------ (ii) the reader's markup is no document word
FOOT = "[Footer] 100 % INVENTED: demonstration material"
RULE = "| Item | Rent |\n| --- | --- |\n| Year 1 | 5 |"


def _with_markup(home, finding):
    rec, _d = NH._record(home, f2=finding)
    d = home / "documents"
    units, roots = _units(home, rec)
    for u in units:                                                                    # as local_docs writes a table and a footer
        if u["file"] == "nda.docx":
            u["text"] += "\n1.2 The table: " + "\n" + RULE + "\n" + FOOT
            break
    return rec, units, roots


def test_a_quotation_that_leans_on_the_footer_marker_word_finds_no_run(home):
    """The marker word is the reader's: the ordinary MISQUOTE, with the ordinary sentence (no new text)."""
    f = 'Clause 1.2: "[Footer] 100 % INVENTED: demonstration material" is the footer.'
    rec, units, roots = _with_markup(home, f)
    hits = [h for h in review_call.quote_proof(rec, units, roots, seen={}) if h["field"] == "finding_2"]
    assert hits and hits[0]["kind"] == "MISQUOTE" and "markup" not in hits[0]["message"] + hits[0]["fix"]
    assert "no document read has those words in a row" in hits[0]["message"]


def test_a_table_rule_line_alone_changes_nothing(home):
    """The rule line holds no word the proof ever saw: a quotation that carries one is the document's own words, as before."""
    f = 'Clause 1.2: "Item | Rent | --- | --- | Year 1 | 5" is the table.'
    rec, units, roots = _with_markup(home, f)
    hits = [h for h in review_call.quote_proof(rec, units, roots, seen={}) if h["field"] == "finding_2"]
    assert not [h for h in hits if h["kind"] == "MISQUOTE"], hits


def test_the_documents_own_footer_words_stay_a_quotation_without_the_marker(home):
    f = 'The footer of the document reads "100 % INVENTED: demonstration material" at clause 1.2.'
    rec, units, roots = _with_markup(home, f)
    hits = [h for h in review_call.quote_proof(rec, units, roots, seen={}) if h["field"] == "finding_2"]
    assert not [h for h in hits if "markup" in h["message"] or h["kind"] == "MISQUOTE"], hits


def test_the_marker_word_is_no_word_of_the_document_on_the_proof_side():
    t = "11.2 A change is signed.\n[Footer] 100 % INVENTED\n| a | b |\n| --- | --- |\n| 1 | 2 |"
    assert review_call.document_words_only(t) == "11.2 A change is signed.\n 100 % INVENTED\n| a | b |\n| 1 | 2 |"


def test_nothing_the_brain_is_shown_goes_through_the_proof_side_reading(home):
    """clause_spans (the clause blocks of the fill) still carries the reader's lines as before: only the proof's copy is cleaned."""
    rec, units, roots = _with_markup(home, NH.F2_LONG)
    raw = review_call.clause_spans(units)
    assert any("[Footer]" in sp["text"] for sps in raw.values() for sp in sps)
    assert not any("[Footer]" in sp["text"] for sps in review_call._proof_spans(raw).values() for sp in sps)


# ------------------------------------------------------------------ the shipped value
def test_the_switch_ships_report_and_the_code_default_is_off():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert d["env"][MUST] == "report" and MUST in d["why"]
    assert review_call.quote_must_run_mode({}) == "0"
