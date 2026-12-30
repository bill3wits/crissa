"""12-26 (build 31, S71 absence-claims). Invented text only; no brain, no outside call, no rehearsal folder read (every finding below is COPIED
from the stored lease records qf1B1-lease-2, qf2B1-lease-3, cwd1A1-lease-1 and the audit rows of the right lists).

The fault, counted on the stored lease runs: a row QUOTES a real clause and then says in prose that the documents do not address some point
('The Lease does not expressly allow affiliate or successor transfers without consent', 'No return provision is stated'), while another clause
of the documents carries the point. Every existing check passes it: the row does not read Not stated (S68's search proof never sees it).

CRISSA_FILL_ABSENCE_CLAIMS (code default and shipped value 0):
  0       nothing is asked and nothing is recorded: every ask, list and checker result is as without this module, to the character.
  report  after the fill (before the review) ONE strict-schema question reads the list's finding cells and answers, per cell, the points the
          finding says the documents do not address (a short phrase each, in the finding's own words). The answer goes into the list's record
          (absence_asked); the checker's look for a clause that carries each point (the kit's own subject match) goes into absence_claims.
          Nothing is held.
  1       the same, and a row whose point a clause carries is HELD (kind ABSENCE CLAIM) with the clause NAMED with its document; the fix line
          asks for that clause's words quoted and whether they address the point; it never says which answer to keep.
A refused or unreadable answer = no claim recorded and the fact kept (never a hold from a failed question)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_not_stated_proof_20261226 as NSPT  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
import test_law_quote_20261224 as LQ  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture the law fixture uses)
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import job_chain, review_call  # noqa: E402

SW = "CRISSA_FILL_ABSENCE_CLAIMS"
ENVS = (SW, "CRISSA_REVIEW_NOT_STATED_PROOF", "CRISSA_REVIEW_QUOTE_PROOF", "CRISSA_REVIEW_SILENT_PROOF", "CRISSA_REVIEW_QUOTE_RUN",
        "CRISSA_REVIEW_NOT_STATED_SAYS", "CRISSA_REVIEW_FIX_LINE_IN_FORCE", "CRISSA_CLAUSE_WITH_DOCUMENT", "CRISSA_FILL_IN_FORCE_SHOWN")

F6 = ('Clause 6.3 states: "Landlord will return the Security Deposit, less any amount properly applied, within forty-five (45) days". '
      "The Lease does not address the return of the Security Deposit. Meets.")                       # a WRONG absence claim: 6.3 is the return clause
F8 = ("No clause in the documents provides a tenant audit right over the landlord's operating-expense records. "
      "Clause 5.3 gives a statement of the actual Operating Expenses and nothing on audit.")         # a RIGHT absence claim


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ENVS:
        monkeypatch.delenv(k, raising=False)


def need():
    try:
        from crissa_bridge import absence_claims
    except ImportError:
        pytest.fail("crissa_bridge.absence_claims does not exist yet")
    return absence_claims


# ------------------------------------------------------------------ the switch
def test_the_switch_reads_0_by_default_and_report_and_1():
    m = need()
    assert m.mode({}) == "0" and m.mode({SW: "nonsense"}) == "0" and m.mode({SW: "off"}) == "0"
    assert m.mode({SW: "report"}) == "report" and m.mode({SW: " Report "}) == "report"
    assert m.mode({SW: "1"}) == "1" and m.mode({SW: "on"}) == "1"
    assert m.on({SW: "report"}) and m.on({SW: "1"}) and not m.on({})


def test_the_shipped_value_is_0_and_the_switch_is_registered_with_a_why_line():
    wd = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert wd["env"][SW] == "0" and len(wd["why"][SW]) > 80
    assert SW in (ROOT / "config" / "crissa-switches.json").read_text()
    assert "absence_claims" in (ROOT / "config" / "crissa-packages.json").read_text()


# ------------------------------------------------------------------ the question: its words and its strict schema
def test_the_question_is_one_strict_schema_asked_of_the_findings_and_states_facts_and_what_to_do():
    m = need()
    assert m.RESPONSE_FORMAT["type"] == "json_schema" and m.RESPONSE_FORMAT["json_schema"]["strict"] is True
    sch = m.RESPONSE_FORMAT["json_schema"]["schema"]
    assert sch["required"] == ["items"] and sch["additionalProperties"] is False
    it = sch["properties"]["items"]["items"]
    assert it["required"] == ["n", "absent"] and it["additionalProperties"] is False
    pt = it["properties"]["absent"]["items"]
    assert pt["required"] == ["point", "scope"] and pt["additionalProperties"] is False and pt["properties"]["point"] == {"type": "string"}
    assert pt["properties"]["scope"] == {"type": "string", "enum": ["all"]} and it["properties"]["n"] == {"type": "integer"}   # no document names given: all only
    for w in ("the documents do not address", "short phrase", "the finding's own words", "an empty list", "JSON"):
        assert w in m.ASK_HEAD, w
    for w in ("Harborview", "affiliate", "Lease", "Vendor", "finding_", "never", "Do not", "must not"):
        assert w not in m.ASK_HEAD, w
    for t in (m.ASK_HEAD, m.SYSTEM):
        assert " she " not in t.lower() and " her " not in t.lower()


def test_the_ask_text_numbers_the_cells_and_shows_each_row_and_finding():
    m = need()
    cells = [{"field": "finding_6", "title": "Security deposit: return", "finding": F6}, {"field": "finding_8", "title": "Audit right", "finding": F8}]
    t = m.ask_text(cells)
    assert t.startswith(m.ASK_HEAD) and "FINDING 1\nROW: Security deposit: return\nTEXT: " + F6 in t
    assert "FINDING 2\nROW: Audit right\nTEXT: " + F8 in t
    assert "finding_6" not in t                                    # the field names are the kit's, never shown to the brain


# ------------------------------------------------------------------ reading the answer
def test_a_good_answer_becomes_records_with_the_finding_hash_and_the_points_trimmed():
    m = need()
    cells = [{"field": "finding_6", "title": "T", "finding": F6}, {"field": "finding_8", "title": "U", "finding": F8}, {"field": "finding_9", "title": "V", "finding": "Meets."}]
    obj = {"items": [{"n": 1, "absent": [{"point": "  the return of the Security Deposit ", "scope": "all"}, {"point": "", "scope": "all"},
                                         {"point": "the return of the Security Deposit", "scope": "all"}]},
                     {"n": 2, "absent": [{"point": "a tenant audit right over the landlord's operating-expense records", "scope": "all"}]}, {"n": 3, "absent": []}]}
    recs, unj = m.read_answer(obj, cells)
    assert unj == []
    assert recs[0]["field"] == "finding_6" and recs[0]["sha"] == m.sha(F6) and recs[0]["points"] == ["the return of the Security Deposit"] and recs[0]["scopes"] == ["all"]
    assert recs[1]["points"] == ["a tenant audit right over the landlord's operating-expense records"]
    assert recs[2]["points"] == []


def test_a_missing_or_broken_item_is_unjudged_with_the_reason_and_no_record():
    m = need()
    cells = [{"field": "finding_6", "title": "T", "finding": F6}, {"field": "finding_8", "title": "U", "finding": F8}]
    recs, unj = m.read_answer({"items": [{"n": 2, "absent": "not a list"}]}, cells)
    assert recs == [] and [u["field"] for u in unj] == ["finding_6", "finding_8"]
    assert unj[0]["error"] == "no answer for this finding" and unj[1]["error"] == "the answer breaks the schema"
    recs, unj = m.read_answer("not an object", cells)
    assert recs == [] and len(unj) == 2


def test_a_point_is_capped_in_length_and_number():
    m = need()
    cells = [{"field": "finding_6", "title": "T", "finding": F6}]
    pts = [{"point": "point %d" % i, "scope": "all"} for i in range(12)] + [{"point": "x" * 500, "scope": "all"}]
    recs, _u = m.read_answer({"items": [{"n": 1, "absent": pts}]}, cells)
    assert len(recs[0]["points"]) == m.POINTS_PER_CELL and all(len(p) <= m.POINT_CHARS for p in recs[0]["points"])


def test_run_asks_once_for_the_cells_no_earlier_ask_answered_and_never_raises():
    m = need()
    cells = [{"field": "finding_6", "title": "T", "finding": F6}, {"field": "finding_8", "title": "U", "finding": F8}]
    calls: list = []

    def ask(system, user, rfmt):
        calls.append((system, user, rfmt))
        return {"items": [{"n": 1, "absent": [{"point": "a", "scope": "all"}]}]}
    new, unj, cost = m.run(cells, [], [], ask)
    assert len(calls) == 1 and calls[0][0] == m.SYSTEM and calls[0][2] == m.response_format(()) and cost["calls"] == 1
    assert [r["field"] for r in new] == ["finding_6"] and [u["field"] for u in unj] == ["finding_8"]
    calls.clear()
    new2, unj2, _c = m.run(cells, new, [], ask)                      # finding_6 is answered; finding_8 was unjudged and is asked again
    assert len(calls) == 1 and "FINDING 1\nROW: U" in calls[0][1] and "ROW: T" not in calls[0][1]
    calls.clear()
    new3, _u3, c3 = m.run(cells, new + new2, [], ask)
    assert calls == [] and new3 == [] and c3["calls"] == 0

    def boom(system, user, rfmt):
        raise OSError("brain down")
    new4, unj4, _c4 = m.run(cells, [], [], boom)
    assert new4 == [] and [u["field"] for u in unj4] == ["finding_6", "finding_8"] and unj4[0]["error"] == "OSError"


def test_a_cell_whose_text_changed_is_asked_again_and_an_unchanged_one_keeps_its_answer():
    m = need()
    a = {"field": "finding_6", "title": "T", "finding": F6}
    prior = [{"field": "finding_6", "sha": m.sha(F6), "points": ["x"]}]
    assert m.todo([a], prior, []) == []
    assert m.todo([dict(a, finding=F6 + " Added words.")], prior, []) == [dict(a, finding=F6 + " Added words.")]
    assert m.sha("  A   b\n c ") == m.sha("A b c") and m.sha("A b c") != m.sha("A b d")


# ------------------------------------------------------------------ the kit's own match (review_call.concepts) and its verdict
def _spans(home):
    rec, _d = NSPT._record(home)
    units, _n = review_call.source_units(rec["reads"], [home / "documents", home], template_path=rec["template_path"])
    return review_call._proof_spans(review_call.clause_spans(units))


def _judged(m, field, sha, point, answers, scope="all", no_concept=False):
    return {"field": field, "sha": sha, "point": point, "scope": scope, "no_concept": no_concept,
            "candidates": [{"file": f, "clause": c, "place": pl, "answer": an} for f, c, pl, an in answers]}


def test_a_clause_the_brain_says_addresses_the_point_is_named_with_its_document_and_place():
    m = need()
    rec = [{"field": "finding_6", "sha": m.sha(F6), "points": ["return of the Security Deposit"], "scopes": ["all"]}]
    j = [_judged(m, "finding_6", m.sha(F6), "return of the Security Deposit", [("lease.docx", "6.3", "line 91", "addresses"), ("lease.docx", "17.1", "line 300", "does_not_address")])]
    c = m.judge(rec, {"finding_6": F6}, j)["claims"]
    assert len(c) == 1 and c[0]["verdict"] == "clause_carries" and c[0]["point"] == "return of the Security Deposit"
    assert c[0]["clauses"] == [{"file": "lease.docx", "clause": "6.3", "place": "line 91"}]


def test_a_point_no_candidate_addresses_is_no_clause_and_a_point_with_no_concept_is_no_concept():
    m = need()
    rec = [{"field": "finding_8", "sha": m.sha(F8), "points": ["a tenant audit right", "the amount of the total", "x"], "scopes": ["all", "all", "all"]}]
    j = [_judged(m, "finding_8", m.sha(F8), "a tenant audit right", [("lease.docx", "5.3", "line 5", "does_not_address")]),
         _judged(m, "finding_8", m.sha(F8), "the amount of the total", [], no_concept=True),
         _judged(m, "finding_8", m.sha(F8), "x", [])]
    c = m.judge(rec, {"finding_8": F8}, j)["claims"]
    assert [x["verdict"] for x in c] == ["no_clause", "no_concept", "no_clause"] and all(x["clauses"] == [] for x in c)


def test_a_point_with_no_second_answer_is_not_judged_and_holds_nothing():
    m = need()
    rec = [{"field": "finding_6", "sha": m.sha(F6), "points": ["return of the Security Deposit"], "scopes": ["all"]}]
    assert m.judge(rec, {"finding_6": F6}, [])["claims"] == []


def test_a_record_whose_cell_changed_since_the_ask_is_stale_and_judged_never():
    m = need()
    rec = [{"field": "finding_6", "sha": m.sha(F6), "points": ["return of the Security Deposit"], "scopes": ["all"]}]
    j = [_judged(m, "finding_6", m.sha(F6), "return of the Security Deposit", [("lease.docx", "6.3", "line 91", "addresses")])]
    out = m.judge(rec, {"finding_6": F6 + " Changed."}, j)
    assert out["claims"] == [] and out["stale"] == ["finding_6"]


def test_the_hold_words_state_the_facts_name_the_clause_and_never_say_which_answer_to_keep():
    m = need()
    claims = [{"field": "finding_6", "point": "return of the Security Deposit", "verdict": "clause_carries",
               "clauses": [{"file": "lease.docx", "clause": "6.3", "place": "line 91"}]}]
    says, fix = m.hold_words("finding_6", claims)
    assert says == ("the finding says the documents do not address 'return of the Security Deposit', and clause 6.3 of lease.docx, line 91 "
                    "carries that point's words")
    assert fix == ("finding_6: give, between double quotation marks, three words or more in a row of clause 6.3 of lease.docx, line 91, copied "
                   "letter for letter, then say whether those words address 'return of the Security Deposit'; then fill again under a new name")
    for t in (says, fix):
        for w in ("keep", "wrong", "incorrect", "remove", " she ", " her "):
            assert w not in t.lower(), w
    labs = [mm.group(1) for mm in job_chain._SAYS_CLAUSE.finditer(says)]          # the row-fix ask shows the clause lines a reason names
    assert labs == ["6.3"]
    two = [dict(claims[0], clauses=claims[0]["clauses"] + [{"file": "letter.txt", "clause": "3", "place": "line 21"}])]
    says2, fix2 = m.hold_words("finding_6", two)
    assert says2.endswith("clause 6.3 of lease.docx, line 91; clause 3 of letter.txt, line 21 carry that point's words")
    assert "in a row of clause 6.3 of lease.docx, line 91; clause 3 of letter.txt, line 21, copied letter for letter" in fix2


# ------------------------------------------------------------------ the checker (review_call.check) at 0, report and 1
def _asked(m, **extra):
    return [{"field": "finding_6", "sha": m.sha(F6), "points": ["return of the Security Deposit"], "scopes": ["all"]},
            {"field": "finding_8", "sha": m.sha(F8), "points": ["a tenant audit right over the landlord's operating-expense records"], "scopes": ["all"]}]


def _judged_rec(m):
    return [_judged(m, "finding_6", m.sha(F6), "return of the Security Deposit", [("lease.docx", "6.3", "line 91", "addresses")]),
            _judged(m, "finding_8", m.sha(F8), "a tenant audit right over the landlord's operating-expense records", [("lease.docx", "5.3", "line 80", "does_not_address")])]


def _rec(home, m, asked=True, **kw):
    rec, draft = NSPT._record(home, f8=F8, f11=NSPT.F8_NAMED)
    for f in rec["fields"]:
        if f["name"] == "finding_6":
            f["value"] = F6
    if asked:
        rec["absence_asked"] = _asked(m)
        rec["absence_judged"] = _judged_rec(m)
    rec.update(kw)
    return rec, draft


def _check(home, rec, draft):
    return review_call.check(rec, draft, roots=[home / "documents", home])


def test_at_0_the_checker_equals_the_base_to_the_character_even_when_the_record_holds_the_answer(home, monkeypatch):
    m = need()
    rec0, d0 = _rec(home, m, asked=False)
    base = _check(home, rec0, d0)
    rec1, d1 = _rec(home, m, asked=True)
    monkeypatch.setenv(SW, "0")
    assert json.dumps(_check(home, rec1, d1), sort_keys=True) == json.dumps(base, sort_keys=True)
    assert not any(k.startswith("absence") for k in _check(home, rec1, d1))


def test_at_report_nothing_is_held_and_the_record_gets_the_claims(home, monkeypatch):
    m = need()
    rec0, d0 = _rec(home, m, asked=False)
    base = _check(home, rec0, d0)
    rec1, d1 = _rec(home, m)
    monkeypatch.setenv(SW, "report")
    res = _check(home, rec1, d1)
    assert {k: v for k, v in res.items() if not k.startswith(("absence", "call_against"))} == base
    assert [(c["field"], c["verdict"]) for c in res["absence_claims"]] == [("finding_6", "clause_carries"), ("finding_8", "no_clause")]
    assert res["absence_claims"][0]["clauses"][0]["clause"] == "6.3"


def test_at_1_the_row_whose_point_a_clause_carries_is_held_with_the_clause_named_and_the_right_absence_passes(home, monkeypatch):
    m = need()
    rec0, d0 = _rec(home, m, asked=False)
    base = _check(home, rec0, d0)
    rec1, d1 = _rec(home, m)
    monkeypatch.setenv(SW, "1")
    res = _check(home, rec1, d1)
    new = [f for f in res["flags"] if f not in base["flags"]]
    assert len(new) == 1 and new[0].startswith("ABSENCE CLAIM: finding_6")
    why = next(w for w in res["why"] if w["kind"] == "ABSENCE CLAIM")
    assert why["field"] == "finding_6" and "clause 6.3 of lease.docx" in why["says"] and "lease.docx" in why["where"]
    assert res["fixes"][-1].startswith("finding_6: give, between double quotation marks, three words or more in a row of clause 6.3 of lease.docx")
    assert not any("finding_8" in f and f.startswith("ABSENCE") for f in res["flags"])
    row = next(r for r in res["rows"] if r["field"] == "finding_6")
    assert row["status"] == "ABSENCE CLAIM"


def test_the_hold_reaches_the_fix_round_the_checkers_holds_reach_and_the_ask_shows_the_clauses_words(home, monkeypatch):
    m = need()
    rec1, d1 = _rec(home, m)
    monkeypatch.setenv(SW, "1")
    res = _check(home, rec1, d1)
    rec = dict(rec1, status="DRAFT", reviews=1, last_reasons=res["why"], last_fixes=res["fixes"])
    fields = [f["name"] for f in rec["fields"]]
    held = job_chain.held_from_record("issue-list-DRAFT", rec, fields)
    assert "finding_6" in held["named"]
    reason = next(r for r in held["reasons"] if r["field"] == "finding_6")
    assert reason["kind"] == "ABSENCE CLAIM" and "clause 6.3 of lease.docx" in reason["says"]
    d = {"docs": [{"file": "lease.docx", "clauses": [{"label": "6.3", "text": "Landlord will return the Security Deposit, less any amount properly applied, within forty-five (45) days after the Expiration Date."}]}]}
    lines = job_chain._row_clause_lines_today(d, held, "finding_6", reason)
    assert "Clause 6.3 reads (lease.docx): Landlord will return the Security Deposit" in lines


def test_a_list_the_job_did_not_ask_about_holds_nothing_and_says_so(home, monkeypatch):
    m = need()
    rec, d = _rec(home, m, asked=False)
    monkeypatch.setenv(SW, "1")
    res = _check(home, rec, d)
    assert not any(f.startswith("ABSENCE") for f in res["flags"]) and res["absence_claims"] == []
    assert res["absence_claims_status"] == "not asked: the list holds no answer to the question (made outside the job's chain)"


def test_a_failed_question_holds_nothing_and_the_status_says_it_failed(home, monkeypatch):
    m = need()
    rec, d = _rec(home, m, asked=False, absence_unjudged=[{"field": "finding_6", "error": "OSError"}])
    monkeypatch.setenv(SW, "1")
    res = _check(home, rec, d)
    assert not any(f.startswith("ABSENCE") for f in res["flags"])
    assert res["absence_claims_status"] == "the question was refused or could not be read for 1 finding(s): nothing is held for them"


def test_a_cell_changed_after_the_ask_is_not_judged_and_the_status_counts_it(home, monkeypatch):
    m = need()
    rec, d = _rec(home, m)
    for f in rec["fields"]:
        if f["name"] == "finding_6":
            f["value"] = F6 + " A sentence added by a later hand."
    monkeypatch.setenv(SW, "1")
    res = _check(home, rec, d)
    assert not any(f.startswith("ABSENCE") for f in res["flags"])
    assert [c["field"] for c in res["absence_claims"]] == ["finding_8"] and "1 finding(s) changed since the question" in res["absence_claims_status"]


# ------------------------------------------------------------------ the chain: where the question stands, what the record carries
def _wrapped(monkeypatch, answers, log, log2=None):
    """RB's brain, with the absence question answered from `answers` {substring of a finding: [points]}."""
    m = need()
    inner = RB._brain

    def wrap(d, rec, **kw):
        base = inner(d, rec, **kw)

        def brain(messages, *, timeout, max_tokens, **kw):
            s, u = messages[0]["content"], messages[1]["content"]
            if s == m.SYSTEM:
                log.append(u)
                if answers is None:
                    raise OSError("brain down")
                items = []
                for blk in u.split("FINDING ")[1:]:
                    n = int(blk.split("\n", 1)[0])
                    items.append({"n": n, "call": "no_call", "absent": [{"point": p, "scope": "all"} for p in next((v for k, v in answers.items() if k in blk), [])]})
                return json.dumps({"items": items})
            if s == m.SYSTEM2:
                if log2 is not None:
                    log2.append(u)
                if answers is None:
                    raise OSError("brain down")
                items = []
                for blk in u.split("POINT ")[1:]:
                    if not blk[:1].isdigit():
                        continue
                    n = int(blk.split("\n", 1)[0])
                    k = len([x for x in blk.split("CLAUSES:")[1].splitlines() if x[:1].isdigit() and ". " in x[:4]])
                    items.append({"n": n, "answers": [{"clause": i, "answer": "addresses"} for i in range(1, k + 1)]})
                return json.dumps({"items": items})
            return base(messages, timeout=timeout, max_tokens=max_tokens)
        return brain
    monkeypatch.setattr(RB, "_brain", wrap)


