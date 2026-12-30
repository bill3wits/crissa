"""12-26 (build 31 wave 11, S62). FOUR MENDS OF THE CLAUSE-WITH-DOCUMENT LOOKUP AND THE FIX LINE, from the stored cwd rounds (invented lease).
1. A number that follows the NAME OF ONE OF THE JOB'S OWN DOCUMENTS ('Amendment 7', '(Amendment 3)') is a citation of that document's clause: the ONE
   reader (clause_doc.cited_spans over review_call's two patterns) takes the document's name from the job's own titles, never from a list in code.
2. A stray clause line: the held value's 'The First Amendment (Clause 5) replaces it ... before the Expiration Date' named the memorandum for the
   number 5 because 'Date' (a word only the memorandum's title holds) stands in the words after it; the words before it named the amendment. Two windows
   that name two different documents name none (the lookup is then the row's one other reading of that number).
3. The clause cell is read through the same reader: 'eighteen (18) months' shows no 'Lease 18'.
4. The fix line names a later text only from a pair judged for the clause the row's CLAUSE CELL cites, and names a pair once.
Switches CRISSA_CLAUSE_WITH_DOCUMENT and CRISSA_REVIEW_FIX_LINE_IN_FORCE only; at 0 and at report every ask and every checker result is the base's."""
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
from crissa_bridge import clause_doc, job_chain, review_call  # noqa: E402

SW = "CRISSA_CLAUSE_WITH_DOCUMENT"
FL = "CRISSA_REVIEW_FIX_LINE_IN_FORCE"

LEASE = {"file": "lease.docx", "head": ["OFFICE LEASE", "Dated 1 March 2024"],
         "clauses": [{"label": lb, "text": "%s. %s" % (lb, t)} for lb, t in (
             ("3.3", "Renewal option: the Tenant may renew on notice given not earlier than twelve (12) months and not later than nine (9) months before the term ends."),
             ("3", "Term and renewal."), ("5", "Operating Expenses are shared between the parties in proportion to their floor areas."),
             ("7", "Insurance: the Tenant keeps the Premises insured throughout the term."),
             ("9", "Security Deposit: returned after the term ends."), ("12", "Limitation of liability: each party's liability is capped."),
             ("18", "Default: the Tenant is in default if rent is unpaid."))]}
AMEND = {"file": "amend.docx", "head": ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 1 September 2025"],
         "clauses": [{"label": lb, "text": "%s. %s" % (lb, t)} for lb, t in (
             ("3", "Expansion: the Tenant also leases the Expansion Premises."),
             ("5", "Renewal option. Section 3.3 of the Lease is deleted and replaced: notice is given not earlier than eighteen (18) months and not later than twelve (12) months before the term ends."),
             ("7", "Base Year. For periods on and after 1 August 2026 the Base Year means calendar year 2026."))]}
MEMO = {"file": "memo.pdf", "head": ["COMMENCEMENT DATE MEMORANDUM", "Signed 2 June 2021"],
        "clauses": [{"label": "5", "text": "5. The Target Commencement Date of 1 June 2021 has no further effect."}]}
JOB2 = {"docs": [LEASE, AMEND]}
JOB3 = {"docs": [LEASE, AMEND, MEMO]}
TITLES = {"lease.docx": "OFFICE LEASE", "amend.docx": "FIRST AMENDMENT TO OFFICE LEASE", "memo.pdf": "COMMENCEMENT DATE MEMORANDUM"}


def _lines(monkeypatch, mode, held, reason, job):
    monkeypatch.setenv(SW, mode)
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "0")
    d = json.loads(json.dumps(job))
    out = job_chain._row_clause_lines(d, held, "finding_8", reason)
    return out, d.get("clause_with_document", {}).get("finding_8")


def _heads(text):
    return [ln.split(": ", 1)[0] for ln in text.split("\n") if ln]


REASON = {"kind": "NO QUOTE", "says": "the row carries no exact words of the documents", "where": ""}


# ------------------------------------------------------------------ 1. a document's name before a number is a citation
def test_the_one_reader_takes_a_number_after_a_name_of_the_jobs_own_documents_as_a_citation():
    v = "Lease 4.1 set the rent; Amendment 7 changed it on 15,500 square feet (Amendment 3)."
    assert clause_doc.cited_labels(v) == ["4.1"]                                         # no titles: the reader of before, to the character
    assert clause_doc.cited_labels(v, TITLES) == ["4.1", "7", "3"]
    assert [lb for lb, _s, _e in clause_doc.cited_spans(v, TITLES)] == ["4.1", "7", "3"]
    assert clause_doc.is_citation(v, v.index("7 changed"), "7", TITLES) and not clause_doc.is_citation(v, v.index("7 changed"), "7")


