"""12-26 (build 31, S68 not-stated-proof). Invented text only; no brain, no outside call, no rehearsal folder read (every clause and finding
below is COPIED from the stored cwd4 / dra1 / qf2 lease records).

The fault, counted on the stored lease runs: a clause-table row that reads Not stated carries no quotation, so the quotation proof holds it
NO QUOTE with no clause named ('the row carries no exact words of the documents'). The row-fix ask then has no clause line to show for it
and nothing says what would satisfy the hold. In cwd4 the audit row (Not stated is the RIGHT answer: the lease gives no audit right) stayed
held after the fix round in 4 of 6 runs.

CRISSA_REVIEW_NOT_STATED_PROOF (code default and shipped value report):
  1       a Not stated row is PROVED by the search when (a) it names a document read or a clause that is a numbered line of one, every clause
          it names being one, (b) no clause of the documents holds every concept of the row's subject (the kit's own meaning rule) and
          the row's own clause cell names none, and (c) every document read has a reader record that lists the field as not found. A clause
          that carries the subject stays held and is NAMED, with its document, so the fix ask shows it. Any other doubt stays held as before.
  report  nothing changes; the record gets not_stated_proof_would [{field, verdict, clauses, why}].
  0       off: nothing recorded, every reason as before to the character."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain, review_call  # noqa: E402

ENV = "CRISSA_REVIEW_NOT_STATED_PROOF"

LEASE = [
    "OFFICE LEASE",
    "Between Saltmarsh Lantern Properties LP (\"Landlord\") and Quillfeather Mapworks LLC (\"Tenant\").",
    "5. Operating Expenses",
    "5.1 For each calendar year after the Base Year, Tenant will pay Tenant's Share of the amount by which Operating Expenses for that "
    "year are more than Operating Expenses for the Base Year.",
    "5.3 After the end of each calendar year Landlord will give Tenant a statement of the actual Operating Expenses for that year. Any "
    "shortfall is payable by Tenant, and any overpayment is credited to Tenant, within thirty (30) days after the statement is given.",
    "5.4 For the purpose of Section 5.1, Controllable Operating Expenses for a calendar year will not be treated as exceeding "
    "Controllable Operating Expenses for the preceding calendar year by more than four percent (4%).",
    "6. Security Deposit",
    "6.3 Landlord will return the Security Deposit, less any amount properly applied, within forty-five (45) days after the Expiration "
    "Date and Tenant's surrender of the Premises.",
    "11. Assignment and Subletting",
    "11.1 Tenant will not assign this Lease or sublet the Premises without Landlord's prior written consent, which will not be "
    "unreasonably withheld, conditioned or delayed.",
    "11.3 Tenant may, without Landlord's consent, assign this Lease or sublet the Premises to an entity that controls, is controlled by or "
    "is under common control with Tenant, or to a successor to all or substantially all of Tenant's business, if Tenant gives Landlord "
    "notice at least ten (10) days before the transfer.",
]
HEAD = ["#", "Checklist item", "Firm's standard position", "Clause reference", "Finding", "Note"]
ROWS = [(5, "Operating expenses: base year and limit", "A base year and a limit on yearly increases"),
        (6, "Security deposit: return", "Returned within 45 days"),
        (8, "Audit right", "The tenant may audit the landlord's operating-expense records for at least 12 months after each yearly statement"),
        (11, "Assignment and subletting", "The landlord's consent may not be unreasonably withheld; an affiliate or a successor to the "
                                            "tenant's business may take the lease without consent"),
        (12, "Yearly statement", "Landlord gives a statement of the actual expenses after each year")]
BLANK = {"source": "left blank: room for a remark, nothing to add"}
F5 = ('Clause 5.4 states: "Controllable Operating Expenses for a calendar year will not be treated as exceeding Controllable Operating '
      'Expenses for the preceding calendar year by more than four percent". This meets the standard.')
F6 = 'Clause 6.3 states: "Landlord will return the Security Deposit, less any amount properly applied, within forty-five (45) days". Meets.'
F12 = ('Clause 5.3 states: "After the end of each calendar year Landlord will give Tenant a statement of the actual Operating Expenses for '
       'that year". Meets.')
F8_BARE = "Not stated"                                                     # cwd4A1-lease-3, first record
F8_NAMED = ("Not stated. No clause in lease.docx addresses the tenant's right to audit the landlord's operating-expense records. The "
            "documents were searched for any provision on audit rights and none was found.")                      # cwd4A1-lease-3, second record
F8_CLAUSE = "Not stated. Clause 5 of the Lease was searched; it covers Operating Expenses and gives no audit right."   # dra3A1-lease-2
F8_NO_CLAUSE = "Not stated. Clause 99 was searched for an audit right."
F11_WRONG = "Not stated. No clause in any document addresses assignment or subletting."                              # dra1A1-lease-1
READERS_ALL = [{"file": "lease.docx", "not_found": ["clause_8", "finding_8", "note_8"], "empty": 0}]
F8_QUOTED_SAYS = "the row carries no exact words of the documents"                                                   # the stored reason, to the character


def _record(h: Path, f8=F8_NAMED, f11=F11_WRONG, readers=None, c8="Not stated", c11="Not stated", with_readers=True) -> tuple:
    d = h / "documents"
    RL._docx(d / "lease.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln.replace("&", "&amp;") for ln in LEASE))
    RL._xlsx(d / "issues.xlsx", {"Issue list": [HEAD] + [
        [n, t, s, "{{clause_%d}}" % n, "{{finding_%d}}" % n, "{{note_%d}}" % n] for n, t, s in ROWS]})
    cl = {5: "5.4", 6: "6.3", 8: c8, 11: c11, 12: "5.3"}
    fd = {5: F5, 6: F6, 8: f8, 11: f11, 12: F12}
    fields = []
    for n, _t, _s in ROWS:
        fields += [{"name": "clause_%d" % n, "value": cl[n]}, {"name": "finding_%d" % n, "value": fd[n]},
                   dict({"name": "note_%d" % n}, value="", **BLANK)]
    out = h / "outputs"
    out.mkdir(exist_ok=True)
    draft = out / "issue-list-DRAFT.xlsx"
    vals = {x["name"]: x["value"] for x in fields}
    RL._xlsx(draft, {"Issue list": [HEAD] + [[n, t, s, vals["clause_%d" % n], vals["finding_%d" % n], vals["note_%d" % n]] for n, t, s in ROWS]})
    rec = {"template": "issues.xlsx", "template_path": str(d / "issues.xlsx"), "output": draft.name, "status": "DRAFT", "reviews": 0,
           "fields": fields, "reads": [{"kind": "read", "path": str(d / "lease.docx")}], "calcs": [], "marks": {"on": True, "notes": []}}
    if with_readers:
        rec["readers"] = READERS_ALL if readers is None else readers
    return rec, draft


def _proof(h: Path, rec: dict) -> tuple:
    d = h / "documents"
    units, _n = review_call.source_units(rec["reads"], [d, h], template_path=rec["template_path"])
    seen: dict = {}
    hits = review_call.quote_proof(rec, units, [d, h], seen=seen)
    return hits, seen


def _held(hits: list) -> dict:
    return {x["field"]: x for x in hits if x["kind"] == "NO QUOTE"}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in (ENV, "CRISSA_REVIEW_QUOTE_PROOF", "CRISSA_REVIEW_SILENT_PROOF", "CRISSA_REVIEW_QUOTE_RUN", "CRISSA_REVIEW_NOT_STATED_SAYS",
              "CRISSA_REVIEW_FIX_LINE_IN_FORCE", "CRISSA_CLAUSE_WITH_DOCUMENT", "CRISSA_FILL_IN_FORCE_SHOWN"):
        monkeypatch.delenv(k, raising=False)


# ------------------------------------------------------------------ the switch
def test_the_switch_reads_report_by_default(monkeypatch):
    from crissa_bridge import not_stated_proof as nsp
    assert nsp.mode({}) == "report"
    assert nsp.mode({ENV: "1"}) == "1" and nsp.mode({ENV: "on"}) == "1"
    assert nsp.mode({ENV: "0"}) == "0" and nsp.mode({ENV: "off"}) == "0"
    assert nsp.mode({ENV: "report"}) == "report" and nsp.mode({ENV: "nonsense"}) == "report"


# ------------------------------------------------------------------ at 0 and at report the checker is as before
def test_the_stored_reason_is_held_without_a_clause_at_0_and_report(home, monkeypatch):
    rec, _d = _record(home)
    for v in ("0", "report"):
        monkeypatch.setenv(ENV, v)
        hits, seen = _proof(home, rec)
        h = _held(hits)
        assert "finding_8" in h and h["finding_8"]["says"] == F8_QUOTED_SAYS      # the reason the stored lists show, to the character
        assert h["finding_8"]["clause"] == "" and h["finding_8"]["file"] == "lease.docx"
        assert "finding_11" in h and h["finding_11"]["says"] == F8_QUOTED_SAYS


def test_report_equals_off_in_every_hit_and_adds_only_the_record(home, monkeypatch):
    rec, _d = _record(home)
    monkeypatch.setenv(ENV, "0")
    h0, s0 = _proof(home, rec)
    monkeypatch.setenv(ENV, "report")
    h1, s1 = _proof(home, rec)
    assert h0 == h1
    assert "not_stated_proof" not in s0
    assert {x["field"]: x["verdict"] for x in s1["not_stated_proof"]} == {"finding_8": "would_pass", "finding_11": "would_hold_with_clause"}
    assert {k: v for k, v in s1.items() if k != "not_stated_proof"} == s0


# ------------------------------------------------------------------ at 1: the right Not stated passes by the search
def test_a_right_not_stated_row_that_names_its_search_passes_at_1(home, monkeypatch):
    rec, _d = _record(home)
    monkeypatch.setenv(ENV, "1")
    hits, _s = _proof(home, rec)
    assert "finding_8" not in _held(hits)


def test_the_row_that_names_a_clause_it_searched_passes_at_1(home, monkeypatch):
    rec, _d = _record(home, f8=F8_CLAUSE)
    monkeypatch.setenv(ENV, "1")
    hits, _s = _proof(home, rec)
    assert "finding_8" not in _held(hits)


def test_a_bare_not_stated_passes_at_1_on_the_two_proofs_and_the_record_says_where_the_readers_searched(home, monkeypatch):
    rec, _d = _record(home, f8=F8_BARE)
    monkeypatch.setenv(ENV, "1")
    hits, s = _proof(home, rec)
    assert "finding_8" not in _held(hits)
    v = next(x for x in s["not_stated_proof"] if x["field"] == "finding_8")
    assert v["verdict"] == "would_pass" and v["searched"] == ["lease.docx"] and "names_nothing" not in v


def test_a_named_clause_that_is_no_line_of_a_document_stays_held(home, monkeypatch):
    rec, _d = _record(home, f8=F8_NO_CLAUSE)
    monkeypatch.setenv(ENV, "1")
    hits, s = _proof(home, rec)
    assert "finding_8" in _held(hits)
    assert "clause 99" in " ".join(next(x for x in s["not_stated_proof"] if x["field"] == "finding_8")["why"])


# ------------------------------------------------------------------ the danger: a WRONG Not stated never passes
def test_a_wrong_not_stated_is_held_and_names_the_clause_with_its_document(home, monkeypatch):
    rec, _d = _record(home)
    monkeypatch.setenv(ENV, "1")
    h = _held(_proof(home, rec)[0])["finding_11"]
    assert h["file"] == "lease.docx" and h["clause"] in ("11", "11.1")
    assert "clause 11.1 of lease.docx" in h["says"] and "clause 11.3 of lease.docx" in h["says"]
    assert "Not stated" in h["says"] and "Assignment and subletting" in h["says"]
    assert "three words or more in a row of clause 11.1 of lease.docx" in h["fix"]
    labs = [m.group(1) for m in job_chain._SAYS_CLAUSE.finditer(h["says"])]          # the row-fix ask shows the clause lines the reason names
    assert "11.1" in labs and "11.3" in labs


def test_a_wrong_not_stated_with_the_readers_agreeing_is_still_held(home, monkeypatch):
    rec, _d = _record(home, readers=[{"file": "lease.docx", "not_found": ["clause_8", "finding_8", "finding_11", "clause_11"], "empty": 0}])
    monkeypatch.setenv(ENV, "1")
    assert "finding_11" in _held(_proof(home, rec)[0])


def test_every_other_row_forced_to_not_stated_is_held_even_with_the_readers_listing_it_as_not_found(home, monkeypatch):
    """The danger test: each other row of the table written as a named, searched Not stated, the readers listing its field as not found.
    Each row's own subject stands in a clause of the lease (the meaning rule reads the title), so none passes."""
    for n in (5, 6, 11):
        rec, _d = _record(home, f8=F8_NAMED)
        for f in rec["fields"]:
            if f["name"] == "finding_%d" % n:
                f["value"] = F8_NAMED
            if f["name"] == "clause_%d" % n:
                f["value"] = "Not stated"
        rec["readers"] = [{"file": "lease.docx", "not_found": ["finding_%d" % n, "clause_%d" % n], "empty": 0}]
        monkeypatch.setenv(ENV, "1")
        hits, s = _proof(home, rec)
        assert "finding_%d" % n in _held(hits), n
        assert next(x for x in s["not_stated_proof"] if x["field"] == "finding_%d" % n)["verdict"] == "would_hold_with_clause", n


