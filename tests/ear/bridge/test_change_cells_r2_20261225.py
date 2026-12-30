"""12-25 (build 31 wave 11, S23 change-cells round 2). Invented text only; no brain, no outside call.
(a2) a number another word governs is no clause label in a clause cell. (d2) two rounds that disagree on a limit sum hold the row.
(c2) the fail-closed hold sends every change cell back. (b2) an unchanged clause's change cell is the code's."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_change_cells_20261225 as C1  # noqa: E402
import test_limit_direction_20261225 as LD  # noqa: E402
import test_nda_holds_20261225 as NH  # noqa: E402
import test_redline_place_20261224 as RP  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import calculate_call, job_chain, review_call  # noqa: E402


# ------------------------------------------------------------------ (a2) a number another word governs is no clause label
@pytest.mark.parametrize("cell", ["Effective Date line (line 5)", "Governing law and courts (checklist 12)", "page 3", "Item 4", "Parties (line 5), Preamble"])
def test_a_number_another_word_governs_is_no_clause_label(cell):
    assert review_call.cell_refs(cell) == [], cell


@pytest.mark.parametrize("cell,want", [
    ("5", ["5"]), ("Clause 5", ["5"]), ("clause 3.1", ["3.1"]), ("Clauses 1.4 and 2.1", ["1.4", "2.1"]), ("Sections 3, 4 and 5", ["3", "4", "5"]),
    ("Office Lease, Clause 3.1", ["3.1"]), ("Schedule B clause B.2", ["b.2"]), ("6.2; Schedule B.2", ["6.2", "b.2"]), ("(3.1)", ["3.1"]), ("6.2 or 7.1", ["6.2", "7.1"]),
    ("Clause 5 (line 43)", ["5"]), ("Clause 6.2 (signed 14 December 2026) and 7.1", ["6.2", "7.1"]),
])
def test_a_clause_by_itself_after_the_clause_word_or_in_a_list_is_still_read(cell, want):
    assert review_call.cell_refs(cell) == want, cell


def test_the_list_readers_of_the_quotation_proof_still_read_the_long_cell():
    v = "Office Lease, Clause 3.1; First Amendment to Office Lease, Clause 2"
    assert review_call.listed_labels(v) == ["3.1", "2"] and review_call.long_refs(v) == ["3.1", "2"]


def test_a_join_after_a_governed_number_names_no_clause():
    assert review_call.cell_refs("line 5 and 6") == []


def test_prose_is_read_as_before():
    assert review_call.clause_labels("see 3.2") == ["3.2"] and review_call.clause_labels("line 5") == ["5"]


def test_a_row_whose_clause_cell_says_line_5_is_not_held_for_a_missing_quote_of_clause_5(home, monkeypatch):
    monkeypatch.setenv(NH.RUN, "1")
    rec, _d = NH._record(home, cells={1: "Effective Date line (line 6)"})                  # r48B1-nda-3: a false NO QUOTE hold on a right row 1
    assert ("NO QUOTE", "finding_1") not in NH._kinds(NH._quote_hits(home, rec))
    rec, _d = NH._record(home, cells={1: "Clause 6 (Effective Date line)"})
    assert ("NO QUOTE", "finding_1") in NH._kinds(NH._quote_hits(home, rec))


# ------------------------------------------------------------------ (d2) two rounds that disagree hold the row
def _prior_state(kind="at_most"):
    first = {"action": "limit_check", "label": "Term remaining", "args": {"action": "limit_check", "label": "Term remaining", "value": 19, "limit": 12,
                                                                        "limit_kind": kind, "unit": "months"}}
    from crissa_bridge import row_block
    k = row_block.limit_key(first, ["Term remaining"])
    fk, dr = job_chain._limit_figures_key(k)
    return k, fk, dr


def test_two_rounds_with_opposite_kinds_make_neither_sum_and_hold_the_row(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    k, fk, dr = _prior_state("at_most")
    d = {"sums": [], "row_index": [{"title": "Term remaining"}],
         "limit_prior": {fk: {"key": k, "dir": dr, "label": "Term remaining", "result": "Limit: at most 12 months. 19 months: outside the limit"}}}
    assert job_chain._limit_prior_refuse(d, [LD._c("more_than")]) == []
    assert d["sums"] == [] and d["limit_contradicted"] == [fk]
    assert set(d["limit_unproven_keys"]) == {k, job_chain._limit_key_for(LD._c("more_than"), d)}
    reason = next(iter(d["limit_proof"]["reasons"]))
    assert "at_most" in reason and "more_than" in reason and d["limit_proof"]["unproven"] == 1
    rec = d["limit_prior_refused"][0]
    assert rec["kept"] == k and rec["kinds"] == ["at_most", "more_than"] and rec["held"] is True
    # asked again in a later round: dropped, counted once as a repeat, the row stays held and is counted once
    assert job_chain._limit_prior_refuse(d, [LD._c("more_than")]) == [] and d["limit_proof"]["unproven"] == 1
    # and the same kind as the first round's, once the row is held, is no sum either
    out = job_chain._limit_disagree(d, [LD._c("at_most")])
    assert out == [] and not [s for s in d["sums"] if s.get("limit_key")]


def test_a_first_round_sum_already_shown_is_taken_back(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    k, fk, dr = _prior_state("at_most")
    d = {"sums": [{"label": "Term remaining", "result": "x", "limit_key": k}], "row_index": [{"title": "Term remaining"}],
         "limit_prior": {fk: {"key": k, "dir": dr, "label": "Term remaining", "result": "x"}}}
    job_chain._limit_prior_refuse(d, [LD._c("less_than")]) == [LD._c("less_than")]
    assert d["sums"] and not d.get("limit_contradicted")                  # the same direction: nothing held
    job_chain._limit_prior_refuse(d, [LD._c("at_least")])
    assert d["sums"] == [] and d["limit_contradicted"]


def test_a_kind_the_tool_does_not_allow_is_no_opposite_direction(monkeypatch):
    """r48B2-lease-3 job-10: five 'no_more_than' sums were refused as the other direction of 'at_most'."""
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    k, fk, dr = _prior_state("at_most")
    d = {"sums": [], "row_index": [{"title": "Term remaining"}], "limit_prior": {fk: {"key": k, "dir": dr, "label": "x", "result": "y"}}}
    odd = LD._c("no_more_than")
    assert job_chain._limit_prior_refuse(d, [odd]) == [odd] and not d.get("limit_contradicted") and not d.get("limit_prior_refused")


def test_every_kind_the_limit_tool_allows_has_a_direction_and_the_old_words_too():
    t = calculate_call._add_limit_schema.__doc__ is not None
    tool = {"function": {"description": "Works only for the identified User.", "parameters": {"properties": {"action": {"enum": []}, "value": {"description": ""}}}}}
    calculate_call._add_limit_schema(tool)
    kinds = tool["function"]["parameters"]["properties"]["limit_kind"]["enum"]
    assert kinds and all(calculate_call.limit_direction(k) in ("upper", "lower") for k in kinds)
    assert {calculate_call.limit_direction(k) for k in kinds} == {"upper", "lower"}
    assert calculate_call.limit_direction("most") == "upper" and calculate_call.limit_direction("least") == "lower"
    assert calculate_call.limit_direction("no_more_than") == ""


# ------------------------------------------------------------------ (c2) the fail-closed hold sends every change cell back; an un-numbered listed change is covered
ROWS_OPEN = [(1, "Parties and effective date", "The effective date is the date the parties agreed", "Opening paragraph", ""),
             (2, "Return", "Within no more than 30 days", "4.1", ""), (3, "Law", "Our home State", "5.1", ""), (4, "Notices", "An address", "11", "")]


def _case_open(home, cells, listed=True, clause_1="Opening paragraph"):
    """RP's NDA with an opening paragraph whose effective date was moved (a listed change at no clause number), a 4.1 changed, a 5.1 untouched."""
    from test_redline_shown_20261224 import _docx, _p, _r

    def nda(path):
        return _docx(path, "".join([
            _p(_r("Effective Date: "), RP._del("7 December"), RP._ins("14 December"), _r(" 2026.")),
            _p(_r("4. Return")), _p(_r("4.1 Within "), RP._del("ten (10)"), RP._ins("thirty (30)"), _r(" days the Recipient returns it.")),
            _p(_r("5. Law")), _p(_r("5.1 This Agreement is governed by the law of Easton."))]))
    old_nda, old_rows = RP._nda, RP.ROWS
    RP._nda, RP.ROWS = nda, ROWS_OPEN
    try:
        rec, draft = RP._case(home, cells, listed=listed)
    finally:
        RP._nda, RP.ROWS = old_nda, old_rows
    for f in rec["fields"]:
        if f["name"] == "clause_1":
            f["value"] = clause_1
    return rec, draft


