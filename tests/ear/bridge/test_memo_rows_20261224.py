"""12-24 (build 31, N3 memo-rows; the stored rounds r31b / r31c / r31m: Harborview, lease, NDA). Invented text only; a stand-in brain, no port.
The fault: the memo (the second fill of the same matter: lone fields) restates rows of the issue list just filled, asked afresh from the
facts, and comes out different from the list; the review stamped it CHECKED.
(1) CRISSA_FILL_MEMO_FROM_LIST (report default | 1 | 0): a memo of lone fields in a matter that has a filled clause-by-clause list is shown the
    list's rows as they stand (1); the list's own figures and clause numbers are a source for it (1); report / 0 = the ask of before.
(2) a lone field that carries a clause gets the same quotation check as a table row's cell (review_call.lone_quote_proof, under
    CRISSA_REVIEW_QUOTE_PROOF).
(3) a memo field that goes with a row and gives another clause number or other figures is NAMED (job file memo_vs_list), facts only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_review_loop_20261214 as RL  # noqa: E402
import test_law_not_stated_20261224 as NS  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_job_chain_20261216 import jc, _run, _args  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, memo_rows, review_call  # noqa: E402

MEMO_ARGS = {"jobs": [{"document": "msa.docx", "brief": "terms"}], "template": "memo.docx", "output_name": "memo"}
LIST_VALUES = LQ._values()
LIST_VALUES["finding_3"] = ("Does not meet. Clause 12.1: the Vendor's liability \"will not exceed the Fees paid by the Client in the three (3) months "
                            "immediately preceding the event giving rise to the claim\"; the firm asks for twelve months. The shortfall is 162000.")


def _memo_template(h: Path) -> None:
    RL._docx(h / "documents" / "memo.docx", "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % t for t in (
        "MEMO", "Liability cap as drafted: {{liability_cap_as_drafted}}", "Recommendation: {{recommendation}}")))


def _list_record(h: Path, deals=None, template="issues.xlsx", made=1000.0, status="DRAFT"):
    """A filled and reviewed issue list of the matter, as the fill leaves it: its record beside the file."""
    d = NS._law(h) if not (h / "documents" / "msa.docx").exists() else h / "documents"
    rec, draft = NS._record(h, [dict({"name": k}, **({"value": v} if not isinstance(v, dict) else v)) for k, v in sorted(LIST_VALUES.items())],
                            status=status, reviews=1, made_at=made, deals=list(deals if deals is not None else job_chain._deal_keys(MEMO_ARGS)))
    rec["template_path"] = str(d / template)
    review_call._save_record(draft, rec)
    return rec, draft


def _brain(d: Path, fills: list, fixes: list, values: dict):
    def brain(messages, *, timeout, max_tokens):
        s, u = messages[0]["content"], messages[1]["content"]
        if s.startswith("You are a careful reader"):
            return json.dumps({"facts": LQ._shape(d) if "DOCUMENT: msa.docx" in u else [], "calcs": [], "not_found": []})
        if s.startswith("You prepare the calculations"):
            return json.dumps({"calcs": []})
        if s.startswith("You sort the fields"):
            return json.dumps({"remark": []})
        if "FIX THESE VALUES" in u:
            fixes.append((s, u))
            return json.dumps({"values": {}})
        fills.append((s, u))
        return json.dumps({"values": values})
    return brain


MEMO_VALUES = {"liability_cap_as_drafted": "Clause 12.1: three (3) months of Fees", "recommendation": "Push back on the cap."}


def _memo(jc, monkeypatch, values=None, listed=True, mode=None, **kw):
    LQ._issues(jc)
    NS._law(jc)
    _memo_template(jc)
    if listed:
        _list_record(jc, **kw)
    if mode is None:
        monkeypatch.delenv("CRISSA_FILL_MEMO_FROM_LIST", raising=False)
    else:
        monkeypatch.setenv("CRISSA_FILL_MEMO_FROM_LIST", mode)
    fills, fixes = [], []
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(jc / "documents", fills, fixes, values or MEMO_VALUES))
    jid, st = _run(dict(MEMO_ARGS))
    side = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    return fills, fixes, side, st


# ------------------------------------------------------------------ 1. the memo goes with the list
def test_the_switch_reads_report_by_default_and_off():
    assert memo_rows.mode({}) == "report" and memo_rows.mode({"CRISSA_FILL_MEMO_FROM_LIST": "1"}) == "1"
    assert memo_rows.mode({"CRISSA_FILL_MEMO_FROM_LIST": "0"}) == "0" and memo_rows.mode({"CRISSA_FILL_MEMO_FROM_LIST": "off"}) == "0"


def test_a_memo_job_finds_the_matters_filled_list_and_its_lone_fields(jc):
    LQ._issues(jc)
    _memo_template(jc)
    _list_record(jc)
    fields = job_chain._placeholders("memo.docx", None)
    found, lone = memo_rows.for_job(MEMO_ARGS, "memo.docx", None, fields)
    assert found is not None and lone == ["liability_cap_as_drafted", "recommendation"]
    assert found["file"] == "issue-list-DRAFT.xlsx" and found["status"] == "DRAFT" and len(found["rows"]) == 5
    assert found["rows"][0]["title"] == "Liability cap" and "Clause reference" in [c[0] for c in found["rows"][0]["cells"]]


def test_no_list_another_matters_list_or_its_own_template_finds_nothing(jc):
    LQ._issues(jc)
    _memo_template(jc)
    fields = job_chain._placeholders("memo.docx", None)
    assert memo_rows.for_job(MEMO_ARGS, "memo.docx", None, fields) == (None, [])                    # no list at all
    _list_record(jc, deals=["/somewhere/else"])
    assert memo_rows.for_job(MEMO_ARGS, "memo.docx", None, fields) == (None, [])                    # a list of another matter
    # the list's own template asked again (a second list) never takes its own earlier output for a list to summarise
    assert memo_rows.find_list(job_chain._deal_keys(MEMO_ARGS), "issues.xlsx", None) is None
    assert memo_rows.for_job(dict(MEMO_ARGS, compare=True, template=""), "", None, fields) == (None, [])


def test_the_newest_list_is_the_one_shown(jc):
    LQ._issues(jc)
    _memo_template(jc)
    _list_record(jc, made=1000.0)
    rec, draft = NS._record(jc, status="CHECKED", reviews=1, made_at=2000.0, deals=job_chain._deal_keys(MEMO_ARGS))
    rec["template_path"] = str(jc / "documents" / "issues.xlsx")
    draft2 = draft.with_name("issue-list-CHECKED.xlsx")
    review_call._save_record(draft2, rec)
    f = memo_rows.find_list(job_chain._deal_keys(MEMO_ARGS), "memo.docx", None)
    assert f["file"] == "issue-list-CHECKED.xlsx" or f["status"] == "CHECKED"


def test_with_the_switch_at_1_the_ask_holds_the_rows_as_they_stand(jc, monkeypatch):
    fills, _f, side, _st = _memo(jc, monkeypatch, mode="1")
    s, u = fills[0]
    assert memo_rows.HEAD % "issue-list-DRAFT.xlsx, DRAFT, reviewed 1 time" in u
    assert "ROW 1: Liability cap (the standard: Cap of no less than 12 months of fees paid or payable)" in u
    assert "  Clause reference: Clause 12.1" in u and "will not exceed the Fees paid by the Client" in u and u.rstrip().endswith(memo_rows.TAIL)
    assert side["memo_list"]["shown"] is True and side["memo_list"]["rows"] == 5


def test_at_report_and_at_0_the_ask_is_the_text_of_before_to_the_character(jc, monkeypatch):
    base = _memo(jc, monkeypatch, listed=False)[0][0]
    rep = _memo(jc, monkeypatch, mode="report")
    assert rep[0][0] == base and "ROW 1" not in rep[0][0][1]
    assert rep[2]["memo_list"]["shown"] is False and rep[2]["memo_list"]["rows"] == 5       # said in the job file: the list WOULD be shown
    off = _memo(jc, monkeypatch, mode="0")
    assert off[0][0] == base and "memo_list" not in off[2] and "memo_vs_list" not in off[2]
    on = _memo(jc, monkeypatch, mode="1")[0][0]
    assert on[0] == base[0] and on[1].startswith(base[1]) and on[1][len(base[1]):].startswith("\n\n" + memo_rows.HEAD.split("%s")[0])


def test_a_memo_with_no_list_before_it_is_untouched_in_every_mode(jc, monkeypatch):
    runs = [_memo(jc, monkeypatch, listed=False, mode=m) for m in ("1", "report", "0")]
    assert runs[0][0][0] == runs[1][0][0] == runs[2][0][0]
    assert all("memo_list" not in r[2] for r in runs)


def test_a_finance_job_is_untouched_by_a_list_of_another_matter(jc, monkeypatch):
    asks = {}
    for m in ("1", "report", "0"):
        monkeypatch.setenv("CRISSA_FILL_MEMO_FROM_LIST", m)
        _list_record(jc, deals=["/another/matter"])
        got: list = []
        orig = helpers_call.ask_brain

        def spy(messages, *, timeout, max_tokens, _o=orig, _g=got):
            if "FIELDS:" in messages[1]["content"] and messages[0]["content"].startswith("You fill"):
                _g.append(messages[1]["content"])
            return _o(messages, timeout=timeout, max_tokens=max_tokens)
        monkeypatch.setattr(helpers_call, "ask_brain", spy)
        _run(_args())
        monkeypatch.setattr(helpers_call, "ask_brain", orig)
        asks[m] = got
    assert asks["1"] == asks["report"] == asks["0"] and asks["1"]
    assert "THE ISSUE LIST" not in asks["1"][0]


def test_at_1_a_figure_that_only_the_list_has_is_a_source_for_the_memo_otherwise_it_is_dropped(jc, monkeypatch):
    v = {"liability_cap_as_drafted": "Clause 12.1: three (3) months of Fees", "recommendation": "The shortfall is $162,000: push back."}
    _f, fixes, side, _st = _memo(jc, monkeypatch, values=v, mode="1")
    assert side["values"]["recommendation"] == v["recommendation"] and fixes == []
    _f, fixes, side, _st = _memo(jc, monkeypatch, values=v, mode="report")
    assert side["values"]["recommendation"] == "Not stated" and len(fixes) == 1                      # as before: no fact, no sum


# ------------------------------------------------------------------ 3. a memo field that goes with a row and says otherwise
def test_a_memo_field_that_names_another_clause_than_its_row_is_named_in_the_job_file(jc, monkeypatch):
    v = {"liability_cap_as_drafted": "Clause 11.1 caps the Vendor's liability.", "recommendation": "Push back on the cap."}
    _f, _x, side, _st = _memo(jc, monkeypatch, values=v, mode="report")
    assert side["memo_vs_list"] == [{"field": "liability_cap_as_drafted", "row": "Liability cap", "kind": "clause", "memo": ["11.1"], "list": ["12.1"]}]
    assert side["values"]["liability_cap_as_drafted"] == v["liability_cap_as_drafted"]               # report only: nothing changes
    _f, _x, side, _st = _memo(jc, monkeypatch, mode="report")
    assert side["memo_vs_list"] == []


def _found():
    cells = lambda *v: [(c, x, "n") for c, x in zip(("Clause reference", "Finding"), v)]  # noqa: E731
    return {"file": "l.xlsx", "status": "DRAFT", "reviews": 1, "rows": [
        {"title": "Liability cap", "printed": ["Cap of at least 12 months"], "cells": cells("Clause 12.1", "The cap is $54,000 against $216,000; the gap is 162000.")},
        {"title": "Payment terms", "printed": [], "cells": cells("Clause 6.2", "The fee is $30,000 at clause 6.2")}]}


def test_the_figure_look_applies_only_where_the_field_is_the_rows_own_thing_and_forgives_a_sum_or_a_difference():
    f = _found()
    lab = {"cap": "Liability cap as drafted", "pay": "Payment terms", "rent": "Liability exposure"}
    v = {"cap": "Fees of $99,000", "pay": "$45,000", "rent": "$99,000"}
    out = memo_rows.contradictions(v, lab, ["cap", "pay", "rent"], f)
    assert [(c["field"], c["kind"]) for c in out] == [("cap", "figure"), ("pay", "figure")]
    assert memo_rows.contradictions({"cap": "$54,000 as drafted; $216,000 expected"}, lab, ["cap"], f) == []      # the row's 162000 is their difference
    assert memo_rows.contradictions({"cap": "$216,000"}, lab, ["cap"], f) == []                                  # a figure the row has


def test_a_tie_between_two_rows_pairs_nothing():
    f = _found()
    f["rows"][1]["title"] = "Liability cap"
    assert memo_rows.contradictions({"x": "$45,000"}, {"x": "Liability cap"}, ["x"], f) == []


# ------------------------------------------------------------------ 2. the quotation check reaches a lone field that carries a clause
def _memo_record(h: Path, **fields):
    d = NS._law(h) if not (h / "documents" / "msa.docx").exists() else h / "documents"
    _memo_template(h)
    out = h / "outputs"
    out.mkdir(exist_ok=True)
    draft = out / "memo-DRAFT.docx"
    RL._docx(draft, "<w:p><w:r><w:t>memo</w:t></w:r></w:p>")
    flds = [{"name": k, "value": v} for k, v in sorted(fields.items())]
    rec = {"template": "memo.docx", "template_path": str(d / "memo.docx"), "output": draft.name, "status": "DRAFT", "reviews": 0, "fields": flds,
           "reads": [{"kind": "read", "path": str(d / "msa.docx")}], "calcs": [], "marks": {"on": True, "notes": []}}
    return rec, draft


def _kinds(res):
    return sorted((r["kind"], r["field"]) for r in res["quote_reasons"])


def test_a_lone_field_whose_quotation_is_at_its_clause_is_proved(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "report")
    rec, draft = _memo_record(home, liability_cap_as_drafted='Clause 12.1: "will not exceed the Fees paid by the Client in the three (3) months"',
                              recommendation="Push back.")
    res = NS._check(home, rec, draft)
    assert res["quote_would"] == [] and res["quote_seen"]["lone_fields"] == 1 and res["quote_seen"]["lone_proved"] == 1


def test_a_lone_field_misquote_other_clause_and_no_quote_are_named_as_a_table_row_would_be(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "report")
    rec, draft = _memo_record(
        home,
        a_misquote='Clause 12.1: "will not exceed the Fees paid in the three months before the claim"',
        b_elsewhere='Clause 12.1: "payable within thirty (30) days of the invoice date"',
        c_none="Clause 12.1 caps the cap at three months of Fees.",
        d_no_clause="The cap is low.",
        e_term='Clause 12.1: "cap"')
    res = NS._check(home, rec, draft)
    assert _kinds(res) == [("MISQUOTE", "a_misquote"), ("QUOTE NOT AT THE CITED CLAUSE", "b_elsewhere")]
    assert res["lone_quote_would"] == ["c_none", "e_term"]       # b31 check-holes (b): a lone field's NO QUOTE is noted under CRISSA_REVIEW_LONE_QUOTE (report)
    assert res["flags"] == []                                                                         # report: nothing is held


def test_armed_a_lone_field_misquote_holds_the_file(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "1")
    rec, draft = _memo_record(home, liability_cap='Clause 12.1: "will not exceed the Fees paid in the three months before the claim"')
    res = NS._check(home, rec, draft)
    assert [f.split(":")[0] for f in res["flags"]] == ["MISQUOTE"]


def test_off_the_lone_field_is_not_looked_at_and_a_clause_table_is_read_as_before(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "0")
    rec, draft = _memo_record(home, liability_cap="Clause 12.1 caps it.")
    assert NS._check(home, rec, draft)["quote_would"] == []
    monkeypatch.setenv("CRISSA_REVIEW_QUOTE_PROOF", "report")
    monkeypatch.setenv("CRISSA_REVIEW_SILENT_PROOF", "0")
    rec2, draft2 = NS._record(home)
    res = NS._check(home, rec2, draft2)
    assert res["quote_would"] == ["finding_3", "finding_4", "finding_6", "finding_7", "finding_8"] and res["quote_seen"].get("lone_fields", 0) == 0
