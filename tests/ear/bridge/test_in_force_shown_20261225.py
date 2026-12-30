"""12-25 (build 31 wave 11, S8 in-force-shown). Invented text only; a stand-in brain, no port, no rehearsal folder read (values are copied).
The fault, counted on the stored r35 / r34a records: nothing tells the fill or the fix round which text is in force. The whole-clause block
gives a row the clause it points to by NUMBER, so a lease's notice clause 22.1, changed by an amendment under the amendment's own clause 10,
never showed the amendment's clause (and the amendment's clause 6, which names 3.5, showed only by a lucky equal number); the in-force
check named lease row 12 because a landlord's LETTER says 'Section 17.1 of the Lease'.
ONE switch, CRISSA_FILL_IN_FORCE_SHOWN (code default 0): the later document's clause that names the pointed clause stands first, with a
bracket of facts; the check's reason and fix line name that clause; a later document counts only when its opening lines tie it to the earlier
one (its date or its title). 0 = every ask and the check as before, to the character."""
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
import test_review_loop_20261214 as RL  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, in_force_shown as ifs, job_chain, review_call  # noqa: E402

SW = "CRISSA_FILL_IN_FORCE_SHOWN"


def _doc(name, lines):
    return [{"file": name, "place": "line %d" % (i * 2 + 1), "text": t} for i, t in enumerate(lines)]


def _sheet(name, rows):
    out = []
    for r, cells in enumerate(rows, 1):
        for c, t in enumerate(cells):
            out.append({"file": name, "place": "Sheet1!%s%d" % ("ABCDEF"[c], r), "text": t})
    return out


# values copied from the stored lease matter (r34a-lease-1; invented): the lease, the First Amendment, the landlord's letter, the memorandum
LEASE = _doc("02_office_lease.docx", [
    "OFFICE LEASE",
    'Between Saltmarsh Lantern Properties LP ("Landlord") and Quillfeather Mapworks LLC ("Tenant"). Dated 12 March 2021.',
    "Landlord leases the Premises to Tenant, and Tenant takes the Premises from Landlord, on the terms of this Lease.",
    "3. Term",
    "3.2 The Commencement Date is the day Landlord delivers possession.",
    "3.3 Renewal option. Landlord must receive that notice not earlier than twelve (12) months and not later than nine (9) months before the Expiration Date.",
    "3.5 Early termination by Tenant. Tenant may end this Lease by giving Landlord not less than twelve (12) months' written notice.",
    "5.4 Controllable Operating Expenses may not increase by more than four percent a year.",
    "17.1 Within ten (10) days after receiving Landlord's written request, Tenant will sign and deliver to Landlord a certificate.",
    "22.1 A notice sent only by email is not effective."])
AMEND = _doc("03_first_amendment.docx", [
    "FIRST AMENDMENT TO OFFICE LEASE",
    'Between Saltmarsh Lantern Properties LP ("Landlord") and Quillfeather Mapworks LLC ("Tenant"). Dated 9 September 2024 (the "Amendment Date").',
    "Background",
    'A. Landlord and Tenant are the parties to an Office Lease dated 12 March 2021 (the "Lease") for Suite 1400 in Lantern Wharf Tower.',
    "Agreed terms",
    "1. Definitions. Words defined in the Lease have the same meaning in this Amendment.",
    "4.1 Base Rent before the Extension Term. Tenant will pay Base Rent for the Expansion Premises at the same annual rate that applies under Section 4.1 of the Lease.",
    "4.2 Base Rent for the Extension Term. This table replaces the table in Section 4.1 of the Lease for that period.",
    "4.3 Section 4.2 of the Lease (Rent Commencement Date) does not apply to the Extension Term.",
    '5. Renewal option. Section 3.3 of the Lease is deleted and replaced with the following: "3.3 Renewal option. Landlord must receive that notice '
    'not earlier than eighteen (18) months and not later than twelve (12) months before the Expiration Date."',
    "6. Early termination. Section 3.5 of the Lease (Early termination by Tenant) is deleted.",
    "7. Operating Expenses. For periods on and after 1 August 2026, Base Year means calendar year 2026. Section 5.4 of the Lease continues to apply.",
    "10. Landlord's address for notices. The address for notices to Landlord in Section 22.1 of the Lease is replaced with: Asset Management, 9th Floor."])
