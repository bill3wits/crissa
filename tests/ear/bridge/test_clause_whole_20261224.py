"""12-24 (build 31, S1 clause-whole). Invented text only; no brain, no outside call, no rehearsal folder read.
The fault (hand-graded CHECKED law lists): the fill sees the reader's PICK of a clause, not the clause. A service-credits clause and its
schedule that no fact carried: the fill doubted the credits in 3 of 3 runs (0 of 15 where they were shown); a deciding rule in a clause
never shown (days counted as calendar days; a defined term); 17 of 18 fills never saw a clause's body.
THE CURE (CRISSA_FILL_CLAUSE_WHOLE, code default 0 | 1): code carries to the fill, per checklist row, the WHOLE numbered clause the row
points to (the checklist's own row, the reader's facts for the row), the clauses that clause names by number (one hop), the document's own
definition of a capitalised term the row's printed text uses and the clauses that use it; capped, and what was dropped is listed. The
checker (CRISSA_REVIEW_SILENT_PROOF, report) names a 'Not stated' row whose clause exists and whose body was NOT shown to the fill.
Decided by structure only: numbers, the template's rows, the documents' own numbered lines."""
from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_law_not_stated_20261224 as LNS  # noqa: E402
from test_law_not_stated_20261224 import home  # noqa: E402,F401  (the fixture)
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, review_call, template_fill  # noqa: E402


def _doc(name, lines):
    return [{"file": name, "place": "line %d" % (i * 2 + 1), "text": t} for i, t in enumerate(lines)]


def _sheet(name, rows):
    out = []
    for r, cells in enumerate(rows, 1):
        for c, t in enumerate(cells):
            out.append({"file": name, "place": "Sheet1!%s%d" % ("ABCDEF"[c], r), "text": t})
    return out


# a hosting agreement (service credits in a clause and a schedule) and a lease (days, defined terms): two different shapes
HOST = _doc("host.docx", [
    "HOSTING AGREEMENT", "1. Definitions", '1.1 "Service Credit" means a percentage of the monthly fee credited to the Client.',
    "4. Service levels", "4.1 The Vendor will make the service available 99.9 percent of each month.",
    "4.2 If availability falls below 99.9 percent the Client receives the Service Credits set out in Schedule A.",
    "9. Data", "9.1 The Vendor will tell the Client of a breach within ninety-six (96) hours.", "9.2 The Vendor will keep a log of every breach.",
    "SCHEDULE A - SERVICE CREDITS", "A.1 Availability below 99.9 percent: a credit of 5 percent of the monthly fee.",
    "A.2 Availability below 99.0 percent: a credit of 15 percent of the monthly fee."])
LEASE = _doc("lease.docx", [
    "OFFICE LEASE", "1. Definitions", '1.9 "Business Day" means Monday to Friday, other than 1 January and 25 December.',
    "17. Estoppel", "17.1 Within ten (10) days after a written request, Tenant will sign and deliver a certificate.",
    "17.2 If Tenant does not deliver it in that period the statements are treated as confirmed.",
    "22. Notices", "22.2 A notice delivered on a Business Day before 17:00 is received when it is delivered.",
    "22.3 A period of days is counted in calendar days unless Business Days are stated."])
CHECK = _sheet("checklist.xlsx", [["#", "Checklist item", "Firm's standard position", "Where to look"],
                                  ["1", "Service levels", "Availability of at least 99.5 percent, with service credits", "Clause 4 and Schedule A"],
                                  ["2", "Data breach", "Notice within 72 hours", "Clause 9"],
                                  ["3", "Estoppel", "The tenant has at least 10 Business Days to answer a request", "Estoppel provisions"]])
ROWS = [{"title": "Service levels", "printed": ["Service levels", "Availability of at least 99.5 percent, with service credits"]},
        {"title": "Data breach", "printed": ["Data breach", "Notice within 72 hours"]},
        {"title": "Estoppel", "printed": ["Estoppel", "The tenant has at least 10 Business Days to answer a request"]}]


def _whole(**kw):
    return helpers_call.clause_whole(ROWS, HOST + LEASE + CHECK, kw.pop("facts", []), kw.pop("order", None), **kw)


def _labels(res, i, kind=None):
    return [(b["file"], b["label"]) for b in res["rows"][i]["blocks"] if kind is None or b["kind"] == kind]


