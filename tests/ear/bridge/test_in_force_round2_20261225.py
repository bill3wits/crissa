"""12-25 (build 31 wave 11, S27 in-force round 2). Invented text only; no brain, no port, no rehearsal folder read (values are copied from r52).
The three faults the r52 round showed with CRISSA_FILL_IN_FORCE_SHOWN on (the switch ships 0; every change below acts only with it on):
 1. the false hold: the block shows the Amendment's clause 5 beside the lease's 3.3, the brain rightly quotes clause 5, and the quote proof
    still demanded words of 3.3 (NO QUOTE on r52B1-lease-1 and r52B2-lease-1);
 2. the wrong pairing: a bare '5' (the lease's article 5) was 'named' by the Amendment's clause 7, which writes 'Section 5.4' (r52B2-lease-3);
 3. the 12,000 cap lost the plain clauses of the last rows to the pairs of the first rows."""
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
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, in_force_shown as ifs, job_chain, review_call  # noqa: E402

SW = IFS.SW
NEW_QUOTE = FS.NEW_QUOTE            # words of the Amendment's clause 1 (it replaces the lease's clause 3.1)
OLD_ONLY = FS.OLD_ONLY
NO_WORDS = "Meets. Clause 3.1 states the term."


@pytest.fixture(autouse=True)
def _later_effect_report(monkeypatch):
    """S42: these tests are of the in-force switch alone. CRISSA_FILL_LATER_EFFECT now ships 1 (an unjudged pair does not stand); they mean 'report'."""
    monkeypatch.setenv("CRISSA_FILL_LATER_EFFECT", "report")


def _res(home, monkeypatch, shown, quote, mode="1", amend=None):
    IFS._prep(monkeypatch, shown, mode)
    rec, draft = IFS._record(home, monkeypatch, amend or IFS.AMEND_TXT, quote=quote)
    return review_call.check(rec, draft, roots=[home / "documents", home]), rec


def _f3(res):
    return [w for w in res["why"] if w.get("field") == "finding_3"] if isinstance(res["why"], list) else [w for w in res["why"].values() if w.get("field") == "finding_3"]


# ------------------------------------------------------------------ 1. the false hold
def test_on_a_quotation_of_the_paired_later_clause_proves_the_row(home, monkeypatch):
    res, _rec = _res(home, monkeypatch, "1", NEW_QUOTE)
    assert [w for w in _f3(res) if w["kind"] == "NO QUOTE"] == []
    assert res["flags"] == []                                       # and the in-force hold does not name a row that quotes the later clause


def test_off_the_same_row_is_held_no_quote_as_before(home, monkeypatch):
    res, _rec = _res(home, monkeypatch, "0", NEW_QUOTE)
    assert [w["kind"] for w in _f3(res)] == ["NO QUOTE"]
    assert any("the words of clause 3.1 that decide the row's subject, letter for letter (lease.docx, line" in x for x in res["fixes"])


def test_on_the_proof_stays_strict_words_of_another_clause_of_the_later_document_do_not_count(home, monkeypatch):
    amend = IFS.AMEND_TXT + ["2. Parking. Tenant may park four (4) vehicles in the garage at no charge."]
    q = 'Meets. Clause 3.1: "Tenant may park four (4) vehicles in the garage at no charge".'
    res, _rec = _res(home, monkeypatch, "1", q, amend=amend)
    assert [w["kind"] for w in _f3(res)] == ["NO QUOTE"]


def test_on_a_made_up_quotation_is_still_a_misquote(home, monkeypatch):
    q = 'Meets. Clause 3.1: "the initial term is nine (9) years from the Go-Live Date".'
    res, _rec = _res(home, monkeypatch, "1", q)
    assert [w["kind"] for w in _f3(res)] == ["MISQUOTE"]


def test_on_a_row_with_no_quotation_gets_a_fix_line_that_names_the_later_clause_too(home, monkeypatch):
    res, _rec = _res(home, monkeypatch, "1", NO_WORDS)
    assert [w["kind"] for w in _f3(res)] == ["NO QUOTE"]
    line = next(x for x in res["fixes"] if x.startswith("finding_3:"))
    assert "clause 3.1" in line and "clause 1 of amend.docx" in line and "a later document" in line


