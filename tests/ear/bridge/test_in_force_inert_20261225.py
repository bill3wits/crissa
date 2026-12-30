"""12-25 (build 31 wave 11, S32 pin). Invented text only; no brain, no port, no rehearsal folder read.
THE PIN: on a document set where no later document names any pointed clause (`changers` is empty for every pointed clause, though the later
document IS tied to the lease by its title and date), CRISSA_FILL_IN_FORCE_SHOWN=1 changes NOTHING, to the character: the first-fill
whole-clause block, the row-fix ask's clause lines, the quotation proof (hits, counts, the in-force list) and the whole check (flags, fixes,
reasons). Nothing is cured here; this only holds the switch inert where there is nothing to show."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_fix_sources_20261224 as FS  # noqa: E402
import test_in_force_shown_20261225 as IFS  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, in_force_shown as ifs, job_chain, review_call  # noqa: E402

SW = IFS.SW
# a later document that carries the lease's title and date in its opening lines and numbers its clauses, and names NO clause of the lease
QUIET_LINES = ["FIRST AMENDMENT TO OFFICE LEASE",
               'Between Saltmarsh Lantern Properties LP ("Landlord") and Quillfeather Mapworks LLC ("Tenant"). Dated 9 September 2024 (the "Amendment Date").',
               "Background",
               'A. Landlord and Tenant are the parties to an Office Lease dated 12 March 2021 (the "Lease") for Suite 1400 in Lantern Wharf Tower.',
               "Agreed terms",
               "1. Definitions. Words defined in the Lease have the same meaning in this Amendment.",
               "2. Parking. From 1 January 2025 Tenant may park thirty-one (31) vehicles in the garage.",
               "3. Brokers. Each party confirms that it dealt with no broker for this Amendment.",
               "3.1 No commission is owed by Tenant.",
               "4. Effect. If this Amendment and the Lease conflict, this Amendment controls."]
QUIET_AMEND = IFS._doc("03_first_amendment.docx", QUIET_LINES)
UNITS = IFS.LEASE + QUIET_AMEND + IFS.MEMO + IFS.CHECK
ORDER = ["03_first_amendment.docx", "04_commencement_memorandum.pdf", "02_office_lease.docx"]
POINTED = ("22.1", "3.3", "17.1", "3.2", "5.4", "3.5")


def test_the_precondition_holds_the_later_document_ties_and_names_no_pointed_clause():
    spans, dates, heads = ifs.context(UNITS)
    assert ifs.ties("03_first_amendment.docx", "02_office_lease.docx", heads, dates) is True       # it IS tied: only the naming is missing
    for lab in POINTED:
        assert ifs.changers(spans, dates, heads, "02_office_lease.docx", lab, ORDER) == [], lab
        assert ifs.paired((spans, dates, heads), "02_office_lease.docx", lab, ORDER) == [], lab


def test_the_first_fill_block_is_equal_to_the_character_with_the_switch_on_and_off():
    off = helpers_call.clause_whole(IFS.ROWS, UNITS, [], ORDER, in_force=False)
    on = helpers_call.clause_whole(IFS.ROWS, UNITS, [], ORDER, in_force=True)
    assert [b["label"] for r in off["rows"] for b in r["blocks"]] != []                  # the block is not empty: the pin is not trivial
    assert json.dumps(on, sort_keys=True) == json.dumps(off, sort_keys=True)
    assert job_chain._whole_text({}, on) == job_chain._whole_text({}, off)


def test_the_row_fix_asks_clause_lines_are_equal_to_the_character(monkeypatch):
    docs = {"docs": [
        {"file": "02_office_lease.docx", "head": ["OFFICE LEASE", "Dated 12 March 2021."],
         "clauses": [{"label": "22.1", "text": "22.1 A notice sent only by email is not effective."}]},
        {"file": "03_first_amendment.docx", "head": ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 9 September 2024."],
         "clauses": [{"label": "2", "text": "2. Parking. Tenant may park thirty-one (31) vehicles."}]}]}
    held = {"clause_14": "Section 22.1", "finding_14": "Section 22.1 \"A notice sent only by email is not effective\". Does not meet the standard."}
    reasons = [{"kind": "NO QUOTE", "field": "finding_14", "says": "the row carries no exact words of clause 22.1", "where": "02_office_lease.docx"},
               {"kind": review_call.IN_FORCE_KIND, "field": "finding_14", "says": "the only quotation is from 02_office_lease.docx, which 03_first_amendment.docx may change at clause 22.1",
                "where": "02_office_lease.docx", "later": "03_first_amendment.docx"}]
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "1")
    for reason in reasons:
        got = {}
        for sw in ("0", "1"):
            monkeypatch.setenv(SW, sw)
            got[sw] = job_chain._row_clause_lines(docs, held, "finding_14", reason)
        assert got["1"] == got["0"] and got["0"], reason["kind"]


def _run(home, monkeypatch, sw, quote):
    IFS._prep(monkeypatch, sw, "report")
    rec, draft = IFS._record(home, monkeypatch, QUIET_LINES, quote=quote)
    roots = [home / "documents", home]
    units, _n = review_call.source_units(list(rec["reads"]), roots, template_path=str(rec.get("template_path") or ""))
    seen: dict = {}
    iff: list = []
    hits = review_call.quote_proof(rec, units, roots, seen=seen, in_force=iff)
    res = review_call.check(rec, draft, roots=roots)
    return {"hits": hits, "seen": seen, "in_force": iff, "check": res}


def test_the_quotation_proof_and_the_whole_check_are_equal_to_the_character(home, monkeypatch):
    quotes = {"quotes the lease's own words": FS.OLD_ONLY,
              "gives no words": "Meets. Clause 3.1 states the term.",
              "a made-up quotation": 'Meets. Clause 3.1: "the initial term is nine (9) years from the Go-Live Date".'}
    for label, q in quotes.items():
        off = _run(home, monkeypatch, "0", q)
        on = _run(home, monkeypatch, "1", q)
        assert json.dumps(on, sort_keys=True, default=str) == json.dumps(off, sort_keys=True, default=str), label
    held = _run(home, monkeypatch, "1", "Meets. Clause 3.1 states the term.")
    assert [h["kind"] for h in held["hits"]] == ["NO QUOTE"] and held["check"]["fixes"]          # the pin compared a real hold and a real fix line, not two empty answers