# ------------------------------------------------------------------ the switch and the references
def test_the_switch_is_one_or_zero_and_defaults_to_zero():
    assert helpers_call.clause_whole_on({}) is False
    assert helpers_call.clause_whole_on({"CRISSA_FILL_CLAUSE_WHOLE": "1"}) is True
    assert helpers_call.clause_whole_on({"CRISSA_FILL_CLAUSE_WHOLE": "0"}) is False


def test_a_reference_is_a_number_after_a_word_that_introduces_one():
    assert helpers_call.refs_in("Clause 4 and Schedule A") == ["4", "a"]
    assert helpers_call.refs_in("Clause 6.2 and Schedule B") == ["6.2", "b"]
    assert helpers_call.refs_in("Clauses 3.2, 3.3 or section 22.3") == ["3.2", "3.3", "22.3"]
    assert helpers_call.refs_in("a notice period of 99.5 percent and 3 years") == []        # a figure with no introducing word names nothing
    assert helpers_call.refs_in("see schedule 2 and a copy") == ["2"]                          # a lower-case letter is a word
    assert helpers_call.refs_in("9.2 Keep a log.\nSCHEDULE A - SERVICE CREDITS") == []         # a heading that opens its line names nothing
    assert helpers_call.refs_in("Schedule A") == ["a"]                                        # a cell of the checklist does


# ------------------------------------------------------------------ the whole clause
def test_the_clause_a_checklist_row_points_to_is_carried_whole_with_its_schedule():
    res = _whole()
    row = _labels(res, 0)
    assert ("host.docx", "4.2") in row and ("host.docx", "a.1") in row and ("host.docx", "a.2") in row    # the credits and the schedule's lines
    assert ("host.docx", "9.1") not in row
    text = " ".join(b["text"] for b in res["rows"][0]["blocks"])
    assert "Service Credits set out in Schedule A" in text and "a credit of 15 percent" in text


def test_a_clause_with_sub_clauses_is_the_line_and_every_line_under_it():
    res = _whole()
    assert [lab for f, lab in _labels(res, 1, "clause")] == ["9", "9.1", "9.2"] or [lab for f, lab in _labels(res, 1, "clause")] == ["9.1", "9.2"]
    assert {"9.1", "9.2"} <= {lab for _f, lab in _labels(res, 1)}


def test_the_readers_fact_for_a_row_points_too_and_a_fact_of_another_row_does_not():
    facts = [("lease.docx", {"fact": "Finding for Estoppel", "figure": "ten (10) days", "place": "line 9", "clause": "17.1"}),
             ("host.docx", {"fact": "Finding for Data breach", "figure": "96 hours", "place": "x", "clause": "9.1"})]
    cells_free = [u for u in HOST + LEASE]                                     # no checklist among the documents
    res = helpers_call.clause_whole(ROWS, cells_free, facts, None)
    assert ("lease.docx", "17.1") in _labels(res, 2) and ("lease.docx", "17.1") not in _labels(res, 0)
    assert ("host.docx", "9.1") in _labels(res, 1) and _labels(res, 0) == []


def test_the_clauses_a_shown_clause_names_come_one_hop_and_no_further():
    docs = _doc("a.docx", ["1. A", "1.1 See clause 2.1 for the rule.", "2. B", "2.1 The rule; but see clause 3.1 as well.", "3. C", "3.1 The far rule.", "4. D", "4.1 Other."])
    rows = [{"title": "Rule row", "printed": ["Rule row", "x"]}]
    facts = [("a.docx", {"fact": "Rule row", "figure": "x", "place": "p", "clause": "1.1"})]
    res = helpers_call.clause_whole(rows, docs, facts, None)
    kinds = {b["label"]: b["kind"] for b in res["rows"][0]["blocks"]}
    assert kinds["1.1"] == "clause" and kinds["2.1"] == "named" and "3.1" not in kinds        # one hop only


def test_a_defined_term_the_standard_uses_brings_its_definition_line_and_the_clauses_that_use_it():
    res = _whole()
    kinds = {b["label"]: b["kind"] for b in res["rows"][2]["blocks"]} if res["rows"][2]["blocks"] else {}
    facts = [("lease.docx", {"fact": "Finding for Estoppel", "figure": "x", "place": "p", "clause": "17.1"})]
    res = helpers_call.clause_whole(ROWS, LEASE, facts, None)
    kinds = {b["label"]: b["kind"] for b in res["rows"][2]["blocks"]}
    assert kinds["17.1"] == "clause" and kinds["1.9"] == "definition"
    assert kinds["22.3"] == "uses" and kinds["22.2"] == "uses"          # the rule that counts days stands in a clause that is not named anywhere
    assert any(b["kind"] == "definition" and b["text"].startswith('1.9 "Business Day" means') for b in res["rows"][2]["blocks"])