def test_at_0_the_question_is_never_asked_and_the_record_carries_nothing(law, monkeypatch):
    log: list = []
    _wrapped(monkeypatch, {}, log)
    monkeypatch.setenv(SW, "0")
    _jid, side, st = RB._go(law, monkeypatch, {})
    assert st["state"] == "done" and log == []
    rec = RB._rec(law, "il-DRAFT.review.json")
    assert not any(k.startswith("absence") for k in rec) and not any(k.startswith("absence") for k in side)


def test_every_ask_of_the_chain_equals_the_base_at_0_report_and_1(law, monkeypatch):
    gold = json.loads(RB.GOLDEN.read_text())
    for v in ("0", "report", "1"):
        log: list = []
        _wrapped(monkeypatch, {}, log)
        monkeypatch.setenv(SW, v)
        got = RB._scenario(law, monkeypatch)
        assert json.loads(json.dumps(got, sort_keys=True)) == gold, "an ask of the fill, the sums or the fix moved at %s" % v


def test_at_report_one_question_is_asked_after_the_fill_and_the_record_carries_the_answer_with_the_cell_hashes(law, monkeypatch):
    m = need()
    log: list = []
    _wrapped(monkeypatch, {"two (2) years": ["a carve-out for gross negligence"]}, log)
    monkeypatch.setenv(SW, "report")
    _jid, side, st = RB._go(law, monkeypatch, {})
    assert st["state"] == "done" and len(log) == 1 and log[0].startswith(m.ASK_HEAD_CALL)
    rec = RB._rec(law, "il-DRAFT.review.json")
    got = {r["field"]: r for r in rec["absence_asked"]}
    assert set(got) >= {"finding_4", "finding_6", "finding_8"} and all(r["sha"] == m.sha(next(f["value"] for f in rec["fields"] if f["name"] == r["field"])) for r in got.values())
    assert rec["status"] == "DRAFT" and "absence_unjudged" not in rec or rec["absence_unjudged"] == []


def test_a_question_the_brain_cannot_answer_never_stops_the_job_and_nothing_is_held(law, monkeypatch):
    log: list = []
    _wrapped(monkeypatch, None, log)
    monkeypatch.setenv(SW, "1")
    _jid, side, st = RB._go(law, monkeypatch, {})
    assert st["state"] == "done"
    rec = RB._rec(law, "il-DRAFT.review.json")
    assert rec.get("absence_asked") in (None, []) and rec["absence_unjudged"] and all(u["error"] == "OSError" for u in rec["absence_unjudged"])
    assert not any(str(f).startswith("ABSENCE") for f in rec.get("last_flags") or [])


def test_a_fix_round_asks_only_for_the_cells_it_rewrote(law, monkeypatch):
    m = need()
    log: list = []
    _wrapped(monkeypatch, {}, log)
    monkeypatch.setenv(SW, "report")
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    RB._go(law, monkeypatch, {})
    first = len(log)
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    RB._go(law, monkeypatch, {}, answers=[{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}])
    assert first == 1 and len(log) == 2
    blocks = log[1].count("FINDING ")
    assert 1 <= blocks <= 3, blocks