LETTER = _doc("05_landlord_letter.txt", [
    "LANTERN WHARF TOWER - MANAGEMENT OFFICE (invented)",
    "Date: 9 December 2026",
    "To: Quillfeather Mapworks LLC, Suites 1400 and 1450",
    "Subject: 2027 rent statement, renewal reminder and lender's certificate",
    "Dear Ms Brennecke-Mwangi,",
    "1. 2027 rent statement. I enclose the rent statement for calendar year 2027.",
    "2. Renewal reminder. We remind you that your option to renew under Section 3.3 of the Lease must be exercised by written notice.",
    "3. Lender's certificate. This letter is Landlord's written request under Section 17.1 of the Lease."])
MEMO = _doc("04_commencement_memorandum.pdf", [
    "COMMENCEMENT DATE MEMORANDUM",
    "Lantern Wharf Tower, Suite 1400. Signed under Section 3.2 of the Office Lease dated 12 March 2021 between Landlord and Tenant.",
    "Date of this memorandum: 20 July 2021.",
    "1. Possession. Landlord delivered possession on 19 July 2021.",
    "2. Commencement Date. The Commencement Date is 19 July 2021."])
UNITS = LEASE + AMEND + LETTER + MEMO


@pytest.fixture(autouse=True)
def _later_effect_report(monkeypatch):
    """S42: these tests are of the in-force switch alone. CRISSA_FILL_LATER_EFFECT now ships 1 (an unjudged pair does not stand); they mean 'report'."""
    monkeypatch.setenv("CRISSA_FILL_LATER_EFFECT", "report")


def _ctx(units=UNITS):
    return ifs.context(units)


# ------------------------------------------------------------------ the switch
def test_the_switch_reads_and_its_code_default_is_one():
    assert ifs.on({}) is True and ifs.on({SW: "0"}) is False
    assert ifs.on({SW: "1"}) is True and ifs.on({SW: "on"}) is True


def test_the_switch_ships_at_one_with_a_why():
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"][SW] == "1" and len(cfg["why"][SW]) > 200


# ------------------------------------------------------------------ the one reading of 'a later document names this clause'
def test_the_amendments_own_clause_that_names_a_lease_clause_is_found_under_its_own_number():
    spans, dates, heads = _ctx()
    got = {(c["later"], c["clause"]) for c in ifs.changers(spans, dates, heads, "02_office_lease.docx", "22.1")}
    assert got == {("03_first_amendment.docx", "10")}
    for lab, later_clause in (("3.3", "5"), ("3.5", "6"), ("5.4", "7")):
        assert {(c["later"], c["clause"]) for c in ifs.changers(spans, dates, heads, "02_office_lease.docx", lab) if c["later"].startswith("03")} == {
            ("03_first_amendment.docx", later_clause)}


def test_a_letter_that_names_a_clause_of_the_lease_is_no_later_document_of_it():
    """The stored false flag: lease row 12 (17.1) was named because the landlord's letter says 'Section 17.1 of the Lease'."""
    spans, dates, heads = _ctx()
    assert ifs.changers(spans, dates, heads, "02_office_lease.docx", "17.1") == []
    assert [c["later"] for c in ifs.changers(spans, dates, heads, "02_office_lease.docx", "3.3")] == ["03_first_amendment.docx"]   # not the letter's clause 2
    assert not ifs.ties("05_landlord_letter.txt", "02_office_lease.docx", heads, dates)
    assert ifs.ties("03_first_amendment.docx", "02_office_lease.docx", heads, dates)