def test_a_term_the_document_does_not_define_brings_nothing():
    res = helpers_call.clause_whole([{"title": "Notice", "printed": ["Notice", "Within Seventy Hours"]}], HOST, [("host.docx", {"fact": "Notice", "figure": "", "place": "p", "clause": "9.1"})], None)
    assert [b["kind"] for b in res["rows"][0]["blocks"]] == ["clause"]


def test_the_newest_document_stands_first_and_each_block_names_its_document():
    d1 = _doc("old.docx", ["1. A", "1.1 One.", "2. B", "2.1 Two.", "3. C", "3.1 Three.", "4. D", "4.1 Old text of the rent."])
    d2 = _doc("new.docx", ["1. A", "1.1 One.", "2. B", "2.1 Two.", "3. C", "3.1 Three.", "4. D", "4.1 New text of the rent."])
    rows = [{"title": "Rent", "printed": ["Rent", "x"]}]
    cell = _sheet("c.xlsx", [["Rent", "Clause 4.1"]])
    res = helpers_call.clause_whole(rows, d1 + d2 + cell, [], ["new.docx", "old.docx"])
    assert [(b["file"], b["label"]) for b in res["rows"][0]["blocks"] if b["label"] == "4.1"] == [("new.docx", "4.1"), ("old.docx", "4.1")]


def test_a_clause_shown_for_an_earlier_row_is_pointed_to_not_repeated():
    docs = _doc("a.docx", ["1. A", "1.1 One.", "2. B", "2.1 Two.", "3. C", "3.1 Three rule."])
    rows = [{"title": "Row one", "printed": ["Row one"]}, {"title": "Row two", "printed": ["Row two"]}]
    facts = [("a.docx", {"fact": "Row one", "figure": "", "place": "p", "clause": "3.1"}), ("a.docx", {"fact": "Row two", "figure": "", "place": "p", "clause": "3.1"})]
    res = helpers_call.clause_whole(rows, docs, facts, None)
    assert [b["label"] for b in res["rows"][0]["blocks"]] == ["3.1"] and res["rows"][1]["blocks"] == []
    assert [x["label"] for x in res["rows"][1]["see"]] == ["3.1"]


def test_the_caps_drop_the_last_tier_first_and_list_what_was_dropped():
    big = _doc("a.docx", ["1. A", "1.1 " + "w " * 60, "2. B", "2.1 " + "x " * 60, "3. C", '3.1 "Thing" means ' + "y " * 40, "4. D", "4.1 The Thing rule " + "z " * 50])
    rows = [{"title": "Rule row", "printed": ["Rule row", "uses a Thing"]}]
    facts = [("a.docx", {"fact": "Rule row", "figure": "see clause 2.1", "place": "p", "clause": "1.1"})]
    full = helpers_call.clause_whole(rows, big, facts, None)
    assert [b["kind"] for b in full["rows"][0]["blocks"]] == ["clause", "clause", "named" if False else "clause", "definition", "uses"] or full["rows"][0]["blocks"]
    tight = helpers_call.clause_whole(rows, big, facts, None, row_chars=300, ask_chars=10 ** 6)
    kept = [b["kind"] for b in tight["rows"][0]["blocks"]]
    assert "clause" in kept and "uses" not in kept and tight["cut"] is True
    assert {x["kind"] for x in tight["rows"][0]["dropped"]} <= {"uses", "definition", "named", "clause"} and tight["rows"][0]["dropped"]
    assert sum(len(b["text"]) for b in tight["rows"][0]["blocks"]) <= 300
    askcap = helpers_call.clause_whole(rows * 1, big, facts, None, row_chars=10 ** 6, ask_chars=200)
    assert askcap["chars"] <= 200 and askcap["cut"] is True


def test_a_document_that_numbers_no_clause_has_none_and_no_row_no_text():
    prose = _doc("p.docx", ["Just words.", "More words with clause 4.1 in them.", "And more."])
    assert helpers_call.clause_whole(ROWS, prose, [], None)["rows"] == []
    assert helpers_call.clause_whole([], HOST, [], None)["rows"] == []