def test_the_row_clause_cell_that_names_a_clause_is_a_clause_that_speaks(home, monkeypatch):
    rec, _d = _record(home, c8="5.3")
    monkeypatch.setenv(ENV, "1")
    hits, s = _proof(home, rec)
    v = next(x for x in s["not_stated_proof"] if x["field"] == "finding_8")
    assert v["verdict"] == "would_hold_with_clause" and v["clauses"][0]["clause"] == "5.3"


# ------------------------------------------------------------------ the readers
def test_a_reader_that_did_not_list_the_field_keeps_the_hold(home, monkeypatch):
    rec, _d = _record(home, readers=[{"file": "lease.docx", "not_found": ["finding_3"], "empty": 0}])
    monkeypatch.setenv(ENV, "1")
    hits, s = _proof(home, rec)
    assert "finding_8" in _held(hits)
    v = next(x for x in s["not_stated_proof"] if x["field"] == "finding_8")
    assert v["verdict"] == "would_hold" and "reader of lease.docx" in v["why"][0]


def test_a_list_with_no_reader_record_is_never_proved(home, monkeypatch):
    rec, _d = _record(home, with_readers=False)
    monkeypatch.setenv(ENV, "1")
    hits, s = _proof(home, rec)
    assert "finding_8" in _held(hits)
    assert next(x for x in s["not_stated_proof"] if x["field"] == "finding_8")["why"] == ["the record carries no reader answers"]