def test_off_the_no_quote_fix_line_is_the_line_of_before(home, monkeypatch):
    res, _rec = _res(home, monkeypatch, "0", NO_WORDS)
    line = next(x for x in res["fixes"] if x.startswith("finding_3:"))
    import re
    n = re.search(r"\(lease\.docx, line (\d+)\)", line).group(1)
    assert line == ("finding_3: give the clause number and, between double quotation marks, the words of clause 3.1 that decide the row's "
                    "subject, letter for letter (lease.docx, line %s), then what they mean; where no clause deals with the subject, say what was "
                    "searched and quote what that clause does cover; then fill again under a new name" % n)


def test_on_a_row_that_quotes_only_the_replaced_clause_is_named_in_the_record_and_not_held(home, monkeypatch):
    res, _rec = _res(home, monkeypatch, "1", OLD_ONLY, mode="0")
    assert _f3(res) == [] and res["flags"] == []
    assert res["quote_seen"]["old_only_paired"] == [{"field": "finding_3", "clause": "3.1", "file": "lease.docx", "later": "amend.docx", "later_clause": "1"}]


def test_off_the_record_has_no_old_only_field_and_a_row_that_quotes_the_later_clause_is_not_named(home, monkeypatch):
    res, _rec = _res(home, monkeypatch, "0", OLD_ONLY, mode="0")
    assert "old_only_paired" not in res["quote_seen"]
    res, _rec = _res(home, monkeypatch, "1", NEW_QUOTE, mode="0")
    assert "old_only_paired" not in res["quote_seen"]


def test_on_the_report_only_in_force_note_is_still_made_for_a_row_that_quotes_only_the_old_clause(home, monkeypatch):
    res, _rec = _res(home, monkeypatch, "1", OLD_ONLY, mode="report")
    assert res["quote_in_force_would"] == ["finding_3"] and res["flags"] == []


# ------------------------------------------------------------------ 2. the wrong pairing: the real clauses of r52B2-lease-3
LEASE_R52 = IFS._doc("02_office_lease_invented.docx", [
    "OFFICE LEASE",
    'Between Saltmarsh Lantern Properties LP ("Landlord") and Quillfeather Mapworks LLC ("Tenant"). Dated 12 March 2021.',
    "3. Term",
    "3.3 Renewal option. Landlord must receive that notice not earlier than twelve (12) months and not later than nine (9) months before the Expiration Date.",
    "5. Operating Expenses",
    "5.1 For each calendar year after the Base Year, Tenant will pay Tenant's Share of the amount by which Operating Expenses for that year are more than Operating Expenses for the Base Year.",
    "5.4 For the purpose of Section 5.1, Controllable Operating Expenses for a calendar year will not be treated as exceeding the preceding calendar year by more than four percent (4%).",
    "15. Condemnation",
    "15.1 If the whole Premises are taken, this Lease ends."])
AMEND_R52 = IFS._doc("03_first_amendment_to_lease_invented.docx", [
    "FIRST AMENDMENT TO OFFICE LEASE",
    'Between Saltmarsh Lantern Properties LP ("Landlord") and Quillfeather Mapworks LLC ("Tenant"). Dated 9 September 2024 (the "Amendment Date").',
    "Background",
    'A. Landlord and Tenant are the parties to an Office Lease dated 12 March 2021 (the "Lease") for Suite 1400 in Lantern Wharf Tower.',
    "Agreed terms",
    "5. Renewal option. Section 3.3 of the Lease is deleted and replaced with the following: \"3.3 Renewal option. Landlord must receive that notice not earlier than eighteen (18) months and not later than twelve (12) months before the Expiration Date.\"",
    "6. Early termination. Section 3.5 of the Lease (Early termination by Tenant) is deleted. Tenant has no right to end the Lease before the Expiration Date, except under Article 14 (Casualty) and Article 15 (Condemnation) of the Lease.",
    "7. Operating Expenses. For periods on and after 1 August 2026, \"Base Year\" means calendar year 2026. Section 5.4 of the Lease (the limit on Controllable Operating Expenses) continues to apply."])
UNITS_R52 = LEASE_R52 + AMEND_R52