def test_a_document_ties_by_the_earlier_ones_date_or_by_its_title_and_never_by_a_one_word_title():
    spans, dates, heads = _ctx()
    assert ifs.ties("04_commencement_memorandum.pdf", "02_office_lease.docx", heads, dates)           # it writes the lease's date (it names 3.2 only)
    dated = {"a.docx": (2021, 3, 12), "b.docx": (2024, 9, 9)}
    by_title = {"a.docx": ["OFFICE LEASE", "Dated 12 March 2021"], "b.docx": ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 9 September 2024"]}
    assert ifs.ties("b.docx", "a.docx", by_title, dated)                                                # the title is in the later one's title
    one_word = {"a.docx": ["LEASE", "Dated 12 March 2021"], "b.docx": ["A NOTE ABOUT THE LEASE", "Dated 9 September 2024"]}
    assert not ifs.ties("b.docx", "a.docx", one_word, dated)
    assert not ifs.ties("b.docx", "a.docx", {"a.docx": ["OFFICE LEASE"], "b.docx": []}, dated)          # no opening lines: no tie


def test_a_banner_printed_on_every_document_is_no_title():
    heads = {"a.pdf": ["100 % INVENTED", "OFFICE LEASE"], "b.pdf": ["100 % INVENTED", "A LETTER"]}
    assert ifs._own_title("a.pdf", heads) == "OFFICE LEASE"


def test_only_a_later_dated_document_is_a_changer():
    spans, dates, heads = _ctx()
    assert ifs.changers(spans, dates, heads, "03_first_amendment.docx", "22.1") == []                   # nothing later than the amendment ties to it and names 22.1


# ------------------------------------------------------------------ the check
def test_in_force_hit_as_before_without_heads_and_with_the_letter_out_with_them():
    spans, dates, heads = _ctx()
    old = review_call.in_force_hit([("02_office_lease.docx", "17.1")], dates, spans)
    assert old == {"file": "02_office_lease.docx", "clause": "17.1", "later": "05_landlord_letter.txt"}        # the false flag, as stored
    assert review_call.in_force_hit([("02_office_lease.docx", "17.1")], dates, spans, heads) is None
    new = review_call.in_force_hit([("02_office_lease.docx", "22.1")], dates, spans, heads)
    assert new == {"file": "02_office_lease.docx", "clause": "22.1", "later": "03_first_amendment.docx", "later_clause": "10"}
    assert review_call.in_force_hit([("02_office_lease.docx", "22.1")], dates, spans) == {
        "file": "02_office_lease.docx", "clause": "22.1", "later": "03_first_amendment.docx"}            # as before: no extra key


LEASE_TXT = ["OFFICE LEASE", "Dated 1 March 2024",
             "3. Term and Renewal",
             "3.1 This Lease continues for an initial term of three (3) years from the Go-Live Date.",
             "4. Rent", "4.1 Base rent is thirty-seven dollars per square foot a year, payable monthly in advance."]
AMEND_TXT = ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 1 September 2025",
             "A. Landlord and Tenant are the parties to an Office Lease dated 1 March 2024 (the \"Lease\").",
             "1. Section 3.1 of the Lease is deleted and replaced: the initial term is five (5) years from the Go-Live Date."]
LETTER_TXT = ["MANAGEMENT OFFICE LETTER", "Date: 9 December 2026", "Dear Tenant,",
              "1. As a courtesy we remind you of the renewal terms in Section 3.1 of the Lease."]


def _record(h, monkeypatch, amend_lines, letter=False, quote=FS.OLD_ONLY):
    monkeypatch.setattr(FS, "AMEND_TXT", amend_lines)
    rec, draft = FS._lease_record(h, quote)
    if letter:
        (h / "documents" / "letter.txt").write_text("\n".join(LETTER_TXT), encoding="utf-8")
        rec["reads"].insert(2, {"kind": "read", "path": str(h / "documents" / "letter.txt")})
    return rec, draft


def _prep(monkeypatch, shown="0", mode="1"):
    FS._clean(monkeypatch)
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_IN_FORCE", mode)
    monkeypatch.setenv(SW, shown)
    monkeypatch.setenv("CRISSA_FILL_LATER_EFFECT", "report")      # S42: these tests are of the in-force switch alone; the later-effect switch ships 1 and is set apart
    monkeypatch.setattr(FS, "LEASE_TXT", LEASE_TXT)


def test_off_the_held_reason_and_the_fix_line_are_the_words_of_before(home, monkeypatch):
    _prep(monkeypatch, "0")
    rec, draft = _record(home, monkeypatch, AMEND_TXT)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    f = next(x for x in res["flags"] if "finding_3" in x)
    assert f == "QUOTE NOT IN FORCE: finding_3 quotes only lease.docx for clause 3.1, and amend.docx, a later document, names that clause"
    assert any(x == ("finding_3: clause 3.1 is named by amend.docx, a later document: read what amend.docx says of it and quote the words that govern today "
                     "(or say in plain words that lease.docx still governs); then fill again under a new name") for x in res["fixes"])
    why = next(w for w in res["why"] if w.get("kind") == review_call.IN_FORCE_KIND)
    assert "later_clause" not in why


def test_on_the_held_reason_and_the_fix_line_name_the_later_documents_own_clause_and_date(home, monkeypatch):
    _prep(monkeypatch, "1")
    rec, draft = _record(home, monkeypatch, AMEND_TXT)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    f = next(x for x in res["flags"] if "finding_3" in x)
    assert "clause 1 of amend.docx, a later document, names that clause" in f
    assert any("named by clause 1 of amend.docx, a later document dated 1 September 2025" in x for x in res["fixes"])
    why = next(w for w in res["why"] if w.get("kind") == review_call.IN_FORCE_KIND)
    assert (why["later"], why["later_clause"]) == ("amend.docx", "1")