# ------------------------------------------------------------------ nothing else moves
def test_a_row_that_is_not_not_stated_is_judged_as_before(home, monkeypatch):
    rec, _d = _record(home, f8="The lease has no audit right.", c8="5.4")        # a paraphrase: no quotation, no 'Not stated', and the clause cell names a clause (b31 S80: a cell reading Not stated is run by the proof, see test_not_stated_cell_trigger_20261227)
    says = set()
    for v in ("0", "report", "1"):
        monkeypatch.setenv(ENV, v)
        h = _held(_proof(home, rec)[0])
        says.add(h["finding_8"]["says"])
    assert len(says) == 1 and "the row carries no exact words of" in says.pop()      # the same reason at every value
    monkeypatch.setenv(ENV, "report")
    assert "finding_8" not in {x["field"] for x in _proof(home, rec)[1].get("not_stated_proof", [])}


def _check(home, monkeypatch, mode, **kw):
    rec, draft = _record(home, **kw)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    if mode is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, mode)
    return review_call.check(rec, draft, roots=[home / "documents", home])


def test_the_reason_the_fix_ask_reads_names_the_clause_at_1_and_is_as_before_at_report(home, monkeypatch):
    z = _check(home, monkeypatch, "0")
    r = _check(home, monkeypatch, "report")
    on = _check(home, monkeypatch, "1")
    strip = lambda res: {k: v for k, v in res.items() if k != "not_stated_proof_would"}          # noqa: E731
    assert strip(z) == strip(r) and "not_stated_proof_would" not in z
    assert [x["field"] for x in r["not_stated_proof_would"]] == ["finding_8", "finding_11"]
    why11 = next(w for w in on["why"] if w["field"] == "finding_11")
    assert why11["kind"] == "NO QUOTE" and "clause 11.1 of lease.docx" in why11["says"]
    assert not any(w["field"] == "finding_8" for w in on["why"])