def test_a_number_that_does_not_follow_a_documents_name_is_still_a_figure():
    for v in ("The notice is seven (7) days after the Amendment.", "Notice of 7 days under the First Amendment", "a Lease Year 5 rise of 3 percent",
              "Lease 7 applies", "the Amendment, 7 months later"):
        assert clause_doc.cited_labels(v, TITLES) == [], v                              # 'Lease' is in two titles: it names neither; 'Year' is no title's word


def test_the_name_comes_from_the_jobs_titles_not_from_a_list_in_code():
    other = {"a.docx": "SERVICES SCHEDULE", "b.docx": "MASTER FRAMEWORK AGREEMENT"}
    assert clause_doc.cited_labels("Schedule 4 sets the fee; Agreement 9 governs", other) == ["4", "9"]
    assert clause_doc.cited_labels("Amendment 7 governs", other) == []


def test_armed_amendment_7_shows_the_amendments_clause_7_and_no_lease_clause_7(monkeypatch):
    held = {"clause_8": "5.1", "finding_8": "Operating Expenses: Lease 5.1 taxes the Tenant's Share; Amendment 7 changed it (Amendment 3)."}
    z, _r = _lines(monkeypatch, "0", held, REASON, JOB2)
    assert "  Clause 7 reads (lease.docx)" in z and "  Clause 3 reads (lease.docx)" in z      # the base: the lease's clauses 7 and 3 stand under a row that names the amendment's
    out, rec = _lines(monkeypatch, "1", held, REASON, JOB2)
    heads = _heads(out)
    assert "  Clause 7 reads (amend.docx)" in heads and "  Clause 3 reads (amend.docx)" in heads, out
    assert "  Clause 7 reads (lease.docx)" not in heads and "  Clause 3 reads (lease.docx)" not in heads, out
    assert rec["documents"]["7"] == "amend.docx" and rec["dropped_as_figures"] == [], rec


def test_at_report_the_ask_is_the_base_ask_to_the_character(monkeypatch):
    held = {"clause_8": "5.1", "finding_8": "Operating Expenses: Lease 5.1 taxes the Tenant's Share; Amendment 7 changed it (Amendment 3)."}
    z, _r = _lines(monkeypatch, "0", held, REASON, JOB2)
    r, _rec = _lines(monkeypatch, "report", held, REASON, JOB2)
    assert r == z


# ------------------------------------------------------------------ 2. the stray clause line
STRAY_HELD = {"clause_8": "Section 3.3 [OFFICE LEASE: line 45, clause 3.3]; Clause 5 [FIRST AMENDMENT TO OFFICE LEASE: line 32, clause 5]",
              "finding_8": "The original Section 3.3 set the last day at nine (9) months. The First Amendment (Clause 5) replaces it with a last day of twelve (12) months before the Expiration Date."}
STRAY_REASON = {"kind": "NO QUOTE", "says": "the row carries no exact words of clause 5 of amend.docx (line 32), the later text that sets this subject; clause 3.3 of lease.docx (line 45) is the earlier text",
                "where": "amend.docx, line 32; the earlier text: lease.docx, line 45"}


def test_armed_two_windows_that_name_two_documents_name_none_and_the_memorandums_line_is_gone(monkeypatch):
    out, rec = _lines(monkeypatch, "1", STRAY_HELD, STRAY_REASON, JOB3)
    assert _heads(out) == ["  Clause 5 reads (amend.docx)", "  Clause 3.3 reads (lease.docx)"], out
    assert "memo.pdf" not in out and rec["documents"] == {"5": "amend.docx", "3.3": "lease.docx"}, rec


def test_two_windows_that_agree_or_one_window_that_names_one_still_name_it():
    have = {"lease.docx", "amend.docx", "memo.pdf"}
    f = clause_doc.document_for_label
    assert f("The First Amendment (Clause 5) replaces it with a last day of twelve (12) months.", "5", TITLES, have) == "amend.docx"
    assert f("Clause 5 of the First Amendment replaces it.", "5", TITLES, have) == "amend.docx"
    assert f("Clause 5 replaces it before the Expiration Date.", "5", TITLES, have) == "memo.pdf"       # one window names one: the base's reading (a word's own meaning is not judged here)