def test_in_report_mode_the_record_and_the_note_carry_the_later_clause_and_nothing_is_held(home, monkeypatch):
    _prep(monkeypatch, "1", "report")
    rec, draft = _record(home, monkeypatch, AMEND_TXT)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert res["flags"] == []
    r = res["quote_in_force_reasons"][0]
    assert (r["clause"], r["file"], r["later"], r["later_clause"]) == ("3.1", "lease.docx", "amend.docx", "1")
    assert any("clause 3.1 of lease.docx is named by clause 1 of amend.docx" in n for n in res["notes"])


def test_off_the_report_record_has_no_later_clause(home, monkeypatch):
    _prep(monkeypatch, "0", "report")
    rec, draft = _record(home, monkeypatch, AMEND_TXT)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert set(res["quote_in_force_reasons"][0]) == {"field", "clause", "file", "later"}


def test_a_letter_that_names_the_clause_is_named_off_and_not_on(home, monkeypatch):
    _prep(monkeypatch, "0", "report")
    rec, draft = _record(home, monkeypatch, [AMEND_TXT[0], AMEND_TXT[1], "1. Parking is unchanged."], letter=True)
    off = review_call.check(rec, draft, roots=[home / "documents", home])
    assert off["quote_in_force_would"] == ["finding_3"] and off["quote_in_force_reasons"][0]["later"] == "letter.txt"
    monkeypatch.setenv(SW, "1")
    rec, draft = _record(home, monkeypatch, [AMEND_TXT[0], AMEND_TXT[1], "1. Parking is unchanged."], letter=True)
    on = review_call.check(rec, draft, roots=[home / "documents", home])
    assert on["quote_in_force_would"] == [] and on["flags"] == []


def test_a_true_amendment_is_still_named_beside_a_letter_that_names_the_same_clause(home, monkeypatch):
    _prep(monkeypatch, "1", "report")
    rec, draft = _record(home, monkeypatch, AMEND_TXT, letter=True)
    res = review_call.check(rec, draft, roots=[home / "documents", home])
    assert res["quote_in_force_would"] == ["finding_3"] and res["quote_in_force_reasons"][0]["later"] == "amend.docx"


# ------------------------------------------------------------------ the block of the first fill and of the fix round
CHECK = _sheet("07_checklist.xlsx", [["#", "Checklist item", "Firm's standard position", "Where to look"],
                                     ["1", "Notices", "Email is an accepted way to give notice", "Clause 22.1"],
                                     ["2", "Renewal option", "Renewal notice up to 9 months before the term ends", "Clause 3.3"],
                                     ["3", "Estoppel", "At least 10 Business Days to answer", "Clause 17.1"]])
ROWS = [{"title": "Notices", "printed": ["Notices", "Email is an accepted way to give notice"]},
        {"title": "Renewal option", "printed": ["Renewal option", "Renewal notice up to 9 months before the term ends"]},
        {"title": "Estoppel", "printed": ["Estoppel", "At least 10 Business Days to answer"]}]
ORDER = ["05_landlord_letter.txt", "03_first_amendment.docx", "04_commencement_memorandum.pdf", "02_office_lease.docx"]      # the newest first


def _whole(in_force, order=ORDER, **kw):
    return helpers_call.clause_whole(ROWS, UNITS + CHECK, [], order, in_force=in_force, **kw)


def test_off_the_block_is_the_block_of_before_to_the_character():
    plain = helpers_call.clause_whole(ROWS, UNITS + CHECK, [], ORDER)
    assert json.dumps(_whole(False), sort_keys=True) == json.dumps(plain, sort_keys=True)
    assert all(b["kind"] != "changer" and "note" not in b for r in plain["rows"] for b in r["blocks"])
    assert [(b["file"], b["label"]) for b in plain["rows"][0]["blocks"]] == [("02_office_lease.docx", "22.1")]      # the stored fault: the amendment's clause 10 never shown


def test_on_the_amendments_clause_10_stands_first_and_the_lease_clause_after_it_each_with_a_bracket_of_facts():
    res = _whole(True)
    notices = res["rows"][0]["blocks"]
    assert [(b["file"], b["label"], b["kind"]) for b in notices] == [("03_first_amendment.docx", "10", "changer"), ("02_office_lease.docx", "22.1", "clause")]
    assert notices[0]["note"] == "[names clause 22.1 of 02_office_lease.docx, dated 12 March 2021; this is clause 10 of a later document, dated 9 September 2024]"
    assert notices[1]["note"] == "[named by clause 10 of 03_first_amendment.docx, dated 9 September 2024, a later document]"
    assert "Section 22.1 of the Lease is replaced" in notices[0]["text"] and "22.1" in res["shown"]["02_office_lease.docx"]
    assert "10" in res["shown"]["03_first_amendment.docx"]


