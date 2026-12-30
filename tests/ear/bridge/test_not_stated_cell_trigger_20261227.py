"""b31 S80 part 2: the Not stated proof is triggered by the row's CLAUSE CELL reading Not stated, whatever the finding's first words are.

Cause (hg1B-lease-1, row 8, stored): the clause cell read 'Not stated' and the finding read 'No audit right is found in any document. ... does not meet the
standard.' The proof ran only for a finding that BEGINS with the words Not stated, so this right answer was never proved and sat held as a plain NO QUOTE.
The clause cell is data the fill writes in one fixed form. Behind the existing CRISSA_REVIEW_NOT_STATED_PROOF: at 1 and report the proof also runs
for such a row (at report a would line, at 1 a pass or a hold); at 0 nothing. A row whose cell names a clause is judged as before.
Invented text only (the lease and the rows are those of test_not_stated_proof_20261226)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_not_stated_proof_20261226 as NS  # noqa: E402
from test_not_stated_proof_20261226 import home, _env  # noqa: E402,F401  (the fixtures)

ENV = NS.ENV
DENY = ("No audit right is found in any document. The firm's standard requires the tenant to be able to audit the landlord's operating-expense records for "
        "at least 12 months after each yearly statement. The absence of any audit right does not meet the standard.")            # hg1B-lease-1, row 8, as stored
DENY_OTHER = "No provision of any document is found on this point. The standard is not met."


def _verdict(seen, field):
    return next((x for x in seen.get("not_stated_proof", []) if x["field"] == field), None)


def test_at_one_a_right_row_whose_cell_reads_not_stated_is_proved_whatever_its_finding_begins_with(home, monkeypatch):
    rec, _d = NS._record(home, f8=DENY)
    monkeypatch.setenv(ENV, "1")
    hits, seen = NS._proof(home, rec)
    assert "finding_8" not in NS._held(hits)
    assert _verdict(seen, "finding_8")["verdict"] == "would_pass"


def test_at_report_the_row_is_still_held_as_before_and_the_would_line_is_kept(home, monkeypatch):
    rec, _d = NS._record(home, f8=DENY)
    monkeypatch.setenv(ENV, "report")
    hits, seen = NS._proof(home, rec)
    assert NS.F8_QUOTED_SAYS in NS._held(hits)["finding_8"]["says"]
    assert _verdict(seen, "finding_8")["verdict"] == "would_pass"


def test_at_zero_nothing_is_run_and_the_reason_is_as_before(home, monkeypatch):
    rec, _d = NS._record(home, f8=DENY)
    monkeypatch.setenv(ENV, "0")
    hits, seen = NS._proof(home, rec)
    assert NS.F8_QUOTED_SAYS in NS._held(hits)["finding_8"]["says"] and "not_stated_proof" not in seen


def test_a_row_whose_cell_names_a_clause_and_whose_finding_denies_is_judged_as_before(home, monkeypatch):
    rec, _d = NS._record(home, f8=DENY, c8="5.4")
    monkeypatch.setenv(ENV, "1")
    _hits, seen = NS._proof(home, rec)
    assert _verdict(seen, "finding_8") is None


def test_a_finding_that_begins_with_not_stated_is_run_exactly_as_before(home, monkeypatch):
    rec, _d = NS._record(home, f8=NS.F8_NAMED)
    monkeypatch.setenv(ENV, "1")
    hits, seen = NS._proof(home, rec)
    assert "finding_8" not in NS._held(hits) and _verdict(seen, "finding_8")["verdict"] == "would_pass"


def test_forced_danger_every_other_row_with_a_cell_reading_not_stated_and_a_denying_finding_is_never_passed(home, monkeypatch):
    for n in (5, 6, 11, 12):
        rec, _d = NS._record(home)
        for f in rec["fields"]:
            if f["name"] == "finding_%d" % n:
                f["value"] = DENY_OTHER
            if f["name"] == "clause_%d" % n:
                f["value"] = "Not stated"
        rec["readers"] = [{"file": "lease.docx", "not_found": ["finding_%d" % n, "clause_%d" % n, "finding_8", "clause_8"], "empty": 0}]
        monkeypatch.setenv(ENV, "1")
        hits, seen = NS._proof(home, rec)
        assert "finding_%d" % n in NS._held(hits), n
        assert _verdict(seen, "finding_%d" % n)["verdict"] != "would_pass", n


def test_a_wrong_denial_of_a_clause_that_exists_is_held_with_the_clause_named(home, monkeypatch):
    rec, _d = NS._record(home, f11="No clause of any document lets the tenant assign or sublet. The standard is not met.")
    monkeypatch.setenv(ENV, "1")
    hits, seen = NS._proof(home, rec)
    v = _verdict(seen, "finding_11")
    assert "finding_11" in NS._held(hits) and v["verdict"] == "would_hold_with_clause" and v["clauses"]