def _held_change(res):
    return [x for x in res["flags"] if x.startswith("CHANGE CELL")]


GOOD_OPEN = {1: "Effective Date moved from 7 December 2026 to 14 December 2026", 2: "Return period changed from ten (10) days to thirty (30) days", 3: "Not stated", 4: "Not stated"}


def test_a_not_stated_change_cell_beside_an_unnumbered_listed_change_is_held(home, monkeypatch):
    """r48B1-nda-1 v4: change_1 'Not stated' for the effective date the other side moved; the listing puts it at no clause number."""
    res = RP._chk(home, *_case_open(home, {**GOOD_OPEN, 1: "Not stated"}), "1", monkeypatch)
    f = _held_change(res)
    assert len(f) == 1 and "change_1" in f[0] and "no clause number" in f[0], res["flags"]
    assert any("change_1" in x and "no clause number" in x for x in res["fixes"])
    assert not _held_change(RP._chk(home, *_case_open(home, GOOD_OPEN), "1", monkeypatch))       # the change written: right


def test_the_unnumbered_rule_needs_a_row_that_names_a_place_without_a_clause_number(home, monkeypatch):
    for cell in ("Not stated", ""):                                    # the row names no place at all: nothing ties the change to it
        res = RP._chk(home, *_case_open(home, {**GOOD_OPEN, 1: "Not stated"}, clause_1=cell), "1", monkeypatch)
        assert not [x for x in _held_change(res) if "change_1" in x], (cell, res["flags"])
    res = RP._chk(home, *_case_open(home, {**GOOD_OPEN, 1: "Not stated"}, clause_1="Effective Date line (line 5)"), "1", monkeypatch)   # (a2): no clause 5
    assert [x for x in _held_change(res) if "change_1" in x]
    res = RP._chk(home, *_case_open(home, {**GOOD_OPEN, 1: "Not stated"}, clause_1="5.1"), "1", monkeypatch)                            # a numbered line: its own change is none
    assert not [x for x in _held_change(res) if "change_1" in x]
    res = RP._chk(home, *_case_open(home, {**GOOD_OPEN, 1: "Not stated"}), "report", monkeypatch)
    assert not _held_change(res) and "change_1" in (res.get("change_cell_would") or [])