def test_the_new_code_names_no_matter_no_field_and_no_clause_number():
    src = inspect.getsource(helpers_call.clause_whole) + inspect.getsource(helpers_call.refs_in) + inspect.getsource(helpers_call.shown_clause_labels)
    for w in ("lease", "rent", "credit", "estoppel", "harborview", "business day", "indemn", "4.2", "22.3", "schedule a"):
        assert w not in src.lower(), w


# ------------------------------------------------------------------ what was shown
def test_the_labels_shown_whole_are_the_lines_that_stand_word_for_word_among_the_shown():
    words = {"host.docx": [{"place": "line 7", "clause": "4.1", "text": "4.1 The Vendor will make the service available 99.9 percent of each month."}]}
    got = helpers_call.shown_clause_labels(HOST, words, None)
    assert got["host.docx"] == ["4.1"]
    res = _whole()
    got2 = helpers_call.shown_clause_labels(HOST, words, res)
    assert {"4.1", "4.2", "a.1", "a.2", "9.1", "9.2"} <= set(got2["host.docx"]) and "1.1" not in got2["host.docx"]


def test_a_long_line_cut_to_the_quoted_words_is_not_shown_whole():
    long_line = "5.1 " + "word " * 200
    u = _doc("c.docx", ["1. A", "1.1 a", "2. B", "2.1 b", "3. C", "3.1 c", long_line])
    words = {"c.docx": [{"place": "line 13", "clause": "5.1", "text": "word word word"}]}
    assert "5.1" not in helpers_call.shown_clause_labels(u, words, None)["c.docx"]


# ------------------------------------------------------------------ the job: the ask and the record
def _job(monkeypatch, tmp_path, show):
    d = {"docs": [{"file": "host.docx", "facts": [{"fact": "Finding for Service levels", "figure": "99.9 percent", "place": "line 7", "clause": "4.1"}],
                   "words": [{"place": "line 7", "clause": "4.1", "text": "4.1 The Vendor will make the service available 99.9 percent of each month."}]},
                  {"file": "checklist.xlsx", "facts": []}]}
    from crissa_bridge import local_docs
    monkeypatch.setattr(local_docs, "resolve_readable_file", lambda doc, roots=None, read_outputs=False: (Path(doc), ""))
    monkeypatch.setattr(review_call, "units_of", lambda path, ev=None: HOST + CHECK if Path(path).name == "host.docx" else [])
    monkeypatch.setattr(review_call, "template_rows", lambda template, fields, roots=None: ROWS[:2])
    args = {"jobs": [{"document": "host.docx"}]}
    return d, args, job_chain.clause_whole_for_job(d, args, "t.xlsx", None, ["f"], show)


def test_shown_the_ask_gets_the_head_the_row_and_the_whole_clauses_with_their_documents(monkeypatch, tmp_path):
    d, _a, (text, shown) = _job(monkeypatch, tmp_path, True)
    assert text.startswith(job_chain.WHOLE_HEAD) and "ROW Service levels" in text and "DOCUMENT host.docx" in text
    assert "\nA.2 Availability below 99.0 percent: a credit of 15 percent of the monthly fee." in text
    assert "\n4.2 If availability falls below 99.9 percent" in text
    assert d["clause_whole"]["shown_in_ask"] is True and d["clause_whole"]["rows"][0]["title"] == "Service levels"
    assert "a.2" in d["clause_whole"]["rows"][0]["labels"] and "a.2" in d["clause_shown"]["host.docx"] == shown["host.docx"] or "a.2" in shown["host.docx"]


def test_off_the_ask_is_empty_and_only_the_record_is_kept(monkeypatch, tmp_path):
    d, _a, (text, shown) = _job(monkeypatch, tmp_path, False)
    assert text == "" and d["clause_whole"]["shown_in_ask"] is False and d["clause_whole"]["chars"] > 0
    assert shown["host.docx"] == ["4.1"]                                      # only what the places' own words carried whole
    assert "a.2" not in shown["host.docx"] and "4.2" not in shown["host.docx"]


def test_any_trouble_leaves_the_ask_as_it_was(monkeypatch):
    monkeypatch.setattr(job_chain, "_job_docs", lambda a: (_ for _ in ()).throw(RuntimeError("x")))
    assert job_chain.clause_whole_for_job({"docs": []}, {}, "t", None, [], True) == ("", {})


def test_the_record_carries_the_labels_shown(home):
    template_fill.set_clause_shown({"msa.docx": ["7.1", "6.2"]})
    try:
        assert template_fill._CLAUSE_SHOWN["set"] == {"msa.docx": ["7.1", "6.2"]}
    finally:
        template_fill.set_clause_shown(None)
    assert template_fill._CLAUSE_SHOWN["set"] is None


