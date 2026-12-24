"""12-23 (build 30, 'checked means the finding is right', JOB 2: the sentence). Invented text only; no brain, no outside call.
C4. A worked-out figure inside a SENTENCE names its calculation and both places in the file's footnote (CRISSA_WORKED_NOTE_SENTENCE, 1 | 0);
    a document place is named before the form's own text. The calculation's own label reaches the ledger as its own key.
C5. 'A gap against a standard the documents themselves meet': a checked calculation, whose result stands in a field, that uses the row's
    own standard figure S while a document (not the form) states S itself (CRISSA_REVIEW_STANDARD_MET, report | 1 | 0).
D.  The meaning question (CRISSA_REVIEW_MEANING, 0 | report): asked only in the judge's thread, holds nothing, recorded."""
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
from test_review_loop_20261214 import home, _bridge  # noqa: E402,F401  (the fixtures)
from crissa_bridge import calculate_call, helpers_call, judge_call, review_call, review_ledger, template_fill  # noqa: E402

pytestmark = pytest.mark.usefixtures("home")           # the identified User for calculate

HEAD = ["#", "Checklist item", "Firm's standard position", "Clause reference", "Finding", "Note"]
INSURANCE = "Liability and errors-and-omissions cover of at least $2,000,000"
SENT = "The firm carries $10,000,000 of cover, a gap of 8,000,000 against the $2,000,000 the contract requires"
MSA = "The vendor shall carry cover of not less than two million dollars ($2,000,000) per claim"
FIRM = "The firm carries liability cover of $10,000,000 in total"


def _u(file, place, text, form=False):
    u = {"file": file, "place": place, "text": text, "kind": "cell"}
    if form:
        u["form"] = True
    return u


def _calc(expr="10000000 - 2000000", label="Cover gap"):
    args = {"action": "expr", "expression": expr}
    res = calculate_call.run(calculate_call.NAME, dict(args))
    return {"kind": "calc", "ts": 1.0, "args": dict(args, label=label), "result": res, "label": label}


# ------------------------------------------------------------------ C4. the footnote
def test_a_worked_sentence_note_names_the_calculation_and_both_places():
    units = [_u("02_msa.xlsx", "Terms!B5", MSA), _u("06_firm.xlsx", "Cover!B2", FIRM)]
    note = template_fill._worked_note("Insurance", SENT, [_calc()], units)
    assert note == ("* Insurance: worked out, not stated in the documents: Cover gap: 10,000,000 - 2,000,000 gives 8,000,000. "
                    "Inputs: 10,000,000 in 06_firm.xlsx, Cover!B2; 2,000,000 in 02_msa.xlsx, Terms!B5."), note


def test_a_document_place_is_named_before_the_forms_own_text():
    units = [_u("checklist.xlsx", "Checklist!C14", INSURANCE, form=True), _u("02_msa.xlsx", "Terms!B5", MSA), _u("06_firm.xlsx", "Cover!B2", FIRM)]
    note = template_fill._worked_note("Insurance", SENT, [_calc()], units)
    assert "2,000,000 in 02_msa.xlsx, Terms!B5" in note and "Checklist" not in note, note


def test_a_sentence_with_no_calculation_and_the_switch_0_are_today(monkeypatch):
    units = [_u("02_msa.xlsx", "Terms!B5", MSA)]
    assert template_fill._worked_note("Insurance", SENT, [], units) == \
        "* Insurance: worked out, not stated in the documents (from figures the documents state)."
    monkeypatch.setenv("CRISSA_WORKED_NOTE_SENTENCE", "0")
    assert template_fill._worked_note("Insurance", SENT, [_calc()], units) == \
        "* Insurance: worked out, not stated in the documents (from figures the documents state)."


def test_a_single_figure_note_is_unchanged():
    c = _calc("1040000 / 16000000", "Cap")
    note = template_fill._worked_note("Cap", "6.5000%", [c], [])
    assert note.startswith("* Cap: worked out, not stated in the documents: Cap: ") and "gives 6.5000%" in note, note


# ------------------------------------------------------------------ the label's own key
def test_the_calculations_label_reaches_the_record_and_not_the_result(home):
    review_ledger.clear()
    out = helpers_call._run_calc({"action": "expr", "args": {"expression": "10000000 - 2000000"}, "label": "Cover gap"})
    assert out["result"].startswith("Result"), out
    ev = review_ledger.snapshot()["calcs"][-1]
    assert ev.get("label") == "Cover gap" and "label" not in ev["args"]