def test_names_clause_is_a_whole_label_match():
    t7 = "Section 5.4 of the Lease (the limit on Controllable Operating Expenses) continues to apply."
    assert ifs.names_clause(t7, "5.4") is True
    assert ifs.names_clause(t7, "5") is False                      # the lease's article 5 is not 5.4
    assert ifs.names_clause(t7, "5.4.1") is False
    assert ifs.names_clause("Section 5.1 applies", "5") is False and ifs.names_clause("Section 15 applies", "5") is False
    assert ifs.names_clause("Section 3.5 applies", "3.3") is False and ifs.names_clause("Section 3.3 applies", "3.3") is True
    assert ifs.names_clause("Section 3 applies", "3.3") is False   # the parent's number does not name the sub-clause either
    assert ifs.names_clause("Articles 14 and clause 15 of the Lease", "15") is True


def test_the_amendments_clause_7_does_not_stand_as_naming_the_bare_article_5_and_the_real_clause_5_4_is_still_paired():
    spans, dates, heads = ifs.context(UNITS_R52)
    assert ifs.changers(spans, dates, heads, "02_office_lease_invented.docx", "5") == []
    assert [(c["later"][:2], c["clause"]) for c in ifs.changers(spans, dates, heads, "02_office_lease_invented.docx", "5.4")] == [("03", "7")]
    assert [c["clause"] for c in ifs.changers(spans, dates, heads, "02_office_lease_invented.docx", "3.3")] == ["5"]
    assert [c["clause"] for c in ifs.changers(spans, dates, heads, "02_office_lease_invented.docx", "15")] == ["6"]      # clause 6 writes 'Article 15': the whole label


def test_the_check_reads_the_same_whole_label():
    spans, dates, heads = ifs.context(UNITS_R52)
    assert review_call.in_force_hit([("02_office_lease_invented.docx", "5")], dates, spans, heads) is None
    hit = review_call.in_force_hit([("02_office_lease_invented.docx", "5.4")], dates, spans, heads)
    assert (hit["clause"], hit["later"], hit["later_clause"]) == ("5.4", "03_first_amendment_to_lease_invented.docx", "7")
    # as before without heads: the prefix match is the one of before
    old = review_call.in_force_hit([("02_office_lease_invented.docx", "5")], dates, spans)
    assert old is not None and old["later"] == "03_first_amendment_to_lease_invented.docx"


def test_the_block_of_a_row_that_points_to_article_5_has_no_amendment_clause_first():
    rows = [{"title": "Operating expenses", "printed": ["Operating expenses"]}]
    check = IFS._sheet("07_checklist.xlsx", [["#", "Checklist item", "Firm's standard position", "Where to look"],
                                             ["1", "Operating expenses", "Increase capped", "Clause 5"]])
    res = helpers_call.clause_whole(rows, UNITS_R52 + check, [], ["03_first_amendment_to_lease_invented.docx", "02_office_lease_invented.docx"], in_force=True)
    labels = [(b["file"][:2], b["label"], b["kind"]) for b in res["rows"][0]["blocks"]]
    assert ("03", "7", "changer") not in labels and labels[0][:2] == ("02", "5")


# ------------------------------------------------------------------ 3. the cap
def _plain_labels(res):
    return [[(b["file"], b["label"]) for b in r["blocks"] if b["kind"] != "changer"] for r in res["rows"]]


def _sizes():
    off = IFS._whole(False)
    on = IFS._whole(True)
    plain = sum(len(b["text"]) for r in off["rows"] for b in r["blocks"])
    return off, on, plain