def test_at_report_the_stray_line_is_the_base_line_to_the_character(monkeypatch):
    z, zr = _lines(monkeypatch, "0", STRAY_HELD, STRAY_REASON, JOB3)
    r, _rr = _lines(monkeypatch, "report", STRAY_HELD, STRAY_REASON, JOB3)
    assert r == z and zr is None


# ------------------------------------------------------------------ 3. the clause cell's figures
CELL_HELD = {"clause_8": '3.3 (as replaced by Amendment 5): notice "not earlier than eighteen (18) months and not later than twelve (12) months before the term ends."',
             "finding_8": "Does not meet."}


def test_today_the_cells_figures_show_lease_clauses_12_and_18(monkeypatch):
    z, _r = _lines(monkeypatch, "0", CELL_HELD, REASON, JOB3)
    assert "  Clause 18 reads (lease.docx)" in _heads(z) and "  Clause 12 reads (lease.docx)" in _heads(z), z


def test_armed_the_cell_is_read_through_the_same_reader_figures_show_no_clause_and_a_named_document_is_kept(monkeypatch):
    out, rec = _lines(monkeypatch, "1", CELL_HELD, REASON, JOB3)
    assert _heads(out) == ["  Clause 3.3 reads (lease.docx)", "  Clause 5 reads (amend.docx)"], out
    assert "18" in rec["dropped_as_figures"] and "12" in rec["dropped_as_figures"], rec


def test_armed_a_cell_of_bare_reference_numbers_keeps_them(monkeypatch):
    for cell in ("5", "5; 9", "3.3, 5"):
        held = {"clause_8": cell, "finding_8": "Does not meet."}
        out, _r = _lines(monkeypatch, "1", held, REASON, JOB2)
        want = [lb for lb in review_call.cell_labels(cell)]
        assert set(h.split()[1] for h in _heads(out) if h.strip()) >= set(want), (cell, out)


def test_at_report_the_cell_lines_are_the_base_lines(monkeypatch):
    z, _r = _lines(monkeypatch, "0", CELL_HELD, REASON, JOB3)
    r, _rr = _lines(monkeypatch, "report", CELL_HELD, REASON, JOB3)
    assert r == z


# ------------------------------------------------------------------ 4. the fix line's false sentence
LEASE_Q = "Not stated. Clause 3.1 was searched as the clause closest to the subject; it covers only the term and holds no words on the subject."


def _lease_record_rows(h, finding, clause):
    """FS._lease_record with four rows (the clause column is found where most rows carry a clause reference): row 3 is the row under test."""
    rec, draft = FS._lease_record(h, finding, clause=clause)
    d = h / "documents"
    quote = "Meets. Clause 4.1: \"Base rent is thirty-seven dollars per square foot a year\"."
    rows = ((3, "Term", "A term of at least three years"), (4, "Rent", "Rent stated per year"), (5, "Rent again", "Rent stated per year"), (6, "Rent once more", "Rent stated per year"))
    FS.RL._xlsx(d / "issues.xlsx", {"Issue list": [FS.NS.HEAD] + [[n, t, s_, "{{clause_%d}}" % n, "{{finding_%d}}" % n, "{{note_%d}}" % n] for n, t, s_ in rows]})
    extra = [{"name": "clause_%d" % n, "value": "4.1"} if k == 0 else {"name": "finding_%d" % n, "value": quote} if k == 1 else {"name": "note_%d" % n, **FS.NS.BLANK, "value": ""}
             for n in (5, 6) for k in (0, 1, 2)]
    rec["fields"] += extra
    vals = {f["name"]: f["value"] for f in rec["fields"]}
    FS.RL._xlsx(draft, {"Issue list": [FS.NS.HEAD] + [[n, t, s_, vals["clause_%d" % n], vals["finding_%d" % n], vals["note_%d" % n]] for n, t, s_ in rows]})
    return rec, draft


