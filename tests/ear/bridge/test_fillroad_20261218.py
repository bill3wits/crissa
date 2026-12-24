"""b30 12-18 (fillroad, S7 / S12): ONE whole road for 'fill the template'. The background job: the helpers are told the template's fields,
a calculation that did not run is retried and never kept as a sum, a value whose figure is in no fact or sum reads Not stated, a name
that points at one template is that template. The in-turn fill: a figure with no source is marked in the record and said in the
result; a whole-template fill from documents is handed to the background job; a single-value change stays in the turn. Fake brain."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_job_chain_20261216 as JC  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
import test_review_loop_20261214 as RL  # noqa: E402
from crissa_bridge import display_call, helpers_call, job_chain, job_queue, review_ledger, template_fill  # noqa: E402


def _outs(h):
    return sorted(p.name for p in (h / "outputs").glob("*")) if (h / "outputs").exists() else []


def test_helpers_are_told_the_templates_fields(jc, monkeypatch):
    seen = []
    base = JC._brain()

    def ask(messages, *, timeout, max_tokens):
        if messages[0]["content"].startswith("You are a careful reader"):
            seen.append(messages[1]["content"])
        return base(messages, timeout=timeout, max_tokens=max_tokens)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    JC._run(JC._args())
    assert seen and all(w in seen[0].lower() for w in ("price", "cap", "name", "sqft")), seen[0][:400]
    assert "name, price, NOI" in seen[0]                                   # the brain's own brief is kept


def test_a_calculation_that_did_not_run_is_not_a_sum_and_is_asked_again(jc, monkeypatch):
    rounds = []

    def ask(messages, *, timeout, max_tokens):
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith("You prepare the calculations"):
            rounds.append(user)
            if len(rounds) == 1:
                return json.dumps({"calcs": [{"label": "Cap rate", "action": "cap_rate", "args": {"noi": 1040000, "value": 16000000}},
                                              {"label": "DSCR", "action": "cap_rate", "args": {"noi": 1040000, "annual_debt_service": 0, "value": 16000000}}]})
            if len(rounds) == 2:
                assert "DID NOT RUN" in user and "DSCR" in user
                return json.dumps({"calcs": []})
            return json.dumps({"calcs": []})
        return JC._brain()(messages, timeout=timeout, max_tokens=max_tokens)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    jid, j = JC._run(JC._args())
    side = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    assert all(not s["result"].startswith("calculate stopped") for s in side["sums"])
    assert [s["label"] for s in side["sums"]] == ["Cap rate"]
    assert len(rounds) >= 2


def test_a_figure_in_no_fact_or_sum_reads_not_stated_in_the_file(jc, monkeypatch):
    vals = {"price": "$17,250,000", "cap": "6.5000%", "name": "Harbor Plaza", "sqft": "Not stated"}
    monkeypatch.setattr(helpers_call, "ask_brain", JC._brain(values=vals))
    jid, j = JC._run(JC._args())
    rec = json.loads((jc / "outputs" / "summary-DRAFT.review.json").read_text())
    got = {f["name"]: f["value"] for f in rec["fields"]}
    assert got["price"] == "Not stated" and got["cap"] == "6.5000%" and got["name"] == "Harbor Plaza"
    assert "17,250,000" not in json.dumps(rec["fields"])
    assert "no source" in j["steps"][2]["result"].lower()


def test_every_value_keeps_its_origin_in_the_record(jc):
    JC._run(JC._args())
    rec = json.loads((jc / "outputs" / "summary-DRAFT.review.json").read_text())
    org = {f["name"]: f.get("origin") for f in rec["fields"]}
    assert org["price"] == "document" and org["cap"] == "calculation" and org["sqft"] == "none"


def test_a_name_that_points_at_one_template_is_that_template(jc):
    a = JC._args(template="summary template")
    assert job_chain.validate(a) == ""
    assert a["template"].endswith("summary-template.xlsx")
    a = JC._args(template="no such sheet at all")
    assert "could not be found" in job_chain.validate(a)


# ---- the in-turn road
def _bridge(name, args):
    return RL._bridge(name, args)


def test_in_turn_figures_with_no_source_are_marked_and_said(jc):
    h = jc
    out = _bridge("fill_template", {"template_path": str(h / "documents" / "summary-template.xlsx"), "output_name": "inv",
                                    "values": {"price": "$16,000,000", "cap": "6.5%"}, "allow_unfilled": True})
    assert out.startswith("Wrote"), out
    assert "NO SOURCE" in out and "price" in out
    rec = json.loads((h / "outputs" / "inv-DRAFT.review.json").read_text())
    assert {f["name"]: f.get("origin") for f in rec["fields"]}["price"] == "untraced"


def test_in_turn_figures_read_and_calculated_trace(jc):
    h = jc
    src = h / "documents" / "deal.xlsx"
    _bridge("read_document", {"path": str(src)})
    _bridge("calculate", {"action": "cap_rate", "noi": 1040000, "value": 16000000, "label": "Cap rate"})
    out = _bridge("fill_template", {"template_path": str(h / "documents" / "summary-template.xlsx"), "output_name": "ok",
                                    "values": {"price": "$16,000,000", "cap": "6.5000%"}, "allow_unfilled": True})
    assert out.startswith("Wrote") and "no source" not in out, out
    rec = json.loads((h / "outputs" / "ok-DRAFT.review.json").read_text())
    org = {f["name"]: f.get("origin") for f in rec["fields"]}
    assert org["price"] == "document" and org["cap"] == "calculation"


def test_a_whole_template_fill_in_the_turn_is_handed_to_the_background_job(jc, monkeypatch):
    h = jc
    full = {"price": "$16,000,000", "cap": "6.5%", "name": "Harbor Plaza", "sqft": "27,700"}
    out = _bridge("fill_template", {"template_path": str(h / "documents" / "summary-template.xlsx"), "output_name": "whole", "values": full})
    assert "background" in out.lower() and "job-" in out, out
    assert not [n for n in _outs(h) if n.startswith("whole")]            # nothing was written in the turn
    j = job_queue.status("job-1")
    assert j and j["kind"] == "helpers" and j["args"]["template"].endswith("summary-template.xlsx")
    assert [Path(x["document"]).name for x in j["args"]["jobs"]] == ["deal.xlsx"]       # the template's own folder's documents, never the template


def test_a_single_value_change_stays_in_the_turn(jc):
    h = jc
    out = _bridge("fill_template", {"template_path": str(h / "documents" / "summary-template.xlsx"), "output_name": "one",
                                    "values": {"cap": "6.5%"}, "allow_unfilled": True})
    assert out.startswith("Wrote"), out


def test_the_hand_off_has_its_switch(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")
    h = jc
    full = {"price": "$16,000,000", "cap": "6.5%", "name": "Harbor Plaza", "sqft": "27,700"}
    out = _bridge("fill_template", {"template_path": str(h / "documents" / "summary-template.xlsx"), "output_name": "sw", "values": full})
    assert out.startswith("Wrote"), out


def test_one_unreadable_answer_is_asked_again_and_does_not_end_the_job(jc, monkeypatch):
    base, n = JC._brain(), {"sums": 0}

    def ask(messages, *, timeout, max_tokens):
        if messages[0]["content"].startswith("You prepare the calculations"):
            n["sums"] += 1
            if n["sums"] == 1:
                return "no json here"
        return base(messages, timeout=timeout, max_tokens=max_tokens)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    jid, j = JC._run(JC._args())
    assert j["state"] == "done"


def test_not_provided_and_its_kin_read_not_stated(jc, monkeypatch):
    vals = {"price": "$16,000,000", "cap": "6.5000%", "name": "Harbor Plaza", "sqft": "Not provided"}
    monkeypatch.setattr(helpers_call, "ask_brain", JC._brain(values=vals))
    JC._run(JC._args())
    rec = json.loads((jc / "outputs" / "summary-DRAFT.review.json").read_text())
    assert {f["name"]: f["value"] for f in rec["fields"]}["sqft"] == "Not stated"


def test_a_guess_with_a_deals_name_added_is_the_one_template_of_that_folder(jc):
    d = jc / "documents" / "Projects" / "Harbor Plaza"
    d.mkdir(parents=True)
    RL._xlsx(d / "template_summary_sheet.xlsx", {"Out": [["Price", "{{price}}"]]})
    RL._xlsx(d / "template_ic_memo_harbor_plaza.xlsx", {"Out": [["Price", "{{price}}"]]})
    RL._xlsx(d / "rent_roll.xlsx", {"S": [["a", 1]]})
    a = JC._args(template="Projects/Harbor Plaza/template_summary_sheet_harbor_plaza.xlsx",
                 jobs=[{"document": "Projects/Harbor Plaza/rent_roll.xlsx", "brief": "x"}])
    assert job_chain.validate(a) == "", a
    assert a["template"] == "Projects/Harbor Plaza/template_summary_sheet.xlsx"
    b = JC._args(template="Projects/Harbor Plaza/template_harbor_plaza_other.xlsx")
    assert "could not be found" in job_chain.validate(b)                  # two near files: nothing is guessed


def test_documents_beside_the_template_that_the_brain_left_out_are_added(jc):
    RL._xlsx(jc / "documents" / "terms.xlsx", {"S": [["Rate", 6.5]]})
    a = JC._args()                                                    # the brain named deal.xlsx only
    assert job_chain.validate(a) == ""
    assert sorted(Path(x["document"]).name for x in a["jobs"]) == ["deal.xlsx", "terms.xlsx"]
    assert all("template" not in x["document"] for x in a["jobs"])


def test_the_folder_documents_have_their_switch(jc, monkeypatch):
    monkeypatch.setenv("CRISSA_JOB_FILL_FOLDER_DOCS", "0")
    RL._xlsx(jc / "documents" / "terms.xlsx", {"S": [["Rate", 6.5]]})
    a = JC._args()
    job_chain.validate(a)
    assert [Path(x["document"]).name for x in a["jobs"]] == ["deal.xlsx"]


def test_a_calculation_with_a_figure_the_brain_made_up_is_refused_before_it_runs(jc, monkeypatch):
    asked = []

    def ask(messages, *, timeout, max_tokens):
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith("You prepare the calculations"):
            asked.append(user)
            if len(asked) == 1:
                return json.dumps({"calcs": [{"label": "Cap rate", "action": "cap_rate", "args": {"noi": 1040000, "value": 16000000}},
                                              {"label": "Coverage", "action": "cap_rate", "args": {"noi": 1040000, "value": 16000000, "annual_debt_service": 777123}}]})
            return json.dumps({"calcs": []})
        return JC._brain()(messages, timeout=timeout, max_tokens=max_tokens)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    jid, j = JC._run(JC._args())
    side = json.loads((jc / "jobs" / (jid + ".chain.json")).read_text())
    assert [s["label"] for s in side["sums"]] == ["Cap rate"]
    assert "777,123" in asked[1] or "777123" in asked[1]                     # the next round is told which figure has no source
    rec = json.loads((jc / "outputs" / "summary-DRAFT.review.json").read_text())
    assert all("777123" not in json.dumps(c) for c in rec["calcs"])


def test_the_templates_own_label_goes_with_each_field(jc):
    lab = job_chain.field_labels("summary-template.xlsx")
    assert lab == {"price": "Price", "cap": "Cap", "name": "Name", "sqft": "Sqft"}
    RL._xlsx(jc / "documents" / "terms-template.xlsx", {"Out": [["Interest Rate / Amort / Term", "{{rate_term}}"]]})
    assert job_chain.field_labels("terms-template.xlsx") == {"rate_term": "Interest Rate / Amort / Term"}
    (jc / "documents" / "memo-template.md").write_text("Lender: {{lender_name}}\n| Key risks | {{risks}} |\n")
    assert job_chain.field_labels("memo-template.md") == {"lender_name": "Lender", "risks": "Key risks"}
    assert "rate_term [Interest Rate / Amort / Term]" in job_chain.fields_line(["rate_term"], "terms-template.xlsx")


def test_helpers_and_the_brain_turns_see_the_labels(jc, monkeypatch):
    RL._xlsx(jc / "documents" / "summary-template.xlsx", {"Out": [["Interest Rate / Amort / Term", "{{price}}"], ["Cap", "{{cap}}"],
                                                               ["Name", "{{name}}"], ["Sqft", "{{sqft}}"]]})
    seen = []
    base = JC._brain()

    def ask(messages, *, timeout, max_tokens):
        seen.append(messages[1]["content"])
        return base(messages, timeout=timeout, max_tokens=max_tokens)
    monkeypatch.setattr(helpers_call, "ask_brain", ask)
    JC._run(JC._args())
    assert sum("Interest Rate / Amort / Term" in x for x in seen) >= 3          # a helper, the sums, the fill