def test_the_numbered_rule_keeps_its_words_to_the_character(home, monkeypatch):
    res = RP._chk(home, *RP._case(home, {2: "Not stated", 1: RP.GOOD[1], 4: RP.GOOD[4]}), "1", monkeypatch)
    f = [x for x in res["flags"] if "change_2" in x]
    assert f == ['CHANGE CELL NOT TRACED: change_2 says Not stated, but the file lists a change at clause 4.1: DELETED "ten (10)"'], f
    assert any(x == "change_2: write the change the file lists at clause 4.1 (its own words, from the list of changes), or put in the cell the reason there is none" for x in res["fixes"])


def test_code_never_writes_no_change_beside_a_row_with_no_numbered_clause(home, monkeypatch):
    rec, _d = _case_open(home, {**GOOD_OPEN, 1: "Not stated"})
    units, _n = review_call.source_units(rec["reads"], [home / "documents", home], template_path=rec["template_path"])
    got = review_call.unchanged_change_cells(rec, units, [home / "documents", home])
    assert {c["field"] for c in got} == {"change_3"}, got              # 5.1 is a numbered line nobody changed; row 1 (opening paragraph) and row 4 (clause 11) are not


def _held_rec(rec, says=None):
    rec = dict(rec, status="DRAFT", reviews=1, made_at=1.0)
    rec["last_reasons"] = [{"kind": review_call.CHANGE_CELL_KIND, "field": "change_1", "value": "x", "where": "",
                            "says": says or review_call.NO_LISTING_SAYS}]
    return rec