def test_the_saved_review_record_carries_the_would_line_at_report_and_at_one_and_none_at_zero(home, monkeypatch):
    for mode, kept in (("report", True), ("1", True), ("0", False)):
        rec, draft = _record(home)
        monkeypatch.setenv(ENV, mode)
        monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
        review_call.record_path(draft).write_text(__import__("json").dumps(rec), encoding="utf-8")
        review_call.run("review_deliverable", {"deliverable": draft.name}, roots=[home / "documents", home])
        saved = __import__("json").loads(review_call.record_path(draft).read_text())
        assert ("not_stated_proof_would" in saved) is kept, mode
        if kept:
            assert {x["field"]: x["verdict"] for x in saved["not_stated_proof_would"]} == {
                "finding_8": "would_pass", "finding_11": "would_hold_with_clause"}


# ------------------------------------------------------------------ S75: a bare Not stated whose reader found the field is held on that fact alone
def test_a_bare_not_stated_whose_reader_found_the_field_is_told_that_fact_and_never_to_keep(home, monkeypatch):
    rec, _d = _record(home, f8=F8_BARE, readers=[{"file": "lease.docx", "not_found": ["finding_3"], "empty": 0}])
    monkeypatch.setenv(ENV, "1")
    hits, s = _proof(home, rec)
    h = _held(hits)["finding_8"]
    assert h["says"] == "the row reads Not stated, and it is not proved: the reader of lease.docx did not report the point as not found"
    assert "keep" not in h["fix"].lower() and "nearest the row's subject" in h["fix"]
    v = next(x for x in s["not_stated_proof"] if x["field"] == "finding_8")
    assert v["verdict"] == "would_hold" and len(v["why"]) == 1 and "searched" not in v