def test_the_ask_cap_drops_whole_pairs_from_the_end_and_no_plain_clause_is_lost_to_a_pair():
    off, on, plain = _sizes()
    texts = {(b["file"], b["label"]): len(b["text"]) for r in on["rows"] for b in r["blocks"]}
    a10, a5 = texts[("03_first_amendment.docx", "10")], texts[("03_first_amendment.docx", "5")]
    cap = plain + a10 + (a5 - 1)                                   # the pair of row 1 fits; the pair of row 2 is one character short
    res = IFS._whole(True, ask_chars=cap)
    assert _plain_labels(res) == _plain_labels(off)                # every clause the plain block shows is shown
    assert [(b["file"][:2], b["label"]) for b in res["rows"][0]["blocks"]] == [("03", "10"), ("02", "22.1")]
    assert [(b["file"][:2], b["label"]) for b in res["rows"][1]["blocks"]] == [("02", "3.3")]
    assert [(x["label"], x["kind"]) for x in res["rows"][1]["dropped"]] == [("5", "changer")]
    assert "note" not in res["rows"][1]["blocks"][0]               # no bracket points to a clause that is not shown
    assert res["cut"] is True and res["chars"] <= cap
    for r in res["rows"]:                                          # never a clause cut in the middle
        for b in r["blocks"]:
            assert b["text"] == next(c["text"] for rr in on["rows"] for c in rr["blocks"] if (c["file"], c["label"]) == (b["file"], b["label"]))


def test_the_text_says_how_many_later_clauses_are_not_shown_in_one_plain_line():
    off, on, plain = _sizes()
    texts = {(b["file"], b["label"]): len(b["text"]) for r in on["rows"] for b in r["blocks"]}
    cap = plain + texts[("03_first_amendment.docx", "10")] + texts[("03_first_amendment.docx", "5")] - 1
    out = job_chain._whole_text({}, IFS._whole(True, ask_chars=cap))
    assert out.count("later clause") == 1 and "1 later clause not shown" in out
    assert "[not shown, past the size limit" not in out
    cap0 = plain + 1
    out0 = job_chain._whole_text({}, IFS._whole(True, ask_chars=cap0))
    assert "2 later clauses not shown" in out0


def test_a_block_that_fits_has_no_such_line_and_the_off_block_is_the_block_of_before():
    assert "later clause" not in job_chain._whole_text({}, IFS._whole(True))
    plain = helpers_call.clause_whole(IFS.ROWS, IFS.UNITS + IFS.CHECK, [], IFS.ORDER)
    assert json.dumps(IFS._whole(False, ask_chars=200), sort_keys=True) == json.dumps(
        helpers_call.clause_whole(IFS.ROWS, IFS.UNITS + IFS.CHECK, [], IFS.ORDER, ask_chars=200), sort_keys=True)
    assert all(b["kind"] != "changer" for r in plain["rows"] for b in r["blocks"])


def test_the_r52_cap_case_the_estoppel_and_default_rows_keep_their_own_clauses():
    """r52B2-lease-3 job-3: pairs of the first rows used the 12,000 characters and the last rows lost 9.3, 20.1, 22.2, 22.3. Shape of it:
    a long pair early, plain clauses late."""
    big = "x " * 300
    lease = IFS._doc("L.docx", ["OFFICE LEASE", "Dated 12 March 2021.", "3. Term", "3.3 Renewal. " + big, "9. Estoppel", "9.3 Within ten days. one two three.", "20. Default", "20.1 A default is. four five six."])
    amend = IFS._doc("A.docx", ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 9 September 2024 to the Office Lease dated 12 March 2021.", "5. Section 3.3 of the Lease is replaced: " + big])
    check = IFS._sheet("C.xlsx", [["#", "Item", "Standard", "Where"], ["1", "Renewal", "std", "Clause 3.3"], ["2", "Estoppel", "std", "Clause 9.3"], ["3", "Default", "std", "Clause 20.1"]])
    rows = [{"title": "Renewal", "printed": ["Renewal"]}, {"title": "Estoppel", "printed": ["Estoppel"]}, {"title": "Default", "printed": ["Default"]}]
    units = lease + amend + check
    off = helpers_call.clause_whole(rows, units, [], ["A.docx", "L.docx"], ask_chars=700)
    on = helpers_call.clause_whole(rows, units, [], ["A.docx", "L.docx"], ask_chars=700, in_force=True)
    assert [[b["label"] for b in r["blocks"]] for r in off["rows"]] == [["3.3"], ["9.3"], ["20.1"]]
    assert [[b["label"] for b in r["blocks"] if b["kind"] != "changer"] for r in on["rows"]] == [["3.3"], ["9.3"], ["20.1"]]
    assert [x["label"] for x in on["rows"][0]["dropped"]] == ["5"]