def _check(home, monkeypatch, finding, clause, mode, dup=False):
    IFS._prep(monkeypatch, "1", "report")
    monkeypatch.setenv(LE.LE, "1")
    monkeypatch.setenv(FL, mode)
    monkeypatch.setenv(SW, mode)                               # (the reason keeps the later clauses it names only when both switches are 1)
    monkeypatch.setattr(FS, "AMEND_TXT", IFS.AMEND_TXT)
    rec, draft = _lease_record_rows(home, finding, clause)
    rec["later_effect"] = [LE._j("amend.docx", "1", "sets")]
    if dup:                                                    # the same document read twice: its clause stands twice in the spans
        rec["reads"].insert(1, {"kind": "read", "path": "amend.docx", "sheet": "", "page_start": None, "page_end": None, "part": None})      # (the stored run: one path spelled in full, once relative to the documents folder)
    return review_call.check(rec, draft, roots=[home / "documents", home])


def _fix(res):
    return next(x for x in res["fixes"] if x.startswith("finding_3"))


def _why(res):
    return next(w for w in res["why"] if w["field"] == "finding_3")


def test_armed_a_row_whose_clause_cell_names_no_clause_is_not_told_a_later_text_sets_its_subject(home, monkeypatch):
    on = _check(home, monkeypatch, LEASE_Q, "Not stated", "1")
    off = _check(home, monkeypatch, LEASE_Q, "Not stated", "0")
    assert "sets this subject" not in _fix(on) + _why(on)["says"] + _why(on)["where"], (_fix(on), _why(on))
    assert "fix_line_in_force_would" not in on
    assert _fix(on) == _fix(off) and _why(on)["says"] == _why(off)["says"] and _why(on)["where"] == _why(off)["where"]


def test_armed_a_row_that_states_its_finding_keeps_the_line_though_its_clause_cell_is_empty(home, monkeypatch):
    res = _check(home, monkeypatch, "Meets. Clause 3.1 gives an initial term of three years.", "Not stated", "1")     # the notices row of the stored round: Section 22.1 cited in its finding
    assert "the later text that sets this subject" in _fix(res), _fix(res)


def test_armed_a_not_stated_row_names_the_pair_it_does_not_claim_once_in_the_older_wording(home, monkeypatch):
    one = _check(home, monkeypatch, LEASE_Q, "Not stated", "1", dup=True)
    zero = _check(home, monkeypatch, LEASE_Q, "Not stated", "0", dup=True)
    assert _fix(one).count("a later document that names it") == 1 and _fix(zero).count("a later document that names it") == 2, (_fix(one), _fix(zero))
    assert "sets this subject" not in _fix(one)


def test_armed_a_row_whose_clause_cell_cites_the_clause_keeps_the_line_and_names_the_pair_once(home, monkeypatch):
    for dup in (False, True):
        res = _check(home, monkeypatch, "Meets. Clause 3.1 gives an initial term of three years.", "3.1", "1", dup=dup)
        fix = _fix(res)
        assert "the later text that sets this subject" in fix, fix
        assert fix.count("clause 1 of amend.docx") == 1 and " or clause 1 of" not in fix, fix
        assert _why(res)["says"].count("clause 1 of amend.docx") == 1 and len(_why(res)["later_clauses"]) == 1, _why(res)
        assert len(res["fix_line_in_force_would"][0]["later"]) == 1


def test_at_report_and_zero_a_duplicate_pair_is_as_the_base_names_it(home, monkeypatch):
    a = _check(home, monkeypatch, "Meets. Clause 3.1 gives an initial term of three years.", "3.1", "0", dup=True)
    b = _check(home, monkeypatch, "Meets. Clause 3.1 gives an initial term of three years.", "3.1", "report", dup=True)
    strip = lambda res: json.dumps({k: v for k, v in res.items() if k not in ("fix_line_in_force_would", "clause_with_document_would")}, sort_keys=True, default=str)  # noqa: E731
    assert strip(a) == strip(b)
    assert _fix(a).count("a later document that names it") == 2                              # the base: the one pair, twice


def test_at_report_the_would_record_follows_the_same_rule(home, monkeypatch):
    res = _check(home, monkeypatch, LEASE_Q, "Not stated", "report")
    assert "fix_line_in_force_would" not in res
    res = _check(home, monkeypatch, "Meets. Clause 3.1 gives an initial term of three years.", "3.1", "report", dup=True)
    assert len(res["fix_line_in_force_would"][0]["later"]) == 1 and res["fix_line_in_force_would"][0]["new_fix"].count("clause 1 of amend.docx") == 1