def test_a_fix_round_after_the_no_listing_hold_re_makes_every_change_cell(home):
    rec, _d = _case_open(home, {**GOOD_OPEN}, listed=False)
    fields = [f["name"] for f in rec["fields"]]
    held = job_chain.held_from_record("il-DRAFT", _held_rec(rec), fields)
    assert held["named"] == ["change_1"]                               # as built before: the first change cell alone
    out = job_chain._relist_change_cells(held, rec, [home / "documents", home], fields)
    assert out["named"] == ["change_1", "change_2", "change_3", "change_4"] and out["relist"] is True
    assert [r["field"] for r in out["reasons"]] == out["all_named"] and all(r["says"] == review_call.NO_LISTING_SAYS for r in out["reasons"])


def test_any_other_hold_is_the_held_draft_as_it_came(home):
    rec, _d = _case_open(home, {**GOOD_OPEN}, listed=False)
    fields = [f["name"] for f in rec["fields"]]
    held = job_chain.held_from_record("il-DRAFT", _held_rec(rec, says="something else"), fields)
    assert job_chain._relist_change_cells(held, rec, [home / "documents", home], fields) is held
    assert job_chain._relist_change_cells(None, rec, None, fields) is None


def test_the_fix_ask_after_that_hold_carries_the_listing_the_job_made(home):
    rec, _d = _case_open(home, {**GOOD_OPEN}, listed=False)
    fields = [f["name"] for f in rec["fields"]]
    held = job_chain._relist_change_cells(job_chain.held_from_record("il-DRAFT", _held_rec(rec), fields), rec, [home / "documents", home], fields)
    d = {"docs": [{"file": "n.docx", "read_as": {"redline_shown": True, "redline": "TRACKED CHANGES IN n.docx: 1. [clause 4.1] DELETED \"ten (10)\""}}]}
    ask = job_chain.fix_rows_ask(d, held, fields, rec["template_path"], [home / "documents", home])
    assert "TRACKED CHANGES IN n.docx" in ask and ask.count("- change_") == 4
    plain = job_chain.held_from_record("il-DRAFT", _held_rec(rec, says="something else"), fields)
    assert "TRACKED CHANGES" not in job_chain.fix_rows_ask(d, plain, fields, rec["template_path"], [home / "documents", home])


def test_an_unnumbered_row_about_something_else_is_not_tied_to_the_unnumbered_change(home, monkeypatch):
    """The notices row of the stored NDA names a place with no clause number ('General (no notices clause exists)') and says Not stated: right.
    The effective date's change is tied to a row only by a word stem the row and the mark's own line share (the template's own words)."""
    rec, draft = _case_open(home, {**GOOD_OPEN, 1: "Not stated"})
    for f in rec["fields"]:
        if f["name"] == "clause_4":
            f["value"] = "General (no notices clause exists)"
    res = RP._chk(home, rec, draft, "1", monkeypatch)
    assert [x for x in _held_change(res) if "change_1" in x] and not [x for x in _held_change(res) if "change_4" in x], res["flags"]


# ------------------------------------------------------------------ (b2) an unchanged clause's change cell is the code's, whatever the fill wrote
def _units(home, rec):
    return review_call.source_units(rec["reads"], [home / "documents", home], template_path=rec["template_path"])[0]


def test_the_clauses_own_words_in_the_change_cell_of_an_untouched_clause_are_replaced(home):
    """r48 arm B: 'only for the Purpose' and 'without posting a bond' stood in the change cell beside clauses the listing does not touch."""
    rec, _d = C1._case5(home, {2: "Return period changed from ten (10) days to thirty (30) days", 5: "Only for the Purpose"})
    got = {c["field"]: c for c in review_call.unchanged_change_cells(rec, _units(home, rec), [home / "documents", home])}
    assert got["change_5"]["said"] == "Only for the Purpose" and "change_2" not in got and "change_3" not in got       # 4.1 changed; 11 is no line


def test_a_clause_with_a_comment_and_no_change_keeps_the_fills_words_but_a_not_stated_there_is_still_replaced(home, monkeypatch):
    rec, _d = C1._case5(home, {2: "Return period changed from ten (10) days to thirty (30) days", 5: "Only for the Purpose"})
    real = review_call.listed_changes
    mark = {"file": "n.docx", "what": "comment", "kind": "comment", "clause": "5.1", "place": "5.1", "text": "ask them", "on": "", "toks": ["ask", "them"], "cut": False}
    monkeypatch.setattr(review_call, "listed_changes", lambda r, roots=None: real(r, roots) + [mark])
    names = {c["field"] for c in review_call.unchanged_change_cells(rec, _units(home, rec), [home / "documents", home])}
    assert "change_5" not in names
    for f in rec["fields"]:
        if f["name"] == "change_5":
            f["value"] = "Not stated"
    names = {c["field"] for c in review_call.unchanged_change_cells(rec, _units(home, rec), [home / "documents", home])}
    assert "change_5" in names