def test_a_bare_not_stated_with_no_reader_record_is_told_that_fact_and_never_to_keep(home, monkeypatch):
    rec, _d = _record(home, f8=F8_BARE, with_readers=False)
    monkeypatch.setenv(ENV, "1")
    h = _held(_proof(home, rec)[0])["finding_8"]
    assert "no reader answers" in h["says"] and "keep" not in h["fix"].lower()


def test_the_names_nothing_wording_is_gone(home, monkeypatch):
    from crissa_bridge import not_stated_proof as nsp
    assert not hasattr(nsp, "names_nothing_words")
    rec, _d = _record(home, f8=F8_BARE, readers=[{"file": "lease.docx", "not_found": [], "empty": 0}])
    monkeypatch.setenv(ENV, "1")
    h = _held(_proof(home, rec)[0])["finding_8"]
    assert "names no document" not in h["says"]


def test_a_false_citation_still_holds_a_bare_looking_row(home, monkeypatch):
    rec, _d = _record(home, f8=F8_NO_CLAUSE)
    monkeypatch.setenv(ENV, "1")
    assert "finding_8" in _held(_proof(home, rec)[0])


def test_every_other_row_forced_to_a_bare_not_stated_is_held(home, monkeypatch):
    for n in (5, 6, 11, 12):
        rec, _d = _record(home, f8=F8_BARE)
        for f in rec["fields"]:
            if f["name"] in ("finding_%d" % n, "clause_%d" % n):
                f["value"] = "Not stated"
        rec["readers"] = [{"file": "lease.docx", "not_found": ["finding_%d" % n, "clause_%d" % n, "finding_8", "clause_8"], "empty": 0}]
        monkeypatch.setenv(ENV, "1")
        hits, s = _proof(home, rec)
        assert "finding_%d" % n in _held(hits), n