# ------------------------------------------------------------------ C5
def _deal(home: Path, standard="At least $2,000,000 of cover", doc_states=MSA, extra=None):
    docs = home / "documents"
    RL._xlsx(docs / "02_msa.xlsx", {"Terms": [["Clause", "Text"], ["Insurance", doc_states]]})
    RL._xlsx(docs / "06_firm.xlsx", {"Cover": [["Item", "Text"], ["Own cover", FIRM]]})
    t = docs / "issue.xlsx"
    RL._xlsx(t, {"Issues": [HEAD, ["1", "Insurance", standard, "{{clause_1}}", "{{finding_1}}", "{{note_1}}"]]})
    for p in (docs / "02_msa.xlsx", docs / "06_firm.xlsx", t):
        _bridge("read_document", {"path": str(p)})
    return t


def _fill(home, t, value, expr="10000000 - 2000000", out="iss"):
    if expr:
        _bridge("calculate", {"action": "expr", "expression": expr, "label": "Cover gap"})
    o = _bridge("fill_template", {"template_path": str(t), "output_name": out, "values": {
        "clause_1": "Terms clause", "finding_1": value, "note_1": "Check with the partner"}})
    assert "Wrote" in o, o
    draft = [p.name for p in (home / "outputs").glob(out + "-DRAFT.*") if not p.name.endswith(".json")][0]
    return draft


def _review(home, draft):
    res = _bridge("review_deliverable", {"deliverable": draft})
    return res, json.loads((home / "outputs" / (Path(draft).stem + ".review.json")).read_text())


def test_a_gap_against_a_standard_a_document_meets_is_reported(home, monkeypatch):
    monkeypatch.delenv("CRISSA_REVIEW_STANDARD_MET", raising=False)
    t = _deal(home)
    d = _fill(home, t, SENT)
    res, rec = _review(home, d)
    assert res.startswith("REVIEW PASSED"), res
    assert rec["standard_met_would"] == ["finding_1"]
    monkeypatch.setenv("CRISSA_REVIEW_STANDARD_MET", "1")
    d1 = _fill(home, t, SENT, out="iss1")
    res1, rec1 = _review(home, d1)
    assert res1.startswith("REVIEW FAILED"), res1
    assert "STANDARD MET BY NUMBER" in res1 and "02_msa.xlsx" in res1 and "06_firm.xlsx" in res1, res1
    monkeypatch.setenv("CRISSA_REVIEW_STANDARD_MET", "0")
    d0 = _fill(home, t, SENT, out="iss0")
    res0, rec0 = _review(home, d0)
    assert res0.startswith("REVIEW PASSED") and "standard_met_would" not in rec0


def test_a_small_standard_and_a_standard_no_document_states_report_nothing(home, monkeypatch):
    monkeypatch.delenv("CRISSA_REVIEW_STANDARD_MET", raising=False)
    t = _deal(home, standard="Notice of no more than 60 days before the term ends", doc_states="Notice is 45 days before the term ends")
    d = _fill(home, t, "Notice runs 45 days, 15 days short of the 60 days", expr="60 - 45")
    res, rec = _review(home, d)
    assert rec["standard_met_would"] == [], rec
    t2 = _deal(home, standard="Uptime of at least 99.5% a month", doc_states="Uptime is 99.9% a month")
    d2 = _fill(home, t2, "Uptime is 99.9%, 0.4 above the 99.5% standard", expr="99.9 - 99.5", out="iss2")
    res2, rec2 = _review(home, d2)
    assert rec2["standard_met_would"] == [], rec2


def test_the_standard_met_rule_is_pure_and_names_the_other_figure():
    fixed = {"finding_1": [(INSURANCE, "Firm's standard position")]}
    fields = [{"name": "finding_1", "value": SENT}]
    units = [_u("02_msa.xlsx", "Terms!B5", MSA), _u("06_firm.xlsx", "Cover!B2", FIRM), _u("checklist.xlsx", "Checklist!C14", INSURANCE, form=True)]
    hits = review_call.standard_met(fields, [_calc()], [{"status": "OK"}], fixed, units)
    assert len(hits) == 1 and hits[0]["field"] == "finding_1"
    msg = hits[0]["message"]
    assert "2,000,000" in msg and "02_msa.xlsx, Terms!B5" in msg and "10,000,000" in msg and "06_firm.xlsx, Cover!B2" in msg, msg
    assert "Checklist" not in msg
    only_form = [u for u in units if u.get("form")]
    assert review_call.standard_met(fields, [_calc()], [{"status": "OK"}], fixed, only_form) == []


# ------------------------------------------------------------------ D. the meaning question
def _rec_with_sentence():
    return {"fields": [{"name": "finding_1", "value": SENT + "*", "starred": True, "mark": "worked"},
                       {"name": "clause_1", "value": "Terms clause"}],
            "calcs": [_calc()]}