def test_a_cut_listing_proves_nothing_about_an_untouched_clause(home, monkeypatch):
    rec, _d = C1._case5(home, {2: "Return period changed from ten (10) days to thirty (30) days", 5: "Only for the Purpose"})
    real = review_call.listed_changes
    monkeypatch.setattr(review_call, "listed_changes", lambda r, roots=None: [dict(m, cut=True) for m in real(r, roots)])
    assert review_call.unchanged_change_cells(rec, _units(home, rec), [home / "documents", home]) == []


def test_the_job_writes_the_sentence_over_the_fills_words_and_keeps_them_in_its_record(home, monkeypatch):
    rec, _d = C1._case5(home, {2: "Return period changed from ten (10) days to thirty (30) days", 5: "Only for the Purpose"})
    vals = {f["name"]: f["value"] for f in rec["fields"]}
    monkeypatch.setattr(job_chain, "read_as_lines", lambda d: list(RP.LISTED))
    from crissa_bridge import review_ledger
    monkeypatch.setattr(review_ledger, "snapshot", lambda: {"reads": rec["reads"], "calcs": [], "deal": "", "deals": []})
    monkeypatch.setenv(C1.SW_B, "1")
    d: dict = {}
    got = job_chain.unchanged_by_code(d, rec["template_path"], [home / "documents", home], vals)
    assert got.get("change_5") == review_call.UNCHANGED_TEXT and "change_2" not in got
    assert d["fill_said"] == {"change_5": "Only for the Purpose"}
    monkeypatch.delenv(C1.SW_B, raising=False)
    d2: dict = {}
    assert job_chain.unchanged_by_code(d2, rec["template_path"], [home / "documents", home], vals) == {} and "fill_said" not in d2     # switch off: the fill's own words stand


# ------------------------------------------------------------------ (b2-guard) a cell that traces to a listed change is not overwritten
def _case_guard(home, cells, clause_cells):
    """_case_open's NDA (effective date moved at no clause number; 4.1 changed; 5.1 untouched); row 3's clause cell is set to what the test names."""
    rec, draft = _case_open(home, cells)
    for f in rec["fields"]:
        if f["name"] in clause_cells:
            f["value"] = clause_cells[f["name"]]
    return rec, draft


def _got(home, rec):
    return {c["field"] for c in review_call.unchanged_change_cells(rec, _units(home, rec), [home / "documents", home])}


def test_a_cell_that_carries_the_unnumbered_change_beside_an_untouched_clause_is_kept(home):
    """Clause cell 'Clause 5.1 (Effective Date)': 5.1 has no change; the cell rightly carries the effective date move (listed at no clause number)."""
    rec, _d = _case_guard(home, {**GOOD_OPEN, 3: "Effective Date moved from 7 December 2026 to 14 December 2026"}, {"clause_3": "Clause 5.1 (Effective Date)"})
    kept: list = []
    got = {c["field"] for c in review_call.unchanged_change_cells(rec, _units(home, rec), [home / "documents", home], kept)}
    assert "change_3" not in got and [k["field"] for k in kept] == ["change_3"] and kept[0]["mark"], kept


def test_a_cell_that_carries_a_change_listed_at_another_clause_is_kept(home):
    rec, _d = _case_guard(home, {**GOOD_OPEN, 3: "Return period changed from ten (10) days to thirty (30) days"}, {})
    assert "change_3" not in _got(home, rec)


def test_a_cell_that_traces_to_no_listed_change_is_still_replaced(home):
    rec, _d = _case_guard(home, {**GOOD_OPEN, 3: "only for the Purpose"}, {})
    assert "change_3" in _got(home, rec)
    rec, _d = _case_guard(home, {**GOOD_OPEN, 3: "Not stated"}, {})
    assert "change_3" in _got(home, rec)