# ------------------------------------------------------------------ S75 MEND: a reader that found nothing is no evidence
ALL_FIELDS = ["%s_%d" % (k, n) for n, _t, _s in ROWS for k in ("clause", "finding", "note")]
FAILED_SAYS = ("the reader of lease.docx reported nothing as found, and rows clause_12, clause_5, clause_6 of this list cite its clauses: "
               "its answer is no evidence that the point is absent")
UNPROVED_FIX = "finding_8: name the clause that comes nearest the row's subject and give, between double quotation marks"


def _with_second_document(h: Path, rec: dict) -> None:
    RL._docx(h / "documents" / "intake.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % ln for ln in (
        "INTAKE NOTE", "1. The client asks for a first read of the office lease.", "2. The client will send the rent statement.")))
    rec["reads"] = rec["reads"] + [{"kind": "read", "path": str(h / "documents" / "intake.docx")}]


def test_a_reader_that_listed_every_field_as_not_found_is_no_evidence_and_the_hold_says_that_fact(home, monkeypatch):
    """ns2B1-lease-1 (stored): the lease's reader returned 16 facts but listed 42 of 42 fields as not found, the row's own among them."""
    rec, _d = _record(home, f8=F8_BARE, readers=[{"file": "lease.docx", "not_found": list(ALL_FIELDS), "empty": 0}])
    monkeypatch.setenv(ENV, "1")
    hits, s = _proof(home, rec)
    h = _held(hits)["finding_8"]
    v = next(x for x in s["not_stated_proof"] if x["field"] == "finding_8")
    assert v["verdict"] == "would_hold" and FAILED_SAYS in v["why"]
    assert FAILED_SAYS in h["says"] and UNPROVED_FIX in h["fix"] and "keep" not in h["fix"].lower()


def test_a_reader_that_found_even_one_field_is_evidence_again(home, monkeypatch):
    rec, _d = _record(home, f8=F8_BARE, readers=[{"file": "lease.docx", "not_found": [x for x in ALL_FIELDS if x != "finding_5"], "empty": 0}])
    monkeypatch.setenv(ENV, "1")
    assert "finding_8" not in _held(_proof(home, rec)[0])


def test_a_document_no_row_cites_may_have_a_reader_that_found_nothing(home, monkeypatch):
    """An intake note: no row of the list cites a clause of it, so its reader's nothing is no contradiction; proof (i) searched its clauses."""
    rec, _d = _record(home, f8=F8_BARE)
    _with_second_document(home, rec)
    rec["readers"] = [{"file": "lease.docx", "not_found": ["finding_8", "clause_8"], "empty": 0},
                      {"file": "intake.docx", "not_found": list(ALL_FIELDS), "empty": 0}]
    monkeypatch.setenv(ENV, "1")
    v = next(x for x in _proof(home, rec)[1]["not_stated_proof"] if x["field"] == "finding_8")
    assert v["verdict"] == "would_pass" and "finding_8" not in _held(_proof(home, rec)[0])