def test_meaning_items_are_built_from_the_record():
    units = [_u("02_msa.xlsx", "Terms!B5", MSA), _u("06_firm.xlsx", "Cover!B2", FIRM)]
    items = review_call.meaning_items(_rec_with_sentence(), units, fixed={"finding_1": [(INSURANCE, "x")]}, labels={"finding_1": "Insurance"})
    assert len(items) == 1
    it = items[0]
    assert it["field"] == "finding_1" and it["label"] == "Insurance" and it["sentence"].startswith("The firm carries")
    assert it["calc_label"] == "Cover gap" and "10,000,000" in it["calc"]
    places = [i["place"] for i in it["inputs"]]
    assert any("06_firm.xlsx" in p for p in places) and any("02_msa.xlsx" in p for p in places)
    assert any("not less than two million" in i["words"] for i in it["inputs"])
    assert review_call.meaning_items({"fields": [{"name": "f", "value": "6.5%"}], "calcs": [_calc("1+1")]}, units) == []


def _stub(calls, reply):
    def ask(messages):
        calls.append(messages)
        return reply
    return ask


def _two_drafts(home, monkeypatch):
    monkeypatch.delenv("CRISSA_REVIEW_STANDARD_MET", raising=False)
    t = _deal(home)
    return _fill(home, t, SENT, out="a"), _fill(home, t, SENT, out="b")


def test_the_meaning_reviewer_never_runs_in_a_turn(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_MEANING", "report")
    calls: list = []
    monkeypatch.setattr(review_call, "ask_brain", _stub(calls, "[]"))
    a, b = _two_drafts(home, monkeypatch)
    res, rec = _review(home, a)
    assert res.startswith("REVIEW PASSED") and calls == [] and "meaning" not in rec
    reply = json.dumps([{"item": 1, "fits": False, "why": "8,000,000 is the firm cover against itself"}])
    with review_call.trusted():
        out, det = review_call.run_detail("review_deliverable", {"deliverable": b}, ask=_stub(calls, reply))
    assert len(calls) == 1 and out.startswith("REVIEW PASSED"), out


def test_its_answer_is_recorded_and_holds_nothing(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_MEANING", "report")
    a, b = _two_drafts(home, monkeypatch)
    calls: list = []
    reply = json.dumps([{"item": 1, "fits": False, "why": "8,000,000 is the firm cover against itself"}])
    with review_call.trusted():
        out, det = review_call.run_detail("review_deliverable", {"deliverable": b}, ask=_stub(calls, reply))
    assert out.startswith("REVIEW PASSED"), out
    rec = json.loads((home / "outputs" / (Path(b).stem + ".review.json")).read_text())
    m = rec["meaning"]
    assert m["mode"] == "report" and m["asked"] == 1 and m["answers"][0]["fits"] is False and m["answers"][0]["field"] == "finding_1"


def test_an_unusable_answer_is_no_answer(home, monkeypatch):
    monkeypatch.setenv("CRISSA_REVIEW_MEANING", "report")
    a, b = _two_drafts(home, monkeypatch)
    items = review_call.meaning_items(_rec_with_sentence(), [_u("02_msa.xlsx", "Terms!B5", MSA), _u("06_firm.xlsx", "Cover!B2", FIRM)])
    for reply in ("I do not know", "[]", json.dumps([{"item": 1, "fits": False, "why": "wrong party"}]),
                  json.dumps([{"item": 1, "fits": "maybe", "why": "8,000,000"}])):
        ans = review_call.meaning_answers(reply, items)
        assert len(ans) == 1 and ans[0]["fits"] is None, (reply, ans)
    ok = review_call.meaning_answers(json.dumps([{"item": 1, "fits": True, "why": "10,000,000 and 2,000,000 are the right places"}]), items)
    assert ok[0]["fits"] is True


def test_mode_0_asks_nothing_and_writes_no_key(home, monkeypatch):
    monkeypatch.delenv("CRISSA_REVIEW_MEANING", raising=False)
    a, b = _two_drafts(home, monkeypatch)
    calls: list = []
    with review_call.trusted():
        out, det = review_call.run_detail("review_deliverable", {"deliverable": b}, ask=_stub(calls, "[]"))
    assert calls == [] and out.startswith("REVIEW PASSED")
    rec = json.loads((home / "outputs" / (Path(b).stem + ".review.json")).read_text())
    assert "meaning" not in rec


def test_the_judge_waits_on_the_gate_when_the_mode_is_on(home, monkeypatch):
    a, b = _two_drafts(home, monkeypatch)
    job = {"args": {"name": b, "out_dir": str(home / "outputs")}}
    monkeypatch.delenv("CRISSA_REVIEW_MEANING", raising=False)
    assert judge_call._uses_brain(job) is False
    monkeypatch.setenv("CRISSA_REVIEW_MEANING", "report")
    assert judge_call._uses_brain(job) is True
    plain = {"args": {"name": "nothing-DRAFT.xlsx", "out_dir": str(home / "outputs")}}
    assert judge_call._uses_brain(plain) is False
