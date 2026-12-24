"""12-23 (law-office rehearsal: a memo value quoted a figure the brain worked out in its head, e.g. 216,000 = twelve months of 18,000; the
source check found no source and the whole value became 'Not stated'). CRISSA_FILL_SUM_REPAIR: before the repair ask, ONE ask lets the brain
LIST the calculation behind such a figure; it is run through the same guards as step_sums. 1 = a value whose figures then all trace is kept
(origin calculation); report = the round runs and is logged in d['sum_repair_report'], nothing changes; 0 = no ask. A stand-in answers: no brain."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain  # noqa: E402

FEE = {"file": "msa.docx", "facts": [{"fact": "Monthly fee", "figure": "$18,000", "place": "p2", "quote": "monthly fee of $18,000"}]}
VALUE = "The cap should be 216,000 (twelve months of fees)"
FIELDS = ["cap_finding", "term"]


def _d():
    return {"docs": [dict(FEE)], "sums": []}


def _run(monkeypatch, sumfix, fix=None, mode=None, cmp_=False, values=None, d=None):
    """sumfix: dict answer | Exception | None. Returns (result, d, asks[(label, user)])."""
    if mode is None:
        monkeypatch.delenv("CRISSA_FILL_SUM_REPAIR", raising=False)
    else:
        monkeypatch.setenv("CRISSA_FILL_SUM_REPAIR", mode)
    asks = []

    def ask(system, user, *, label, max_tokens=2500):
        asks.append((label, user, system, max_tokens))
        if label.startswith("sumfix-"):
            if isinstance(sumfix, Exception):
                raise sumfix
            return sumfix if sumfix is not None else {"calcs": []}
        return fix if fix is not None else {"values": {}}
    monkeypatch.setattr(job_chain, "_ask", ask)
    monkeypatch.setattr(job_chain, "fields_line", lambda fields, template, roots=None: ", ".join(fields))
    monkeypatch.setattr(job_chain, "template_of", lambda a: "t.xlsx")
    monkeypatch.setattr(job_chain, "_roots", lambda a: None)
    monkeypatch.setattr(job_chain, "_work_sum", lambda *a, **k: None)
    d = d if d is not None else _d()
    vals = dict(values or {"cap_finding": VALUE, "term": "five years"})
    return job_chain._trace_and_repair(d, vals, FIELDS, "", cmp_, {}, "job-9"), d, asks


def _good(expr="18000 * 12"):
    return {"calcs": [{"label": "twelve months of fees", "action": "expr", "args": {"expression": expr}}]}


def test_value_kept_when_calculation_gives_the_figure(jc, monkeypatch):
    (values, org, dropped), d, asks = _run(monkeypatch, _good())
    assert values["cap_finding"] == VALUE and org["cap_finding"] == "calculation" and dropped == []
    assert any(s.get("repair") is True and "216,000" in s["result"] for s in d["sums"])
    assert [a[0] for a in asks] == ["sumfix-job-9"]


def test_the_ask_is_the_foremans_wording(jc, monkeypatch):
    _r, d, asks = _run(monkeypatch, _good())
    label, user, system, mt = asks[0]
    assert system == job_chain.SUMS_SYSTEM and mt == 1200
    assert user.startswith("FIELDS: cap_finding\n\n" + job_chain._facts_text(d)) or user.startswith("FIELDS: cap_finding\n\nDOCUMENT")
    assert ("\n\nTHESE VALUES QUOTE A FIGURE THAT IS IN NO FACT AND NO SUM. For each such figure that follows from figures of the facts or "
            "the sums above, list the calculation that gives it. A figure that follows from nothing above gets no calculation.\n"
            "- cap_finding = %s (no source: 216,000)" % VALUE) in user


def test_wrong_result_keeps_nothing_and_today_repair_follows(jc, monkeypatch):
    (values, org, dropped), d, asks = _run(monkeypatch, _good("18000 * 11"))
    assert values["cap_finding"] == "Not stated" and org["cap_finding"] == "none" and len(dropped) == 1
    assert [a[0] for a in asks] == ["sumfix-job-9", "fixfill-job-9"]


def test_input_without_source_is_refused_not_run(jc, monkeypatch):
    (values, org, dropped), d, asks = _run(monkeypatch, _good("17500 * 12"))
    assert values["cap_finding"] == "Not stated"
    assert not any(s.get("repair") for s in d["sums"]) and d["sums"] == []
    assert [a[0] for a in asks] == ["sumfix-job-9", "fixfill-job-9"]


@pytest.mark.parametrize("answer", [RuntimeError("down"), None, {"calcs": "x"}])
def test_error_or_no_calcs_is_todays_road(jc, monkeypatch, answer):
    (values, org, dropped), d, asks = _run(monkeypatch, answer)
    assert values["cap_finding"] == "Not stated"
    assert [a[0] for a in asks] == ["sumfix-job-9", "fixfill-job-9"]


def test_mode_zero_makes_no_sumfix_ask(jc, monkeypatch):
    (values, org, dropped), d, asks = _run(monkeypatch, _good(), mode="0")
    assert [a[0] for a in asks] == ["fixfill-job-9"] and values["cap_finding"] == "Not stated" and d["sums"] == []


def test_report_mode_logs_and_changes_nothing(jc, monkeypatch):
    (values, org, dropped), d, asks = _run(monkeypatch, _good(), mode="report")
    assert [a[0] for a in asks] == ["sumfix-job-9", "fixfill-job-9"]
    assert values["cap_finding"] == "Not stated" and d["sums"] == []
    rep = d["sum_repair_report"]
    assert "cap_finding" in str(rep) and "216,000" in str(rep)


def test_compare_and_no_bad_value_make_no_sumfix_ask(jc, monkeypatch):
    _r, d, asks = _run(monkeypatch, _good(), cmp_=True)
    assert not any(a[0].startswith("sumfix") for a in asks)
    _r, d, asks = _run(monkeypatch, _good(), values={"cap_finding": "Fee of $18,000", "term": "five years"})
    assert asks == []


def test_a_different_number_keeps_nothing(jc, monkeypatch):
    # the brain lists a calculation giving 54,000 while the value quotes 216,000
    (values, org, dropped), d, asks = _run(monkeypatch, _good("18000 * 3"))
    assert values["cap_finding"] == "Not stated"
