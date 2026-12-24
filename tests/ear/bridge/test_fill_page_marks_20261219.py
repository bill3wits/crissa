"""b30 12-19 (the foreman's joins of the fill job's work steps and the draft marks): the fill step on the work page carries the star, the
footnote and a true source for every field; the page draws them; a footnote names a re-run sum once. No port, no card."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import crissa_work_steps as ws  # noqa: E402
from crissa_bridge import job_chain, template_fill  # noqa: E402

REC = {"origins": {"noi": "document", "dscr": "document", "coc": "calculation", "risks": "calculation", "roof": "none", "units": "document"},
       "docs": [{"file": "t12.xlsx", "facts": [{"fact": "NOI", "figure": "552,800", "place": "T12!B15", "file": "t12.xlsx"},
                                              {"fact": "Units", "figure": "24", "place": "page 1", "file": "om.pdf"},
                                              {"fact": "Rent", "figure": "$831,000", "place": "page 2", "file": "om.pdf"}]}],
       "sums": [{"label": "Cash on cash", "result": "cash on cash = 2.731%"}, {"label": "DSCR", "result": "DSCR 1.199x"}]}


def test_a_stated_field_names_its_document_and_place():
    assert job_chain._field_source("noi", "552800", REC) == "t12.xlsx T12!B15"
    assert job_chain._field_source("units", "24", REC) == "om.pdf page 1"


def test_a_worked_out_field_names_its_sum_first():
    assert job_chain._field_source("coc", "2.731%", REC) == "calculate: Cash on cash"
    assert job_chain._field_source("dscr", "1.199x", REC) == "calculate: DSCR"          # no fact states it: the sum that gives it


def test_a_short_figure_inside_a_longer_one_is_not_a_source():
    assert job_chain._field_source("x", "2,400 SF", REC) == ""                           # '24' is not '2,400'
    assert job_chain._field_source("risks", "The OM states annual rent of $831,000, the roll less.", REC) == "om.pdf page 2"


def test_not_stated_has_no_source():
    assert job_chain._field_source("roof", "Not stated", REC) == ""


def test_the_fill_step_carries_the_star_and_the_footnote(monkeypatch):
    sent = []
    monkeypatch.setattr(job_chain, "_work", lambda jid, ev="step", **kw: (sent.append((ev, kw)) or True))
    monkeypatch.setattr(job_chain, "template_of", lambda a: "/x/summary.xlsx")
    det = {"banner": "DRAFT - not yet checked", "fields": [
        {"name": "coc", "value": "2.731%", "starred": True, "mark": "worked", "footnote": "* Cash on cash: worked out.", "shown": "2.731%*"},
        {"name": "noi", "value": "552800"}]}
    job_chain._work_fill("job-1", {}, REC, {"coc": "2.731%", "noi": "552800", "roof": "Not stated"}, ["coc", "noi", "roof"],
                         {"name": "summary-DRAFT.xlsx"}, det)
    step = [kw for ev, kw in sent if ev == "step"][0]
    f = {x["name"]: x for x in step["detail"]["fields"]}
    assert f["coc"]["shown"] == "2.731%*" and f["coc"]["footnote"].startswith("* Cash on cash") and f["coc"]["source"] == "calculate: Cash on cash"
    assert "shown" not in f["noi"] and f["noi"]["source"] == "t12.xlsx T12!B15"
    assert step["detail"]["banner"] == "DRAFT - not yet checked"
    built = ws.build_step("fill_template", {"template_path": "/x/summary.xlsx"}, "Wrote summary-DRAFT.xlsx", step["detail"], 0)
    assert built["stage"] == "template_fill" and built["payload"]["banner"] == "DRAFT - not yet checked"
    assert {x["name"]: x for x in built["payload"]["fields"]}["coc"]["footnote"]


def test_a_source_the_step_names_is_not_guessed_over():
    earlier = [{"stage": "calc", "seq": 3, "payload": {"result": "NOI 552800"}}]
    out = ws.guess_sources([{"name": "noi", "value": "552800", "source": "t12.xlsx T12!B15"}, {"name": "b", "value": "552800"}], earlier)
    assert out[0]["source"] == "t12.xlsx T12!B15" and out[1]["source"] == "calculate #3"


def test_the_page_draws_the_red_draft_the_star_and_the_notes():
    html = (ROOT / "display" / "crissa-work.html").read_text(encoding="utf-8")
    assert "draft-mark" in html and "#c00000" in html
    assert "esc(r.shown || r.value)" in html and "fill-notes" in html and "r.footnote" in html


def test_a_sum_run_twice_is_named_once_in_the_footnote():
    c = {"args": {"action": "cap_rate", "label": "cap_rate", "noi": "1040000", "value": "16000000"}, "result": "cap rate = 6.5000%"}
    one = template_fill._worked_note("Cap", "6.5000%", [dict(c)], [])
    two = template_fill._worked_note("Cap", "6.5000%", [dict(c), dict(c)], [])
    assert one == two and "worked out" in one


def test_a_figure_no_document_states_and_a_sum_gives_is_starred_whatever_its_label(monkeypatch):
    from crissa_bridge import review_ledger
    calc = {"args": {"action": "dscr", "label": "DSCR", "noi": "552800", "debt_service": "461049.04"}, "result": "DSCR = 1.199x"}
    monkeypatch.setattr(review_ledger, "snapshot", lambda: {"reads": [], "calcs": [calc]})
    assert template_fill._calc_gives("1.199x", [calc]) and not template_fill._calc_gives("552,800", [calc])       # an input is not given
    plan = template_fill._marks_plan({"dscr_t12": "1.199x", "name": "Pacific Palms"}, {"dscr_t12": "document", "name": "document"},
                                     {"dscr_t12", "name"}, "", [])
    assert plan["dscr_t12"]["kind"] == "worked" and "worked out" in plan["dscr_t12"]["note"] and "name" not in plan


def test_a_coverage_sum_takes_the_mortgage_sums_payment_or_is_refused():
    d = {"sums": [{"label": "payment", "result": "Monthly Payment: $38,420.75 | Annual Debt Service: $461,049.04 | Total Paid (360 mo): $13,831,471.19"},
                  {"label": "interest", "result": "Result: 390,000 (exact: 390000)"}]}
    bad = {"action": "cap_rate", "args": {"noi": 552800, "value": 9600000, "annual_debt_service": 390000, "equity_invested": 3360000}}
    good = {"action": "cap_rate", "args": {"noi": 552800, "value": 9600000, "annual_debt_service": 461049.04, "equity_invested": 3360000}}
    why = job_chain._payment_disagrees(bad, d)
    assert "461,049.04" in why and "390000" in why
    assert job_chain._payment_disagrees(good, d) == ""
    assert job_chain._payment_disagrees({"action": "cap_rate", "args": {"noi": 1, "value": 2}}, d) == ""           # no payment asked: nothing to say
    none = {"sums": [d["sums"][1]], "docs": [{"facts": [{"fact": "Loan", "figure": "$6,240,000", "quote": "30-year amortization"}],
                                              "calcs": [{"label": "Annual Debt Service", "result": "Result: 390,000 (exact: 390000)"}]}]}
    assert "run mortgage first" in job_chain._payment_disagrees(bad, none)                                         # the interest alone, no mortgage SUM
    io = {"sums": [], "docs": [{"facts": [{"fact": "Loan", "figure": "$6,240,000", "quote": "interest-only for the full term"}]}]}
    assert job_chain._payment_disagrees(bad, io) == ""                                                             # the documents say interest-only
    stated = {"sums": [], "docs": [{"facts": [{"fact": "Annual debt service", "figure": "$390,000", "quote": "debt service $390,000"}]}]}
    assert job_chain._payment_disagrees(bad, stated) == ""                                                         # a document states it
    helper = {"sums": [], "docs": [{"facts": [], "calcs": [{"label": "payment", "result": d["sums"][0]["result"]}]}]}
    assert "461,049.04" in job_chain._payment_disagrees(bad, helper) and job_chain._payment_disagrees(good, helper) == ""
    two = {"sums": [d["sums"][0], {"label": "b", "result": "Monthly Payment: $1.00 | Annual Debt Service: $12.00"}]}
    assert job_chain._payment_disagrees(bad, two) == ""                                                             # two loans: left alone
