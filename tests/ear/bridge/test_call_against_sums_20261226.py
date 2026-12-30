"""b31 S76: THE CALL AS DATA, checked against the kit's own limit sums (CRISSA_REVIEW_CALL_AGAINST_SUMS 0 | report | 1, ships report).
The first post-fill question (absence_claims) gains per finding a closed answer "call" (meets / does_not_meet / no_call). The checker sets the call beside
the kit's OWN checked limit sums for the same row (label starts with the row's title; inside / outside is the kit's calc_limit verdict): every sum of the
row agrees and the call says the opposite = call_against_sums (report: a would-record; 1: a hold). No arithmetic and no word list is added here."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_not_stated_proof_20261226 as NSPT  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
from test_absence_claims_20261226 import F6, F8, SW, home, law, jc, _env, need, _wrapped  # noqa: E402,F401
from crissa_bridge import job_chain, review_call  # noqa: E402

CALL = "CRISSA_REVIEW_CALL_AGAINST_SUMS"


def _limit(label, value, limit, kind="at_most"):
    args = {"action": "limit_check", "value": value, "limit": limit, "limit_kind": kind, "value_unit": "days", "limit_unit": "days", "label": label}
    return {"kind": "calc", "ts": 1.0, "args": args, "result": review_call.rerun(args), "label": label}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    monkeypatch.delenv(CALL, raising=False)


# ------------------------------------------------------------------ the switch and the added question
def test_the_switch_reads_report_by_default_and_0_and_1():
    m = need()
    assert m.CALL_ENV == CALL
    assert m.call_mode({}) == "report" and m.call_mode({CALL: "0"}) == "0" and m.call_mode({CALL: "1"}) == "1" and m.call_mode({CALL: "on"}) == "1"
    import json as _j
    cfg = _j.load(open(ROOT / "config" / "crissa-wall-defaults.json"))
    assert cfg["env"][CALL] == "report" and CALL in cfg["why"]


def test_the_added_answer_is_a_closed_enum_asked_in_the_same_question_and_without_it_the_question_is_as_before():
    m = need()
    rf = m.response_format(["lease.docx"], call=True)
    it = rf["json_schema"]["schema"]["properties"]["items"]["items"]
    assert it["required"] == ["n", "call", "absent"] and it["properties"]["call"] == {"type": "string", "enum": ["meets", "does_not_meet", "no_call"]}
    assert rf["json_schema"]["strict"] is True and it["additionalProperties"] is False
    assert m.response_format(["lease.docx"]) == m.response_format(["lease.docx"], call=False)
    assert "call" not in m.response_format(["lease.docx"])["json_schema"]["schema"]["properties"]["items"]["items"]["properties"]
    cells = [{"field": "finding_6", "title": "T", "finding": F6}]
    assert m.ask_text(cells) == m.ask_text(cells, call=False) and m.ask_text(cells).startswith(m.ASK_HEAD)
    t = m.ask_text(cells, call=True)
    for w in ('"call"', "meets", "does_not_meet", "no_call", "printed standard", "Not stated"):
        assert w in t.split("FINDINGS")[0], w
    for w in ("wrong", "incorrect", "should", "must", "expect", "usually"):
        assert w not in t.split("FINDINGS")[0].lower(), w


def test_a_call_is_read_into_the_record_and_a_call_outside_the_enum_leaves_the_finding_unjudged():
    m = need()
    cells = [{"field": "finding_6", "title": "T", "finding": F6}, {"field": "finding_8", "title": "U", "finding": F8}]
    obj = {"items": [{"n": 1, "call": "meets", "absent": []}, {"n": 2, "call": "perhaps", "absent": []}]}
    recs, unj = m.read_answer(obj, cells, (), call=True)
    assert [(r["field"], r["call"]) for r in recs] == [("finding_6", "meets")] and [u["field"] for u in unj] == ["finding_8"]
    recs, unj = m.read_answer({"items": [{"n": 1, "absent": []}]}, cells[:1], (), call=True)
    assert recs == [] and len(unj) == 1
    recs, unj = m.read_answer({"items": [{"n": 1, "absent": []}]}, cells[:1], ())
    assert len(recs) == 1 and "call" not in recs[0]                        # the S71 / S72 shape, unchanged


def test_a_held_drafts_answer_without_a_call_is_asked_again_when_the_call_is_wanted():
    m = need()
    a = {"field": "finding_6", "title": "T", "finding": F6}
    prior = [{"field": "finding_6", "sha": m.sha(F6), "points": [], "scopes": []}]
    assert m.todo([a], prior, []) == [] and m.todo([a], prior, [], need_call=True) == [a]
    assert m.todo([a], [dict(prior[0], call="meets")], [], need_call=True) == []


def test_run_asks_with_the_call_schema_when_the_call_is_wanted():
    m = need()
    cells = [{"field": "finding_6", "title": "T", "finding": F6}]
    seen: list = []

    def ask(s, u, rf):
        seen.append((u, rf))
        return {"items": [{"n": 1, "call": "does_not_meet", "absent": []}]}
    new, unj, cost = m.run(cells, [], [], ask, names=(), call=True)
    assert new[0]["call"] == "does_not_meet" and seen[0][1] == m.response_format((), call=True) and '"call"' in seen[0][0]


# ------------------------------------------------------------------ the comparison (pure)
def _sum(label, inside, result="Limit: at most 30 days. Value: 45 days. 45 days is 15 days over the limit: outside the limit."):
    return {"label": label, "result": result, "inside": inside}


def _rec(m, call, field="finding_6", text=F6):
    return {"field": field, "sha": m.sha(text), "points": [], "scopes": [], "call": call}


def test_the_call_against_every_agreeing_sum_is_recorded_and_everything_else_is_noted_only():
    m = need()
    vals = {"finding_6": F6, "finding_8": F8}
    out = m.call_against([_rec(m, "meets")], vals, {"finding_6": [_sum("Security deposit: return: a", False), _sum("Security deposit: return: b", False)]})
    assert out["would"] == [{"field": "finding_6", "call": "meets", "sums": [{"label": "Security deposit: return: a", "result": _sum("x", 0)["result"], "inside": False},
                                                                           {"label": "Security deposit: return: b", "result": _sum("x", 0)["result"], "inside": False}]}]
    out = m.call_against([_rec(m, "does_not_meet")], vals, {"finding_6": [_sum("s", True)]})
    assert [w["field"] for w in out["would"]] == ["finding_6"]
    for call, ins in (("meets", True), ("does_not_meet", False)):              # the call and the sums agree
        assert m.call_against([_rec(m, call)], vals, {"finding_6": [_sum("s", ins)]})["would"] == []
    n = m.call_against([_rec(m, "meets")], vals, {"finding_6": [_sum("s", False), _sum("t", True)]})
    assert n["would"] == [] and n["noted"] == [{"field": "finding_6", "call": "meets", "note": "the row's sums disagree among themselves"}]
    n = m.call_against([_rec(m, "meets")], vals, {})
    assert n["would"] == [] and n["noted"][0]["note"] == "no limit sum was made for this row"
    n = m.call_against([_rec(m, "no_call")], vals, {"finding_6": [_sum("s", False)]})
    assert n["would"] == [] and n["noted"][0]["note"] == "the finding makes no call"
    n = m.call_against([_rec(m, "meets")], vals, {"finding_6": [dict(_sum("s", None))]})
    assert n["would"] == [] and "no inside or outside" in n["noted"][0]["note"]
    st = m.call_against([_rec(m, "meets")], {"finding_6": F6 + " Changed."}, {"finding_6": [_sum("s", False)]})
    assert st["would"] == [] and st["stale"] == ["finding_6"]
    assert m.call_against([{"field": "finding_6", "sha": m.sha(F6), "points": [], "scopes": []}], vals, {"finding_6": [_sum("s", False)]})["would"] == []   # no call asked


def test_the_hold_states_the_call_and_each_sum_with_its_result_and_never_says_which_answer_to_keep():
    m = need()
    e = {"field": "finding_6", "call": "meets", "sums": [{"label": "Security deposit: return: limit check", "result": "Limit: at most 30 days. Value: 45 days. 45 days is 15 days over the limit: outside the limit.", "inside": False}]}
    says, fix = m.call_hold_words(e)
    assert says == ("the finding says the documents meet the row's printed standard, and the limit sum made for this row says: "
                    "'Security deposit: return: limit check': Limit: at most 30 days. Value: 45 days. 45 days is 15 days over the limit: outside the limit. (outside the limit)")
    assert fix == ("finding_6: read this row again against the limit sum above and the clause it rests on: give, between double quotation marks, three words or more in "
                   "a row of that clause, copied letter for letter, then say what its figures are and whether the call you wrote agrees with them; then fill again under a new name")
    says2, _f = m.call_hold_words(dict(e, call="does_not_meet", sums=e["sums"] * 2))
    assert says2.startswith("the finding says the documents do not meet the row's printed standard, and the limit sums made for this row say: ")
    for t in (says, fix, says2):
        for w in ("keep", "wrong", "incorrect", "remove", " she ", " her "):
            assert w not in t.lower(), w


# ------------------------------------------------------------------ the checker
def _checked(home, call, calcs, value_text=None, asked=True, **kw):
    rec, draft = NSPT._record(home)
    for f in rec["fields"]:
        if f["name"] == "finding_6":
            f["value"] = value_text or F6
    rec["calcs"] = calcs
    if asked:
        rec["absence_asked"] = [{"field": "finding_6", "sha": need().sha(value_text or F6), "points": [], "scopes": [], "call": call}]
        rec["absence_judged"] = []
    rec.update(kw)
    return rec, draft


def _go(home, rec, draft):
    return review_call.check(rec, draft, roots=[home / "documents", home])


SUM_OUT = lambda: _limit("Security deposit: return: limit check", 45, 30)         # 45 days against at most 30: outside (both figures stand in the lease)
SUM_ON = lambda: _limit("Security deposit: return: limit check", 45, 45)          # on the limit, at most: inside


def test_at_report_a_meets_call_beside_an_outside_sum_is_recorded_and_nothing_is_held(home, monkeypatch):
    base = _go(home, *_checked(home, "meets", [SUM_OUT()], asked=False))
    monkeypatch.setenv(SW, "report")
    res = _go(home, *_checked(home, "meets", [SUM_OUT()]))
    w = res["call_against_sums_would"]
    assert [x["field"] for x in w] == ["finding_6"] and w[0]["call"] == "meets" and w[0]["sums"][0]["inside"] is False and "outside the limit" in w[0]["sums"][0]["result"]
    assert w[0]["sums"][0]["label"] == "Security deposit: return: limit check"
    assert res["flags"] == base["flags"] and res["fixes"] == base["fixes"]


def test_at_1_the_row_is_held_with_the_call_and_the_sum_named_and_a_matching_call_passes(home, monkeypatch):
    monkeypatch.setenv(SW, "report")
    monkeypatch.setenv(CALL, "1")
    base = _go(home, *_checked(home, "meets", [SUM_OUT()], asked=False))
    res = _go(home, *_checked(home, "meets", [SUM_OUT()]))
    new = [f for f in res["flags"] if f not in base["flags"]]
    assert len(new) == 1 and new[0].startswith("CALL AGAINST SUMS: finding_6")
    why = next(w for w in res["why"] if w["kind"] == "CALL AGAINST SUMS")
    assert why["field"] == "finding_6" and "documents meet the row's printed standard" in why["says"] and "outside the limit" in why["says"]
    assert res["fixes"][-1].startswith("finding_6: read this row again against the limit sum above and the clause it rests on")
    assert next(r for r in res["rows"] if r["field"] == "finding_6")["status"] == "CALL AGAINST SUMS"
    ok = _go(home, *_checked(home, "does_not_meet", [SUM_OUT()]))                       # the call agrees with the sum
    assert not any(f.startswith("CALL AGAINST") for f in ok["flags"]) and ok["call_against_sums_would"] == []
    held = _go(home, *_checked(home, "does_not_meet", [SUM_ON()]))
    assert any(f.startswith("CALL AGAINST SUMS: finding_6") for f in held["flags"])


def test_sums_that_disagree_a_row_with_no_sum_and_no_call_hold_nothing_at_1(home, monkeypatch):
    monkeypatch.setenv(SW, "report")
    monkeypatch.setenv(CALL, "1")
    for call, calcs in (("meets", [SUM_OUT(), SUM_ON()]), ("meets", []), ("no_call", [SUM_OUT()]), ("meets", [_limit("Audit right: limit check", 45, 30)])):
        res = _go(home, *_checked(home, call, calcs))
        assert not any(f.startswith("CALL AGAINST") for f in res["flags"]) and res["call_against_sums_would"] == [], (call, len(calcs))


def test_without_the_answer_the_status_says_not_asked_and_at_0_nothing_is_added_to_the_result(home, monkeypatch):
    monkeypatch.setenv(SW, "report")
    res = _go(home, *_checked(home, "meets", [SUM_OUT()], asked=False))
    assert res["call_against_sums_status"] == "not asked: the list holds no call of a finding (the question was not asked, or was asked without it)"
    assert res["call_against_sums_would"] == []
    monkeypatch.setenv(CALL, "0")
    res0 = _go(home, *_checked(home, "meets", [SUM_OUT()]))
    assert not any(k.startswith("call_against") for k in res0)
    monkeypatch.delenv(CALL)
    monkeypatch.setenv(SW, "0")                                                          # the first question's switch off: nothing is recorded (the base, to the character)
    res00 = _go(home, *_checked(home, "meets", [SUM_OUT()], asked=False))
    assert not any(k.startswith("call_against") for k in res00)


def test_a_cell_changed_after_the_ask_is_not_judged_against_the_sums(home, monkeypatch):
    monkeypatch.setenv(SW, "report")
    monkeypatch.setenv(CALL, "1")
    rec, d = _checked(home, "meets", [SUM_OUT()])
    for f in rec["fields"]:
        if f["name"] == "finding_6":
            f["value"] = F6 + " A sentence added by a later hand."
    res = _go(home, rec, d)
    assert not any(f.startswith("CALL AGAINST") for f in res["flags"]) and "1 finding(s) changed since the question" in res["call_against_sums_status"]


def test_the_hold_reaches_the_fix_round_and_the_record_keeps_the_would(home, monkeypatch):
    monkeypatch.setenv(SW, "report")
    monkeypatch.setenv(CALL, "1")
    rec, d = _checked(home, "meets", [SUM_OUT()])
    res = _go(home, rec, d)
    rec2 = dict(rec, status="DRAFT", reviews=1, last_reasons=res["why"], last_fixes=res["fixes"])
    held = job_chain.held_from_record("issue-list-DRAFT", rec2, [f["name"] for f in rec["fields"]])
    assert "finding_6" in held["named"] and any(r["kind"] == "CALL AGAINST SUMS" for r in held["reasons"])


# ------------------------------------------------------------------ the chain
def test_at_default_the_chain_asks_the_call_in_the_one_question_and_the_record_carries_it(law, monkeypatch):
    m = need()
    log: list = []
    _wrapped(monkeypatch, {}, log, [])
    monkeypatch.setenv(SW, "report")
    _jid, side, st = RB._go(law, monkeypatch, {})
    assert st["state"] == "done" and len(log) == 1 and '"call"' in log[0].split("FINDINGS")[0]
    rec = RB._rec(law, "il-DRAFT.review.json")
    assert rec["absence_asked"] and all(r["call"] == "no_call" for r in rec["absence_asked"])


def test_with_the_switch_at_0_the_chains_first_question_is_the_one_of_s72(law, monkeypatch):
    m = need()
    log: list = []
    _wrapped(monkeypatch, {}, log, [])
    monkeypatch.setenv(SW, "report")
    monkeypatch.setenv(CALL, "0")
    RB._go(law, monkeypatch, {})
    assert len(log) == 1 and '"call"' not in log[0] and log[0].startswith(m.ASK_HEAD)
    rec = RB._rec(law, "il-DRAFT.review.json")
    assert all("call" not in r for r in rec["absence_asked"])


def test_every_ask_of_the_chain_equals_the_base_at_the_first_switch_0(law, monkeypatch):
    gold = json.loads(RB.GOLDEN.read_text())
    log: list = []
    _wrapped(monkeypatch, {}, log, [])
    monkeypatch.setenv(SW, "0")
    got = RB._scenario(law, monkeypatch)
    assert json.loads(json.dumps(got, sort_keys=True)) == gold and log == []