def test_a_document_a_row_cites_with_a_reader_that_found_nothing_blocks_the_pass(home, monkeypatch):
    rec, _d = _record(home, f8=F8_BARE)
    _with_second_document(home, rec)
    for f in rec["fields"]:
        if f["name"] == "clause_12":
            f["value"] = "1 (INTAKE NOTE)"
    rec["readers"] = [{"file": "lease.docx", "not_found": ["finding_8", "clause_8"], "empty": 0},
                      {"file": "intake.docx", "not_found": list(ALL_FIELDS), "empty": 0}]
    monkeypatch.setenv(ENV, "1")
    v = next(x for x in _proof(home, rec)[1]["not_stated_proof"] if x["field"] == "finding_8")
    assert v["verdict"] == "would_hold"
    assert ("the reader of intake.docx reported nothing as found, and rows clause_12 of this list cite its clauses: "
            "its answer is no evidence that the point is absent") in v["why"]


def test_a_lease_reader_that_found_nothing_is_trusted_when_no_other_row_cites_the_lease(home, monkeypatch):
    """The limit, stated: the rows that remain cite the intake note only, so no row of the list shows that the lease states a template field."""
    rec, _d = _record(home, f8=F8_BARE)
    _with_second_document(home, rec)
    cells = {"clause_5": "1 (INTAKE NOTE)", "clause_6": "2 (INTAKE NOTE)", "clause_12": "1 (INTAKE NOTE)"}
    for f in rec["fields"]:
        if f["name"] in cells:
            f["value"] = cells[f["name"]]
        if f["name"] in ("finding_5", "finding_6", "finding_12"):
            f["value"] = "The client asks for this in the intake note."
    rec["readers"] = [{"file": "lease.docx", "not_found": list(ALL_FIELDS), "empty": 0},
                      {"file": "intake.docx", "not_found": ["finding_8", "clause_8"], "empty": 0}]
    monkeypatch.setenv(ENV, "1")
    v = next(x for x in _proof(home, rec)[1]["not_stated_proof"] if x["field"] == "finding_8")
    assert not any("reported nothing as found" in w for w in v["why"])


def test_the_forced_danger_row_with_a_failed_reader_and_a_title_no_clause_holds_whole_is_held(home, monkeypatch):
    """The stored failure: a row whose title's words stand in no ONE clause, every reader failed. Written here as row 12 reading Not stated
    with a title no clause of the lease holds whole; the failed reader must hold it."""
    rec, _d = _record(home, f8=F8_BARE)
    for f in rec["fields"]:
        if f["name"] in ("finding_12", "clause_12"):
            f["value"] = "Not stated"
    rec["readers"] = [{"file": "lease.docx", "not_found": list(ALL_FIELDS), "empty": 0}]
    monkeypatch.setenv(ENV, "1")
    hits, s = _proof(home, rec)
    assert "finding_8" in _held(hits)
    assert next(x for x in s["not_stated_proof"] if x["field"] == "finding_8")["verdict"] == "would_hold"


def test_a_failed_reader_is_the_same_at_report_and_zero_changes_nothing(home, monkeypatch):
    rec, _d = _record(home, f8=F8_BARE, readers=[{"file": "lease.docx", "not_found": list(ALL_FIELDS), "empty": 0}])
    monkeypatch.setenv(ENV, "report")
    h_rep = _held(_proof(home, rec)[0])["finding_8"]["says"]
    monkeypatch.setenv(ENV, "0")
    assert _held(_proof(home, rec)[0])["finding_8"]["says"] == h_rep == F8_QUOTED_SAYS


NEW_FIX = ("finding_8: name the clause that comes nearest the row's subject and give, between double quotation marks, three words or more in a "
           "row of it, copied letter for letter, then say whether those words state the row's subject (the row reads Not stated if they do "
           "not); then fill again under a new name")


def test_the_unproved_fix_line_asks_whether_the_words_state_the_subject_and_never_tells_the_answer(home, monkeypatch):
    rec, _d = _record(home, f8=F8_BARE, readers=[{"file": "lease.docx", "not_found": ["finding_3"], "empty": 0}])
    monkeypatch.setenv(ENV, "1")
    h = _held(_proof(home, rec)[0])["finding_8"]
    assert h["fix"] == NEW_FIX and "do not state the subject" not in h["fix"]
