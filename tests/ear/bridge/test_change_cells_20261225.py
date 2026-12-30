"""12-25 (build 31 wave 11, S17 change-cells-and-date-read). Invented text only; no brain, no outside call.
(a) the numbers of a full date are no clause label (the clause-cell trace held 'Effective Date: 14 December 2026' as 'clause 14, 2026')."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", Path(__file__).resolve().parent):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_clause_cell_trace_20261224 as CC  # noqa: E402
import test_limit_direction_20261225 as LD  # noqa: E402
import test_redline_place_20261224 as RP  # noqa: E402
import test_review_loop_20261214 as RL  # noqa: E402
import test_law_not_stated_20261224 as NS  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain, review_call, review_dates, row_block, template_fill  # noqa: E402


@pytest.mark.parametrize("cell", ["Effective Date: 14 December 2026", "14 December 2026", "December 14, 2026", "2026-12-14", "14th of December 2026"])
def test_a_full_date_names_no_clause(cell):
    assert review_call.clause_labels(cell) == []
    assert review_call.cell_refs(cell) == []
    assert review_call.leading_labels(cell) == []


def test_a_clause_beside_a_date_is_still_read():
    assert review_call.clause_labels("Clause 6.2 (signed 14 December 2026) and 7.1") == ["6.2", "7.1"]
    assert review_call.clause_labels("14 December") == ["14"]            # no year: not a full date, as dates_in reads it
    assert review_dates.blank_dates("on 14 December 2026.") == "on " + " " * 16 + "."


def test_the_clause_cell_with_a_date_is_not_held(home, monkeypatch):
    f = CC._fields(clause_4={"value": "Effective Date: 14 December 2026"})
    rec, draft = CC._bare(home, f)
    monkeypatch.setenv(CC.SW, "1")
    res = NS._check(home, rec, draft)
    assert not any("no numbered line" in x and "clause_4" in x for x in res["flags"]), res["flags"]
    assert not any(r["field"] == "clause_4" and r["status"] == "NOT TRACED" and "numbered line" in r["where"] for r in res["rows"]), res["rows"]


# ------------------------------------------------------------------ (b) the change cell of an unchanged clause is written by code
SW_B = "CRISSA_FILL_UNCHANGED_BY_CODE"
ROWS5 = RP.ROWS + [(5, "Law", "The law of the other side", "5.1", "Governed by the law of Easton")]


def _case5(home, cells, listed=True):
    """RP's NDA, with a clause 5.1 nobody changed; row 5's clause cell names it, row 3's names clause 11 (no numbered line)."""
    from test_redline_shown_20261224 import _docx, _p, _r

    def nda5(path):
        return _docx(path, "".join([
            _p(_r("3. Exclusions")), _p(_r("3.1 Clause 2 does not apply to information that is public.")),
            _p(_r("4. Return")), _p(_r("4.1 Within "), RP._del("ten (10)"), RP._ins("thirty (30)"), _r(" days the Recipient returns it.")),
            _p(_r("4.2 The Recipient is bound to keep it safe.")), _p(_r("5. Law")), _p(_r("5.1 This Agreement is governed by the law of Easton."))]))
    old_nda, RP._nda = RP._nda, nda5
    old = RP.ROWS
    RP.ROWS = ROWS5
    try:
        return RP._case(home, cells, listed=listed)
    finally:
        RP.ROWS = old
        RP._nda = old_nda


def test_a_change_cell_beside_a_clause_with_no_listed_change_is_found_by_structure(home):
    rec, draft = _case5(home, {2: "Return period changed from ten (10) days to thirty (30) days", 1: "Not stated"})
    units, _n = review_call.source_units(rec["reads"], [home / "documents", home], template_path=rec["template_path"])
    got = review_call.unchanged_change_cells(rec, units, [home / "documents", home])
    names = {c["field"] for c in got}
    assert "change_5" in names, got                                   # 5.1: a numbered line, no change listed at it
    assert "change_2" not in names                                    # 4.1 has a listed change, and the cell holds it
    assert "change_3" not in names                                    # clause 11 is no numbered line of the document under review: unknown, left to the brain


def test_the_job_writes_the_sentence_with_the_switch_and_only_then(home, monkeypatch):
    rec, draft = _case5(home, {2: "Return period changed from ten (10) days to thirty (30) days"})
    vals = {f["name"]: f["value"] for f in rec["fields"]}
    monkeypatch.setattr(job_chain, "read_as_lines", lambda d: list(RP.LISTED))
    from crissa_bridge import review_ledger
    monkeypatch.setattr(review_ledger, "snapshot", lambda: {"reads": rec["reads"], "calcs": [], "deal": "", "deals": []})
    monkeypatch.delenv(SW_B, raising=False)
    assert job_chain.unchanged_by_code({}, rec["template_path"], [home / "documents", home], vals) == {}
    monkeypatch.setenv(SW_B, "1")
    got = job_chain.unchanged_by_code({}, rec["template_path"], [home / "documents", home], vals)
    assert got.get("change_5") == review_call.UNCHANGED_TEXT and "change_2" not in got
    assert "Not stated" not in review_call.UNCHANGED_TEXT and not any(ch.isdigit() for ch in review_call.UNCHANGED_TEXT)
    only = job_chain.unchanged_by_code({}, rec["template_path"], [home / "documents", home], vals, ["change_3"])
    assert only == {}                                                 # a fix round writes only the rows it re-asked


def test_a_cell_code_wrote_is_not_traced_as_a_claim_of_the_brain(home, monkeypatch):
    rec, draft = _case5(home, {2: "Return period changed from ten (10) days to thirty (30) days", 5: review_call.UNCHANGED_TEXT})
    for f in rec["fields"]:
        if f["name"] == "change_5":
            f["origin"] = "code"
    res = RP._chk(home, rec, draft, "1", monkeypatch)
    assert not [x for x in res["flags"] if "change_5" in x], res["flags"]