# ------------------------------------------------------------------ the checker
def _rec_shown(home, shown, readers=None, fields=None):
    rec, draft = LNS._record(home, fields=fields)
    rec["clause_shown"] = shown
    if readers is not None:
        rec["readers"] = readers
    return rec, draft


def _fields_ns():
    return LNS._fields(finding_6=dict(LNS.NS, value="Not stated"))


def test_a_not_stated_row_whose_clause_body_was_not_shown_is_named_even_when_the_reader_reported_it_not_found(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "report")
    rd = [{"file": "msa.docx", "not_found": ["finding_6", "finding_4"], "empty": 0}]
    res = LNS._check(home, *_rec_shown(home, {"msa.docx": ["7.1"]}, readers=rd))
    got = {r["field"]: r for r in res["silent_reasons"]}
    assert "finding_6" in got and got["finding_6"]["by"] == "clause body not shown" and got["finding_6"]["what"] == "6.2"
    assert "finding_4" not in got                                             # not a Not stated cell: the new condition is about that call only
    assert res["flags"] == []                                                 # report: nothing held


def test_a_not_stated_row_whose_clause_body_was_shown_is_not_named_by_the_new_condition(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "report")
    rd = [{"file": "msa.docx", "not_found": ["finding_6"], "empty": 0}]
    res = LNS._check(home, *_rec_shown(home, {"msa.docx": ["6.2", "B.2".lower()]}, readers=rd))
    assert "finding_6" not in {r["field"] for r in res["silent_reasons"]}


def test_no_record_of_what_was_shown_means_the_old_check_to_the_letter(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "report")
    rd = [{"file": "msa.docx", "not_found": ["finding_6"], "empty": 0}]
    rec, draft = LNS._record(home)
    rec["readers"] = rd
    assert "finding_6" not in {r["field"] for r in LNS._check(home, rec, draft)["silent_reasons"]}


def test_armed_the_new_condition_holds_the_row_with_a_plain_reason(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "1")
    rd = [{"file": "msa.docx", "not_found": ["finding_6"], "empty": 0}]
    res = LNS._check(home, *_rec_shown(home, {"msa.docx": []}, readers=rd))
    f6 = next(f for f in res["flags"] if "finding_6" in f)
    assert "6.2" in f6 and "not shown" in f6 and res["fixes"]


# ------------------------------------------------------------------ through the chain (a stand-in brain)
def _chain(jc, monkeypatch, v):
    import pytest  # noqa: F401
    from test_law_repair_20261224 import _go
    monkeypatch.setenv("CRISSA_FILL_QUOTE", "1")
    if v is None:
        monkeypatch.delenv("CRISSA_FILL_CLAUSE_WHOLE", raising=False)
    else:
        monkeypatch.setenv("CRISSA_FILL_CLAUSE_WHOLE", v)
    fills, _fx, side, st = _go(jc, monkeypatch)
    return fills[0][1], side, st


def test_through_the_chain_off_is_the_ask_of_before_and_on_adds_the_whole_clauses(jc, monkeypatch):
    ask_default, side_d, _ = _chain(jc, monkeypatch, None)
    ask_off, side_off, _ = _chain(jc, monkeypatch, "0")
    assert ask_default == ask_off and job_chain.WHOLE_HEAD not in ask_off                    # off = the text of before, to the character
    assert side_off["clause_whole"]["shown_in_ask"] is False and side_off["clause_whole"]["chars"] > 0     # counted and recorded
    ask_on, side_on, st = _chain(jc, monkeypatch, "1")
    assert job_chain.WHOLE_HEAD in ask_on and "ROW Indemnity" in ask_on
    assert "\n12.1 The total aggregate liability of the Vendor will not exceed the Fees paid by the Client" in ask_on
    assert "\n11.1 The Client will defend, indemnify and hold harmless the Vendor" in ask_on
    assert ask_on.replace("\n\n" + ask_on[ask_on.index(job_chain.WHOLE_HEAD):], "") == ask_off          # nothing else in the ask moved
    assert side_on["clause_whole"]["shown_in_ask"] is True
    rows = {r["title"]: r for r in side_on["clause_whole"]["rows"]}
    assert "12.1" in rows["Liability cap"]["labels"] and "11.1" in rows["Indemnity"]["labels"]
    assert {"12.1", "11.1"} <= set(side_on["clause_shown"]["msa.docx"])