def test_the_row_of_the_false_flag_gets_no_letter_block_and_a_renewal_gets_the_amendment_not_the_letter():
    res = _whole(True)
    assert [(b["file"], b["label"]) for b in res["rows"][2]["blocks"]] == [("02_office_lease.docx", "17.1")]
    assert [(b["file"], b["label"]) for b in res["rows"][1]["blocks"]] == [("03_first_amendment.docx", "5"), ("02_office_lease.docx", "3.3")]


def test_the_row_cap_holds_and_what_it_drops_is_listed():
    res = _whole(True, row_chars=160)
    row = res["rows"][0]
    assert sum(len(b["text"]) for b in row["blocks"]) <= 160 and [b["label"] for b in row["blocks"]] == ["22.1"]
    assert [(x["label"], x["kind"]) for x in row["dropped"]] == [("10", "changer")]      # S27: the pair is dropped whole from the end; the clause the plain block shows stays
    assert "note" not in row["blocks"][0]


def test_the_whole_text_prints_the_bracket_before_each_clause_and_is_as_before_without_one():
    d = {}
    on = job_chain._whole_text(d, _whole(True))
    assert "DOCUMENT 03_first_amendment.docx\n[names clause 22.1 of 02_office_lease.docx, dated 12 March 2021; this is clause 10 of a later document, dated 9 September 2024] 10. Landlord's address" in on
    assert on.index("clause 10 of a later document") < on.index("[named by clause 10 of 03_first_amendment.docx")
    assert on.index("DOCUMENT 03_first_amendment.docx") < on.index("DOCUMENT 02_office_lease.docx")
    off = job_chain._whole_text(d, _whole(False))
    assert "[names clause" not in off and "[named by clause" not in off


# ------------------------------------------------------------------ the fix ask
DOCS = {"docs": [
    {"file": "02_office_lease.docx", "head": ["OFFICE LEASE", "Dated 12 March 2021."],
     "clauses": [{"label": "22.1", "text": "22.1 A notice sent only by email is not effective."}, {"label": "10", "text": "10. Operating expenses are shared."}]},
    {"file": "03_first_amendment.docx", "head": ["FIRST AMENDMENT TO OFFICE LEASE", "Dated 9 September 2024."],
     "clauses": [{"label": "10", "text": "10. Landlord's address for notices. The address for notices to Landlord in Section 22.1 of the Lease is replaced with: Asset Management."}]}]}
HELD14 = {"clause_14": "Section 22.1", "finding_14": "Section 22.1 \"A notice sent only by email is not effective\". Does not meet the standard."}
REASON14 = {"kind": review_call.IN_FORCE_KIND, "field": "finding_14", "says": "the only quotation is from 02_office_lease.docx, which 03_first_amendment.docx may change at clause 22.1",
            "where": "02_office_lease.docx", "later": "03_first_amendment.docx", "later_clause": "10"}


def test_the_fix_ask_shows_the_later_clause_first_when_the_check_named_it(monkeypatch):
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "1")
    monkeypatch.setenv(SW, "1")
    out = job_chain._row_clause_lines(DOCS, HELD14, "finding_14", REASON14).splitlines()
    assert out[0].startswith("  Clause 10 reads (") and "03_first_amendment.docx" in out[0] and "Section 22.1 of the Lease is replaced" in out[0]
    assert any(x.startswith("  Clause 22.1 reads (") for x in out[1:])
    assert not any("Operating expenses" in x for x in out[:1])


def test_off_the_fix_ask_lines_are_the_lines_of_before(monkeypatch):
    monkeypatch.setenv("CRISSA_FIX_ROWS_SOURCES", "1")
    monkeypatch.setenv(SW, "0")
    out = job_chain._row_clause_lines(DOCS, HELD14, "finding_14", REASON14)
    assert out.splitlines()[0].startswith("  Clause 22.1 reads (") and "Landlord's address" not in out


# ------------------------------------------------------------------ the whole job: the switch off or on with one document moves nothing
def test_the_scenario_asks_with_the_switch_at_zero_or_one_and_one_document_are_the_golden_asks(law, monkeypatch):
    monkeypatch.setenv(SW, "0")
    gold = json.loads(RB.GOLDEN.read_text())
    assert json.loads(json.dumps(RB._scenario(law, monkeypatch), sort_keys=True)) == gold
    monkeypatch.setenv(SW, "1")
    assert json.loads(json.dumps(RB._scenario(law, monkeypatch), sort_keys=True)) == gold          # one document: no later document, not one character moves