# ------------------------------------------------------------------ (c) the proof fails closed and acts
def test_a_list_with_no_listing_is_held_with_a_true_reason_when_the_proof_acts(home, monkeypatch):
    res = RP._chk(home, *RP._case(home, RP.GOOD, listed=False), "1", monkeypatch)
    f = [x for x in res["flags"] if x.startswith("CHANGE CELL")]
    assert len(f) == 1 and "could not be checked" in f[0], res["flags"]
    assert any("make the list again" in x for x in res["fixes"])


def test_in_report_the_missing_listing_holds_nothing(home, monkeypatch):
    res = RP._chk(home, *RP._case(home, RP.GOOD, listed=False), "report", monkeypatch)
    assert not [x for x in res["flags"] if x.startswith("CHANGE CELL")]


def test_a_form_with_no_change_column_is_not_held_for_a_missing_listing(home, monkeypatch):
    res = RP._chk(home, *RP._case(home, RP.GOOD, listed=False, title="Issue list"), "1", monkeypatch)
    assert not [x for x in res["flags"] if x.startswith("CHANGE CELL")]


def test_a_talk_edit_carries_the_listing_forward(tmp_path, monkeypatch):
    new: dict = {"reads": [], "calcs": []}
    saved: dict = {}
    monkeypatch.setattr(template_fill, "WRITTEN", {"name": "x.xlsx", "out_dir": str(tmp_path)})
    monkeypatch.setattr(review_call, "load_record", lambda p: new)
    monkeypatch.setattr(review_call, "_save_record", lambda p, r: saved.update(r))
    job_chain.talk_refill_done({"rec": {"read_as": list(RP.LISTED), "reads": [], "calcs": []}, "edit": {"rows": ["finding_1"]}})
    assert saved["read_as"] == RP.LISTED and saved["talk_edit"]["rows"] == ["finding_1"]


# ------------------------------------------------------------------ (d) a fix round keeps the first round's limit sum for the same figures
def _prior(kind="at_most"):
    c = LD._c(kind)
    titles = ["Term remaining"]
    return {"label": c["label"], "action": "limit_check", "args": dict(c["args"], label=c["label"], action="limit_check")}, titles


def test_a_fix_round_limit_sum_with_another_direction_is_refused_with_the_first_ones_result(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    first, titles = _prior("at_most")
    k = row_block.limit_key(first, titles)
    fk, dr = job_chain._limit_figures_key(k)
    d = {"sums": [], "row_index": [{"title": "Term remaining"}],
         "limit_prior": {fk: {"key": k, "dir": dr, "label": "Term remaining", "result": "Limit: at most 12 months. 19 months: outside the limit"}}}
    out = job_chain._limit_prior_refuse(d, [LD._c("more_than")])
    assert out == [] and d["limit_prior_refused"][0]["kept"] == k
    assert d["sums"] == []                                          # b31 S23 d2: the first round's sum no longer wins; neither is shown (the row is held)


def test_the_same_direction_or_other_figures_or_no_prior_pass_through(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    first, titles = _prior("at_most")
    k = row_block.limit_key(first, titles)
    fk, dr = job_chain._limit_figures_key(k)
    d = {"sums": [], "row_index": [{"title": "Term remaining"}], "limit_prior": {fk: {"key": k, "dir": dr, "label": "x", "result": "y"}}}
    same, other = LD._c("less_than"), LD._c("more_than", value=21)
    assert job_chain._limit_prior_refuse(d, [same, other]) == [same, other] and not d.get("limit_prior_refused")
    cs = [LD._c("more_than")]
    assert job_chain._limit_prior_refuse({"sums": [], "row_index": [{"title": "Term remaining"}]}, cs) is cs


def test_the_first_rounds_limit_sums_are_read_from_the_held_drafts_record(monkeypatch):
    """r46B2-lease-2 row 5: job-1 made the 3 percent sum at_most, the fix round job-3 made it more_than; the first is in the held list's record."""
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    first, titles = _prior("at_most")
    ev = {"kind": "calc", "args": first["args"], "result": "Limit: at most 12 months. 19 months: outside the limit"}
    monkeypatch.setattr(job_chain, "held_draft", lambda *a, **k: {"rec": {"calcs": [ev, {"kind": "calc", "args": {"action": "add"}, "result": "1"}]}})
    monkeypatch.setattr(job_chain, "fix_rows_on", lambda env=None: True)
    monkeypatch.setattr(job_chain, "quote_job", lambda args, env=None: True)
    d: dict = {"sums": [], "row_index": [{"title": "Term remaining"}]}
    job_chain._limit_prior_load(d, {}, "t.xlsx", None, [], titles)
    assert len(d["limit_prior"]) == 1 and next(iter(d["limit_prior"].values()))["result"].startswith("Limit: at most")
    out = job_chain._limit_prior_refuse(d, [LD._c("more_than")])
    assert out == [] and d["sums"] == [] and d["limit_contradicted"]      # b31 S23 d2: neither sum is used
    monkeypatch.setattr(job_chain, "held_draft", lambda *a, **k: None)                 # no held draft = a first round: nothing is carried
    d2: dict = {"sums": []}
    job_chain._limit_prior_load(d2, {}, "t.xlsx", None, [], titles)
    assert d2["limit_prior"] == {}


def test_the_switch_ships_one_and_the_proof_ships_one():
    import json
    w = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert w["env"][SW_B] == "1" and w["env"]["CRISSA_REVIEW_CHANGE_CELL"] == "1"
    assert "309" in w["why"]["CRISSA_REVIEW_CHANGE_CELL"] and SW_B in w["why"]
