"""b31 S72: the SECOND strict-schema question of the absence-claim check (crissa_bridge.absence_claims): the kit picks candidate clauses with the
looser tie (at least half the point's concepts, document order, a measured cap), the brain says for each whether its words ADDRESS the point
(a closed enum), and only an 'addresses' answer makes the verdict clause_carries and, at 1, the hold. The first question gives each point its
SCOPE (a closed enum of the job's document names, or all); candidates come only from the scoped document."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_absence_claims_20261226 import F6, F8, SW, _spans, _rec, _check, _wrapped, _judged, need  # noqa: F401
from test_absence_claims_20261226 import home, law, jc, _env  # noqa: F401
import test_row_block_20261224 as RB
from crissa_bridge import review_call


def test_the_second_question_is_one_strict_closed_enum_schema_with_a_plain_wording():
    m = need()
    assert m.RESPONSE_FORMAT2["type"] == "json_schema" and m.RESPONSE_FORMAT2["json_schema"]["strict"] is True
    sch = m.RESPONSE_FORMAT2["json_schema"]["schema"]
    it = sch["properties"]["items"]["items"]
    ans = it["properties"]["answers"]["items"]
    assert it["required"] == ["n", "answers"] and ans["required"] == ["clause", "answer"] and ans["additionalProperties"] is False
    assert ans["properties"]["answer"] == {"type": "string", "enum": ["addresses", "does_not_address"]}
    for w in ("addresses", "does_not_address", "JSON", "own words"):
        assert w in m.ASK2_HEAD, w
    for w in ("wrong", "incorrect", "right", "keep", "should", "must", "missing", "absent", "silent", "Harborview", "affiliate"):
        assert w not in m.ASK2_HEAD.lower() and w not in m.SYSTEM2.lower(), w
    for t in (m.ASK2_HEAD, m.SYSTEM2):
        assert " she " not in t.lower() and " her " not in t.lower()


def test_the_first_question_gives_each_point_a_scope_from_the_jobs_own_document_names():
    m = need()
    rf = m.response_format(["lease.docx", "letter.txt", "lease.docx", "all"])
    pt = rf["json_schema"]["schema"]["properties"]["items"]["items"]["properties"]["absent"]["items"]
    assert pt["properties"]["scope"]["enum"] == ["all", "lease.docx", "letter.txt"] and rf["json_schema"]["strict"] is True
    assert "scope" in m.ASK_HEAD and "document" in m.ASK_HEAD
    assert m.document_names({"docs": [{"file": "/a/b/lease.docx"}, {"file": "letter.txt"}, {"file": "?"}, {"file": "/x/lease.docx"}, "junk"]}) == ["lease.docx", "letter.txt"]
    assert m.document_names({}) == [] and m.document_names(None) == []
    cells = [{"field": "finding_6", "title": "T", "finding": F6}]
    recs, unj = m.read_answer({"items": [{"n": 1, "absent": [{"point": "a", "scope": "letter.txt"}, {"point": "b", "scope": "nowhere.pdf"}]}]}, cells, ["lease.docx", "letter.txt"])
    assert unj == [] and recs[0]["scopes"] == ["letter.txt", "all"]                    # a scope that is no name of the job reads as all


def test_the_candidate_cap_is_the_measured_one():
    m = need()
    assert m.CAND_CAP == 3                    # the measured minimum: the stored rows' missed clause stands at rank 1 (rank 3 for one phrase of one row)


def test_candidates_are_the_clauses_with_half_the_concepts_in_document_order_capped(home):
    m = need()
    sp = _spans(home)
    c, known = m.candidates("return of the Security Deposit", "all", sp, review_call.concepts, cap=99)
    assert known and [x["clause"] for x in c][0] in ("6.1", "6.2", "6.3") and "6.3" in [x["clause"] for x in c]
    assert [x["clause"] for x in c] == sorted([x["clause"] for x in c], key=[y["clause"] for y in c].index)
    assert all(x["file"] and x["text"] for x in c)
    capped, _k = m.candidates("return of the Security Deposit", "all", sp, review_call.concepts)
    assert capped == c[:m.CAND_CAP]
    assert m.candidates("the amount of the total", "all", sp, review_call.concepts) == ([], False)


def test_scope_limits_the_candidates_to_the_scoped_document(home):
    m = need()
    sp = _spans(home)
    files = sorted(sp)
    assert files
    all_c, _k = m.candidates("return of the Security Deposit", "all", sp, review_call.concepts, cap=99)
    one, _k = m.candidates("return of the Security Deposit", files[0], sp, review_call.concepts, cap=99)
    assert {x["file"] for x in one} <= {files[0]}
    none, known = m.candidates("return of the Security Deposit", "no-such-file.pdf", sp, review_call.concepts, cap=99)
    assert none == [] and known is True and len(all_c) >= len(one)


def test_the_second_ask_shows_each_point_with_each_candidates_document_number_and_own_words():
    m = need()
    e = {"field": "finding_6", "sha": "x", "point": "return of the Security Deposit", "scope": "all", "no_concept": False,
         "candidates": [{"file": "lease.docx", "clause": "6.3", "place": "line 91", "text": "Landlord will return the Security Deposit within 45 days.", "answer": None},
                        {"file": "letter.txt", "clause": "3", "place": "line 2", "text": "Short.", "answer": None}]}
    t = m.ask2_text([e])
    assert t.startswith(m.ASK2_HEAD) and "POINT 1\nTEXT: return of the Security Deposit\nCLAUSES:\n" in t
    assert "1. lease.docx, clause 6.3: Landlord will return the Security Deposit within 45 days.\n2. letter.txt, clause 3: Short." in t
    assert "finding_6" not in t and "line 91" not in t


def test_only_a_complete_closed_answer_is_judged_anything_else_is_unjudged():
    m = need()
    mk = lambda pt: {"field": "finding_6", "sha": "x", "point": pt, "scope": "all", "no_concept": False,
                     "candidates": [{"file": "a", "clause": "1", "place": "", "text": "t", "answer": None}, {"file": "a", "clause": "2", "place": "", "text": "u", "answer": None}]}
    chunk = [mk("p1"), mk("p2"), mk("p3"), mk("p4")]
    obj = {"items": [{"n": 1, "answers": [{"clause": 1, "answer": "addresses"}, {"clause": 2, "answer": "does_not_address"}]},
                     {"n": 2, "answers": [{"clause": 1, "answer": "addresses"}]},                                       # clause 2 left without an answer
                     {"n": 3, "answers": [{"clause": 1, "answer": "maybe"}, {"clause": 2, "answer": "addresses"}]},      # outside the enum
                     ]}                                                                                                     # point 4 left out
    done, unj = m.read_answer2(obj, chunk)
    assert [d["point"] for d in done] == ["p1"] and [c["answer"] for c in done[0]["candidates"]] == ["addresses", "does_not_address"]
    assert all("text" not in c for c in done[0]["candidates"])
    assert [u["point"] for u in unj] == ["p2", "p3", "p4"] and all(u["error"] for u in unj)
    assert m.read_answer2("not an object", chunk) == ([], [{"field": "finding_6", "point": p, "error": "no answer for this point"} for p in ("p1", "p2", "p3", "p4")])


def test_run2_asks_per_list_in_chunks_and_a_point_with_no_candidate_needs_no_ask_and_a_failed_ask_is_unjudged():
    m = need()
    mk = lambda pt, k: {"field": "f", "sha": "s", "point": pt, "scope": "all", "no_concept": False,
                        "candidates": [{"file": "a", "clause": str(i + 1), "place": "", "text": "t", "answer": None} for i in range(k)]}
    todo = [mk("p%d" % i, 1) for i in range(m.POINTS_PER_CALL + 2)] + [mk("none", 0), dict(mk("noconcept", 0), no_concept=True)]
    calls: list = []

    def ask(system, user, rfmt):
        calls.append((system, user, rfmt))
        n = user.count("\nPOINT ") + (1 if user.startswith("POINT ") else 0)
        return {"items": [{"n": i, "answers": [{"clause": 1, "answer": "does_not_address"}]} for i in range(1, user.count("TEXT: p") + 1)]}
    done, unj, cost = m.run2(todo, ask)
    assert len(calls) == 2 and cost["calls"] == 2 and all(c[0] == m.SYSTEM2 and c[2] is m.RESPONSE_FORMAT2 for c in calls)
    assert unj == [] and len(done) == m.POINTS_PER_CALL + 2 + 2
    assert [d for d in done if d["point"] == "none"][0]["candidates"] == [] and [d for d in done if d["point"] == "noconcept"][0]["no_concept"] is True

    def boom(system, user, rfmt):
        raise OSError("brain down")
    done2, unj2, _c = m.run2(todo, boom)
    assert [d["point"] for d in done2] == ["none", "noconcept"] and len(unj2) == m.POINTS_PER_CALL + 2 and unj2[0]["error"] == "OSError"


def test_plan_keeps_a_held_drafts_judged_point_and_plans_only_the_new_ones(home):
    m = need()
    sp = _spans(home)
    recs = [{"field": "finding_6", "sha": m.sha(F6), "points": ["return of the Security Deposit", "a tenant audit right"], "scopes": ["all", "all"]}]
    prior = [dict(_judged(m, "finding_6", m.sha(F6), "return of the Security Deposit", [("lease.docx", "6.3", "l", "addresses")]))]
    kept, new = m.plan(recs, sp, review_call.concepts, prior)
    assert kept == prior and [e["point"] for e in new] == ["a tenant audit right"] and "candidates" in new[0]


def test_at_1_only_addresses_holds_does_not_address_and_unjudged_hold_nothing(home, monkeypatch):
    m = need()
    monkeypatch.setenv(SW, "1")
    base_rec, d0 = _rec(home, m, asked=False)
    base = _check(home, base_rec, d0)
    for answer, held in (("addresses", True), ("does_not_address", False)):
        rec, d = _rec(home, m)
        rec["absence_judged"] = [_judged(m, "finding_6", m.sha(F6), "return of the Security Deposit", [("lease.docx", "6.3", "line 91", answer)]),
                                 rec["absence_judged"][1]]
        res = _check(home, rec, d)
        assert any(f.startswith("ABSENCE CLAIM: finding_6") for f in res["flags"]) is held, answer
        assert [c["verdict"] for c in res["absence_claims"]][0] == ("clause_carries" if held else "no_clause")
    rec, d = _rec(home, m)
    rec["absence_judged"] = []
    rec["absence_unjudged"] = [{"field": "finding_6", "point": "return of the Security Deposit", "error": "no answer for this point"}]
    res = _check(home, rec, d)
    assert not any(f.startswith("ABSENCE") for f in res["flags"]) and res["absence_claims"] == []
    assert "second question was not answered for 2 point(s)" in res["absence_claims_status"] and "1 finding(s)" in res["absence_claims_status"]
    assert {k: v for k, v in res.items() if not k.startswith("absence")}["flags"] == base["flags"]


def test_the_hold_names_only_the_clauses_judged_to_address_the_point(home, monkeypatch):
    m = need()
    monkeypatch.setenv(SW, "1")
    rec, d = _rec(home, m)
    rec["absence_judged"] = [_judged(m, "finding_6", m.sha(F6), "return of the Security Deposit",
                                     [("lease.docx", "6.1", "line 80", "does_not_address"), ("lease.docx", "6.3", "line 91", "addresses"), ("lease.docx", "17.1", "line 300", "does_not_address")]),
                             rec["absence_judged"][1]]
    res = _check(home, rec, d)
    why = next(w for w in res["why"] if w["kind"] == "ABSENCE CLAIM")
    assert "clause 6.3 of lease.docx" in why["says"] and "6.1" not in why["says"] and "17.1" not in why["says"]


# ------------------------------------------------------------------ the chain
def test_at_report_the_second_question_is_asked_per_list_after_the_first_and_the_record_carries_the_judged_points(law, monkeypatch):
    m = need()
    log, log2 = [], []
    _wrapped(monkeypatch, {"two (2) years": ["the length of the term"]}, log, log2)
    monkeypatch.setenv(SW, "report")
    _jid, side, st = RB._go(law, monkeypatch, {})
    assert st["state"] == "done" and len(log) == 1 and len(log2) <= 1
    rec = RB._rec(law, "il-DRAFT.review.json")
    judged = rec.get("absence_judged")
    assert judged is not None and all(set(e) >= {"field", "sha", "point", "scope", "candidates", "no_concept"} for e in judged)
    assert all(c["answer"] in ("addresses", "does_not_address") for e in judged for c in e["candidates"])
    assert all(len(e["candidates"]) <= m.CAND_CAP for e in judged)
    assert rec["status"] == "DRAFT"


def test_a_second_question_the_brain_cannot_answer_never_stops_the_job_and_nothing_is_held(law, monkeypatch):
    m = need()
    inner = RB._brain

    def wrap(d, rec, **kw):
        base = inner(d, rec, **kw)

        def brain(messages, *, timeout, max_tokens, **kw):
            s, u = messages[0]["content"], messages[1]["content"]
            if s == m.SYSTEM:
                items = [{"n": int(b.split("\n", 1)[0]), "call": "no_call", "absent": [{"point": "the length of the term", "scope": "all"}]} for b in u.split("FINDING ")[1:]]
                return json.dumps({"items": items})
            if s == m.SYSTEM2:
                raise OSError("brain down")
            return base(messages, timeout=timeout, max_tokens=max_tokens)
        return brain
    monkeypatch.setattr(RB, "_brain", wrap)
    monkeypatch.setenv(SW, "1")
    _jid, side, st = RB._go(law, monkeypatch, {})
    assert st["state"] == "done"
    rec = RB._rec(law, "il-DRAFT.review.json")
    assert not any(str(f).startswith("ABSENCE") for f in rec.get("last_flags") or [])
    assert all(u["error"] == "OSError" for u in rec.get("absence_unjudged") or [] if u.get("point"))


def test_every_ask_of_the_chain_still_equals_the_base_at_0(law, monkeypatch):
    gold = json.loads(RB.GOLDEN.read_text())
    log: list = []
    _wrapped(monkeypatch, {}, log, [])
    monkeypatch.setenv(SW, "0")
    got = RB._scenario(law, monkeypatch)
    assert json.loads(json.dumps(got, sort_keys=True)) == gold and log == []


def test_the_two_questions_document_list_is_the_fills_list_for_the_same_job():
    from crissa_bridge import quote_field
    m = need()
    d = {"docs": [{"file": "/a/b/lease.docx"}, {"file": "letter.txt"}, {"file": "?"}, {"file": "/x/lease.docx"}, "junk", {"file": ""}]}
    assert m.document_names(d) == quote_field.document_names(d) == ["lease.docx", "letter.txt"]
    assert m.document_names(None) == quote_field.document_names(None) == []
    import inspect
    assert "quote_field.document_names" in inspect.getsource(m.document_names)            # one function, no second copy
