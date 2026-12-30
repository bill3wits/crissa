"""12-25 (build 31 wave 11, S33; S35 12-26). THE STANDING OF A LATER CLAUSE IS JUDGED BY THE BRAIN, ONCE PER LATER CLAUSE (a UNIT: earlier document,
later document, later clause); AT 1 A PAIR STANDS ONLY WHEN ITS UNIT WAS JUDGED A TERM THE PARTIES SET (sets) WITH ITS WORDS FOUND.
Invented text only; a fake ask is injected (no brain, no port, no rehearsal folder read: the r59 variant's units are a committed copy,
tests/ear/bridge/fixtures/s33_r59_units.json: the lease, the First Amendment, the landlord's side letter of 11 December 2026 and the letter of
9 December 2026, read as the stored r59 B1 run read them).
ONE new switch, CRISSA_FILL_LATER_EFFECT (code default and shipped value 'report'), which matters only where CRISSA_FILL_IN_FORCE_SHOWN is on:
report = the ask is made and kept in the record, every text is as without it, to the character; 1 = a pair stands only when judged 'sets'
with its words found in the later clause; 0 = no ask."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_fix_sources_20261224 as FS  # noqa: E402
import test_in_force_shown_20261225 as IFS  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from test_review_loop_20261214 import home  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, in_force_shown as ifs, job_chain, later_effect as le, review_call  # noqa: E402

SW = "CRISSA_FILL_IN_FORCE_SHOWN"
LE = le.LATER_EFFECT_ENV
LEASE_F, AMEND_F = "02_office_lease_invented.docx", "03_first_amendment_to_lease_invented.docx"
SIDE_F, LETTER9_F = "08_landlord_side_letter_11_december_2026_invented.docx", "05_landlord_letter_9_december_2026_invented.txt"
R59 = json.loads((ROOT / "tests" / "ear" / "bridge" / "fixtures" / "s33_r59_units.json").read_text())
CHECK = IFS._sheet("07_checklist.xlsx", [["#", "Checklist item", "Firm's standard position", "Where to look"],
                                         ["1", "Notices", "Email is an accepted way to give notice", "Clause 22.1"],
                                         ["2", "Renewal option", "Renewal notice up to 9 months before the term ends", "Clause 3.3"],
                                         ["3", "Base year", "The base year is the year the term starts", "Clause 1.8"],
                                         ["4", "Early termination", "Tenant may end the lease on 12 months notice", "Clause 3.5"],
                                         ["5", "Operating expenses", "Increases of at most 4 percent a year", "Clause 5.4"]])
ROWS = [{"title": t, "printed": [t, s]} for t, s in (
    ("Notices", "Email is an accepted way to give notice"), ("Renewal option", "Renewal notice up to 9 months before the term ends"),
    ("Base year", "The base year is the year the term starts"), ("Early termination", "Tenant may end the lease on 12 months notice"),
    ("Operating expenses", "Increases of at most 4 percent a year"))]
ORDER = [SIDE_F, AMEND_F, LEASE_F]


def _labels(res, row):
    return [(b["file"][:2], b["label"], b["kind"]) for b in res["rows"][row]["blocks"]]


class Ask:
    """A stand-in brain: answers each item by `rule(later file, later clause text) -> (effect, words)`; every user message is kept."""

    def __init__(self, rule=None, fail=None):
        self.calls = []
        self.rule = rule or self.default
        self.fail = fail

    @staticmethod
    def default(later, text):
        words = " ".join(text.split()[2:12])
        return ("sets" if "amendment" in later.lower() or later.startswith("amend") else "reports"), words

    def __call__(self, system, user, rfmt=None):
        self.calls.append(user)
        if self.fail:
            raise self.fail
        out = []
        for blk in user.split("\nITEM ")[1:]:
            n = int(blk.split("\n", 1)[0])
            later = re.search(r"LATER DOCUMENT: ([^\n,]+)", blk).group(1)
            text = re.search(r"LATER CLAUSE \S+: ([^\n]*)", blk).group(1)
            eff, words = self.rule(later, text)
            out.append({"n": n, "effect": eff, "words": words})
        return {"items": out}


def _judge(d, ask, prior=None):
    """The callable job_chain hands clause_whole, over a fake ask (job_chain._ask replaced by the caller)."""
    return job_chain._later_effect_judge(d, {}, "template.xlsx", [], [])


@pytest.fixture
def ask(monkeypatch):
    a = Ask()
    monkeypatch.setattr(job_chain, "_ask", lambda sysm, usr, *, label, max_tokens=2500, response_format=None: a(sysm, usr, response_format))
    return a


def _whole(d=None, judge=None, units=None, **kw):
    return helpers_call.clause_whole(ROWS, (units or (R59 + CHECK)), [], ORDER, in_force=True, **({"judge": judge} if judge is not None else {}), **kw)


# ------------------------------------------------------------------ the switch
def test_the_switch_reads_and_its_code_default_is_one():
    assert le.mode({}) == "1" and le.mode({LE: "report"}) == "report" and le.mode({LE: "weird"}) == "report"
    assert le.mode({LE: "1"}) == "1" and le.mode({LE: "on"}) == "1"
    assert le.mode({LE: "0"}) == "0" and le.mode({LE: "off"}) == "0"


def test_the_switch_ships_at_one_with_a_why_and_the_in_force_switch_ships_one_too():
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"][LE] == "1" and len(cfg["why"][LE]) > 200
    assert cfg["env"][SW] == "1"


def test_a_pair_is_admitted_by_every_reader_unless_both_switches_are_at_one(monkeypatch):
    monkeypatch.setenv(SW, "1")
    for v in ("0", "report"):
        monkeypatch.setenv(LE, v)
        assert le.admits("a", "1", "b", "2") is True
    monkeypatch.setenv(LE, "1")
    assert le.admits("a", "1", "b", "2") is False                                    # no judged pair in sight: no pair at 1
    j = le.judged_map([{"earlier": "a", "names": ["1"], "later": "b", "later_clause": "2", "effect": "sets", "found": True}])
    with le.scope(j):
        assert le.admits("a", "1", "b", "2") is True
        assert le.admits("a", "7", "b", "2") is True                                 # the standing is the later clause's: the earlier clause is ignored
        assert le.admits("a", "1", "b", "3") is False
    old = le.judged_map([{"earlier": "a", "clause": "1", "later": "b", "later_clause": "2", "effect": "sets", "found": True}])
    assert old == {}                                                                 # a record of the older per-pair shape reads as unjudged
    j2 = le.judged_map([{"earlier": "a", "names": ["1"], "later": "b", "later_clause": "2", "effect": "sets", "found": False}])
    with le.scope(j2):
        assert le.admits("a", "1", "b", "2") is False
    monkeypatch.setenv(SW, "0")
    assert le.admits("a", "1", "b", "2") is True


# ------------------------------------------------------------------ the ask
def test_the_fixed_words_of_the_ask_state_facts_and_a_do_with_no_negation_and_no_pronoun_for_a_person():
    text = le.SYSTEM + "\n" + le.ASK_HEAD
    assert not re.search(r"\bnot\b|n't\b|\bno\b|\bnever\b|\bshe\b|\bher\b|\bhe\b|\bhis\b", text, re.I), text
    assert '"sets"' in text and '"reports"' in text and '"unclear"' in text
    assert "opening lines of the later document" in text
    assert set(le.SCHEMA["properties"]["items"]["items"]["properties"]["effect"]["enum"]) == {"sets", "reports", "unclear"}


def test_the_ask_shows_each_unit_as_facts_the_later_clause_whole_and_both_documents_opening_lines_and_no_earlier_clause():
    ctx = ifs.context(R59 + CHECK)
    pairs = [(LEASE_F, "3.3", ch) for ch in ifs.changers(*ctx, LEASE_F, "3.3", raw=True)]
    cands = le.candidates(ctx, pairs)
    assert [(c["later"][:2], c["later_clause"]) for c in cands] == [("08", "2"), ("03", "5")]
    text = le.ask_text(cands)
    assert text.startswith(le.ASK_HEAD) and "ITEM 1\n" in text and "ITEM 2\n" in text and "EARLIER CLAUSE" not in text
    assert "EARLIER DOCUMENT: %s, dated 12 March 2021" % LEASE_F in text and "LATER DOCUMENT: %s, dated 11 December 2026" % SIDE_F in text
    assert "OPENING LINES OF THE LATER DOCUMENT: LANTERN WHARF TOWER - MANAGEMENT OFFICE" in text
    assert "OPENING LINES OF THE EARLIER DOCUMENT: " in text and "LATER CLAUSE 5: 5. Renewal option. Section 3.3 of the Lease is deleted" in text


def test_the_words_are_checked_letter_for_letter_against_the_later_clause_and_changes_without_them_is_unclear():
    later = "5. Renewal option. Section 3.3 of the Lease is deleted and replaced with the following: not earlier than eighteen (18) months."
    assert le.words_found("Section 3.3 of the Lease is deleted and replaced", later)
    assert le.words_found("SECTION 3.3 of the lease is DELETED, and replaced", later)             # capitals and marks are not compared
    assert not le.words_found("Section 3.3 of the Lease is kept", later)
    assert not le.words_found("deleted", later)                                                   # one word is no quotation
    c = {"earlier": "a", "names": ["1"], "later": "b", "later_clause": "5", "later_text": later}
    got = le.read_answer({"items": [{"n": 1, "effect": "sets", "words": "the lease is hereby terminated"}]}, [c], 1.0)[0]
    assert (got["effect"], got["found"], got["claimed"]) == ("unclear", False, "sets")
    got = le.read_answer({"items": [{"n": 1, "effect": "sets", "words": "is deleted and replaced with the following"}]}, [c], 1.0)[0]
    assert (got["effect"], got["found"]) == ("sets", True)
    got = le.read_answer({"items": []}, [c], 1.0)[0]
    assert (got["effect"], got["error"]) == ("unclear", "no answer for this item")
    got = le.read_answer({"items": [{"n": 1, "effect": "maybe", "words": ""}]}, [c], 1.0)[0]
    assert got["effect"] == "unclear" and got["found"] is False


def test_at_most_twelve_units_go_in_one_ask_and_the_rest_in_the_next():
    cands = [{"earlier": "e", "names": ["1"], "later": "l", "later_clause": str(i), "earlier_date": "", "later_date": "", "earlier_heads": [],
              "later_text": "1. one two three four", "later_heads": []} for i in range(1, 15)]
    a = Ask(rule=lambda later, text: ("reports", "one two three"))
    new, cost = le.judge(cands, [], lambda s, u, r: a(s, u, r))
    assert len(new) == 14 and cost["calls"] == 2 and len(a.calls) == 2
    assert a.calls[0].count("\nITEM ") == 12 and a.calls[1].count("\nITEM ") == 2


# ------------------------------------------------------------------ the whole-clause block of the first fill and of the fix round
def test_report_the_block_is_equal_to_the_block_without_the_ask_to_the_character_and_the_record_names_what_mode_one_would_drop(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "report")
    d: dict = {}
    plain = _whole()
    judged = _whole(judge=_judge(d, ask))
    assert json.dumps(judged, sort_keys=True) == json.dumps(plain, sort_keys=True)
    assert job_chain._whole_text({}, judged) == job_chain._whole_text({}, plain)
    assert any(b["kind"] == "changer" and b["file"] == SIDE_F for b in judged["rows"][1]["blocks"])             # the letter's paragraph 2 stands in the block, as today
    would = {(x["later"][:2], x["later_clause"], x["clause"]) for x in d["later_effect_would"]}
    assert would == {("08", "2", "3.3"), ("08", "3", "1.8"), ("08", "3", "5.1")}                                # the letter's pairs, and only those
    assert "later_effect_dropped" not in d
    eff = {(r["later"][:2], r["later_clause"]): (r["effect"], r["found"], r["names"]) for r in d["later_effect"]}
    assert eff[("03", "5")] == ("sets", True, ["3.3"]) and eff[("08", "2")] == ("reports", True, ["3.3"]) and eff[("08", "3")][2] == ["1.8", "5.1"]
    assert eff[("03", "6")][:2] == ("sets", True) and eff[("03", "7")][:2] == ("sets", True) and eff[("03", "10")][:2] == ("sets", True)
    assert len(d["later_effect"]) == 10 and d["later_effect_cost"]["pairs"] == 10 and d["later_effect_cost"]["calls"] == 1
    assert all(r["asked_at"] for r in d["later_effect"])


def test_one_the_renewal_block_holds_the_amendments_clause_and_the_base_year_block_names_no_later_paper(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "1")
    d: dict = {}
    res = _whole(judge=_judge(d, ask))
    assert [b["file"][:2] + ":" + b["label"] for b in res["rows"][1]["blocks"]] == ["03:5", "02:3.3"]
    assert not any(b["file"] == SIDE_F for r in res["rows"] for b in r["blocks"])
    assert [b["file"][:2] + ":" + b["label"] for b in res["rows"][2]["blocks"]] == ["02:1.8"]
    assert [x["kind"] for x in res["rows"][2]["blocks"]] == ["clause"] and "note" not in res["rows"][2]["blocks"][0]
    assert [b["kind"] for b in res["rows"][1]["blocks"]] == ["changer", "clause"]
    assert {(x["later"][:2], x["later_clause"]) for x in d["later_effect_dropped"]} == {("08", "2"), ("08", "3")} and "later_effect_would" not in d


def test_one_equals_the_block_of_a_set_in_which_the_later_paper_never_tied(monkeypatch, ask):
    """'Treated exactly as if the later paper did not tie': the block with the side letter judged 'reports' is the block of the set without it."""
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "1")
    without = [u for u in R59 if u["file"] != SIDE_F] + CHECK
    monkeypatch.setenv(LE, "report")                                           # (the set without the letter, read as the switch at report reads it: every tied pair stands)
    plain = helpers_call.clause_whole(ROWS, without, [], [AMEND_F, LEASE_F], in_force=True)
    monkeypatch.setenv(LE, "1")
    d: dict = {}
    judged = helpers_call.clause_whole(ROWS, R59 + CHECK, [], [SIDE_F, AMEND_F, LEASE_F], in_force=True, judge=_judge(d, ask))
    assert job_chain._whole_text({}, judged) == job_chain._whole_text({}, plain)


def test_zero_no_ask_is_made_and_the_block_is_the_block_of_before(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "0")
    assert _judge({}, ask) is None
    plain = _whole()
    assert json.dumps(plain, sort_keys=True) == json.dumps(_whole(), sort_keys=True) and ask.calls == []


def test_a_changes_whose_words_are_not_in_the_later_clause_is_stored_unclear_and_dropped_at_one(monkeypatch):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "1")
    a = Ask(rule=lambda later, text: ("sets", "the whole lease is cancelled from today") if "03_" in later else ("reports", " ".join(text.split()[2:10])))
    monkeypatch.setattr(job_chain, "_ask", lambda s, u, *, label, max_tokens=2500, response_format=None: a(s, u, response_format))
    d: dict = {}
    res = _whole(judge=_judge(d, a))
    bad = [r for r in d["later_effect"] if r["later"] == AMEND_F]
    assert bad and all(r["effect"] == "unclear" and r["found"] is False and r["claimed"] == "sets" for r in bad)
    assert not any(b["kind"] == "changer" for r in res["rows"] for b in r["blocks"])                  # no pair stands: the plain block alone


def test_a_failed_ask_leaves_the_block_running_and_every_pair_unclear_with_the_error_kept(monkeypatch):
    a = Ask(fail=RuntimeError("the brain is down"))
    monkeypatch.setattr(job_chain, "_ask", lambda s, u, *, label, max_tokens=2500, response_format=None: a(s, u, response_format))
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "report")
    d: dict = {}
    plain = _whole()
    res = _whole(judge=_judge(d, a))
    assert json.dumps(res, sort_keys=True) == json.dumps(plain, sort_keys=True)                         # report: nothing moves
    assert d["later_effect"] and all(r["effect"] == "unclear" and r["error"] == "RuntimeError" for r in d["later_effect"])
    monkeypatch.setenv(LE, "1")
    d2: dict = {}
    res2 = _whole(judge=_judge(d2, a))
    assert not any(b["kind"] == "changer" for r in res2["rows"] for b in r["blocks"])                  # at 1 a pair nobody judged stands for no one
    assert d2["later_effect_cost"]["calls"] >= 1


def test_a_pair_is_asked_once_per_chain_a_second_block_reuses_the_record_and_a_held_records_pairs_are_the_chains_prior(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "1")
    d: dict = {}
    _whole(judge=_judge(d, ask))
    n = len(ask.calls)
    assert n == 1                                                              # 8 pairs, one ask
    _whole(judge=_judge(d, ask))                                               # the fix round's block, the row-fix block ...
    _whole(judge=_judge(d, ask), row_chars=2000)
    assert len(ask.calls) == n
    assert d["later_effect_cost"]["calls"] == 1 and d["later_effect_cost"]["pairs"] == len(d["later_effect"])
    # a fix round is a new job: its prior is the held draft's record
    e: dict = {}
    monkeypatch.setattr(job_chain, "fix_rows_on", lambda: True)
    monkeypatch.setattr(job_chain, "held_draft", lambda *a, **k: {"rec": {"later_effect": list(d["later_effect"])}})
    _whole(judge=_judge(e, ask))
    assert len(ask.calls) == n and len(e["later_effect"]) == len(d["later_effect"])


def test_with_the_in_force_switch_at_zero_the_job_makes_no_ask_at_all(law, monkeypatch):
    calls = []
    monkeypatch.setattr(le, "judge", lambda *a, **k: calls.append(1) or ([], {"calls": 0, "chars": 0, "pairs": 0}))
    monkeypatch.setenv(LE, "1")
    gold = json.loads(RB.GOLDEN.read_text())
    for sw in ("0", "1"):                                                      # 0: no judging; 1 with one document: no later document, so no pair to judge
        monkeypatch.setenv(SW, sw)
        assert json.loads(json.dumps(RB._scenario(law, monkeypatch), sort_keys=True)) == gold
    assert calls == []


# ------------------------------------------------------------------ the check: the proof and the fix lines
TIED_LETTER = ["MANAGEMENT OFFICE LETTER", "Date: 9 December 2026", "Re: Office Lease dated 1 March 2024 (the Lease)", "Dear Tenant,",
               "1. As a courtesy we remind you that under Section 3.1 of the Lease the initial term is three (3) years from the Go-Live Date."]
Q_AMEND = 'Meets. Clause 3.1 as replaced: "the initial term is five (5) years from the Go-Live Date".'
Q_LETTER = 'Meets. Clause 3.1: "As a courtesy we remind you that under Section 3.1 of the Lease the initial term is three (3) years".'


def _rec(home, monkeypatch, quote, judged, sw="1", le_mode="1"):
    IFS._prep(monkeypatch, sw, "report")
    monkeypatch.setenv(LE, le_mode)
    monkeypatch.setattr(FS, "AMEND_TXT", IFS.AMEND_TXT)                        # the amendment that carries the lease's date in its opening lines
    rec, draft = FS._lease_record(home, quote)
    (home / "documents" / "letter.txt").write_text("\n".join(TIED_LETTER), encoding="utf-8")
    rec["reads"].insert(2, {"kind": "read", "path": str(home / "documents" / "letter.txt")})
    if judged is not None:
        rec["later_effect"] = judged
    return rec, draft


def _j(later, lc, effect, found=True, earlier="lease.docx", names=("3.1",)):
    return {"earlier": earlier, "names": list(names), "later": later, "later_clause": lc, "effect": effect, "words": "x y", "found": found, "asked_at": 1.0}


JUDGED = [_j("amend.docx", "1", "sets"), _j("letter.txt", "1", "reports")]


def _check(home, rec, draft):
    return review_call.check(rec, draft, roots=[home / "documents", home])


def test_report_the_check_is_equal_to_the_check_without_the_new_switch_to_the_character(home, monkeypatch):
    for q in (Q_AMEND, Q_LETTER, FS.OLD_ONLY):
        rec, draft = _rec(home, monkeypatch, q, JUDGED, le_mode="report")
        on = json.dumps(_check(home, rec, draft), sort_keys=True, default=str)
        rec, draft = _rec(home, monkeypatch, q, None, le_mode="0")
        off = json.dumps(_check(home, rec, draft), sort_keys=True, default=str)
        assert on == off, q


def test_one_a_row_that_quotes_only_the_letter_is_held_and_the_fix_line_names_the_amendments_clause(home, monkeypatch):
    rec, draft = _rec(home, monkeypatch, Q_LETTER, JUDGED, le_mode="report")
    today = _check(home, rec, draft)
    assert today["flags"] == [] and today["quote_seen"].get("paired_proved") == [{"field": "finding_3", "clause": "3.1", "file": "letter.txt", "later_clause": "1"}]     # the wrong call is PROVED today
    rec, draft = _rec(home, monkeypatch, Q_LETTER, JUDGED, le_mode="1")
    res = _check(home, rec, draft)
    assert [w["kind"] for w in res["why"]] == ["NO QUOTE"], res["flags"]
    fix = next(x for x in res["fixes"] if x.startswith("finding_3"))
    assert "clause 1 of amend.docx" in fix and "letter.txt" not in fix, fix
    assert "paired_proved" not in res["quote_seen"]


def test_one_a_row_that_quotes_the_amendment_is_proved_through_it(home, monkeypatch):
    rec, draft = _rec(home, monkeypatch, Q_AMEND, JUDGED, le_mode="1")
    res = _check(home, rec, draft)
    assert res["flags"] == [] and res["quote_seen"]["paired_proved"] == [{"field": "finding_3", "clause": "3.1", "file": "amend.docx", "later_clause": "1"}]


def test_one_the_in_force_note_names_the_amendment_and_never_the_letter(home, monkeypatch):
    rec, draft = _rec(home, monkeypatch, FS.OLD_ONLY, JUDGED, le_mode="1")
    res = _check(home, rec, draft)
    assert [(r["later"], r["later_clause"]) for r in res["quote_in_force_reasons"]] == [("amend.docx", "1")]
    only_letter = [_j("amend.docx", "1", "reports"), _j("letter.txt", "1", "reports")]
    rec, draft = _rec(home, monkeypatch, FS.OLD_ONLY, only_letter, le_mode="1")
    res = _check(home, rec, draft)
    assert res["quote_in_force_would"] == [] and res["quote_in_force_reasons"] == []                        # no later paper judged to change the clause: none is named


def test_one_a_list_with_no_judged_pairs_has_no_pair(home, monkeypatch):
    for judged in (None, []):
        rec, draft = _rec(home, monkeypatch, Q_LETTER, judged, le_mode="1")
        res = _check(home, rec, draft)
        assert "paired_proved" not in res["quote_seen"]
        assert not any("a later document that names it" in x for x in res["fixes"]), res["fixes"]
        assert res["quote_in_force_reasons"] == []


def test_zero_and_a_judged_record_changes_nothing(home, monkeypatch):
    rec, draft = _rec(home, monkeypatch, Q_LETTER, JUDGED, le_mode="0")
    a = json.dumps(_check(home, rec, draft), sort_keys=True, default=str)
    rec, draft = _rec(home, monkeypatch, Q_LETTER, None, le_mode="0")
    assert a == json.dumps(_check(home, rec, draft), sort_keys=True, default=str)


# ------------------------------------------------------------------ the record the job writes for the review
def test_the_review_record_carries_the_judged_pairs_and_a_talk_edit_keeps_them(home, monkeypatch):
    from crissa_bridge import template_fill
    template_fill.set_later_effect(JUDGED)
    assert template_fill._LATER_EFFECT["set"] == JUDGED
    template_fill.set_later_effect(None)
    assert template_fill._LATER_EFFECT["set"] is None
    template_fill.set_later_effect([])
    assert template_fill._LATER_EFFECT["set"] is None


# ------------------------------------------------------------------ S35 (12-26): the unit is a later clause; every unit is judged before the first fill
ROWS_33 = [ROWS[1]]                                                         # one row, pointing only at clause 3.3
UNITS_ALL = {("08", "3"), ("08", "2"), ("03", "5"), ("03", "6"), ("03", "4.1"), ("03", "4.2"), ("03", "4.3"), ("03", "7"), ("03", "9"), ("03", "10")}


def _ask_units(text):
    return re.findall(r"LATER DOCUMENT: (\d\d)_[^\n,]*, dated [^\n]*\nOPENING LINES OF THE LATER DOCUMENT: [^\n]*\nLATER CLAUSE (\S+):", text)


def test_coverage_the_units_asked_before_the_first_fill_are_every_later_clause_that_names_a_lease_clause_whatever_the_rows_point_at(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "1")
    d: dict = {}
    helpers_call.clause_whole(ROWS_33, R59 + CHECK, [], ORDER, in_force=True, judge=_judge(d, ask))
    assert len(ask.calls) == 1 and set(_ask_units(ask.calls[0])) == UNITS_ALL and len(_ask_units(ask.calls[0])) == 10
    assert {(r["later"][:2], r["later_clause"]) for r in d["later_effect"]} == UNITS_ALL
    names = {(r["later"][:2], r["later_clause"]): r["names"] for r in d["later_effect"]}
    assert names[("03", "6")] == ["3.5", "14", "15"] and names[("03", "7")] == ["5.4"] and names[("08", "3")] == ["1.8", "5.1"]


def test_one_unit_one_judgement_serves_every_pair_of_it_and_a_clause_the_rows_never_pointed_at(monkeypatch, ask):
    """Clause 6 of the Amendment is ONE item in the ask (it names 3.5, 14 and 15); rows that point only at 3.3 still get its judgement, so the
    review that later cites 3.5 'as deleted by' clause 6 finds it judged."""
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "1")
    d: dict = {}
    helpers_call.clause_whole(ROWS_33, R59 + CHECK, [], ORDER, in_force=True, judge=_judge(d, ask))
    assert ask.calls[0].count("LATER CLAUSE 6:") == 1
    ctx = ifs.context(R59 + CHECK)
    with le.scope(le.judged_map(d["later_effect"])):
        for lab in ("3.5", "14", "15"):
            assert [c["clause"] for c in ifs.changers(*ctx, LEASE_F, lab)] == ["6"]
        assert [c["clause"] for c in ifs.changers(*ctx, LEASE_F, "5.4")] == ["7"]


def test_a_letter_unit_judged_reports_is_out_of_block_proof_and_fix_line_for_every_earlier_clause_it_names(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "1")
    d: dict = {}
    res = helpers_call.clause_whole(ROWS + [{"title": "Other", "printed": ["Other", "x"]}], R59 + CHECK, [], ORDER, in_force=True, judge=_judge(d, ask))
    assert not any(b["file"] == SIDE_F for r in res["rows"] for b in r["blocks"])
    ctx = ifs.context(R59 + CHECK)
    with le.scope(le.judged_map(d["later_effect"])):
        for lab in ("3.3", "1.8", "5.1"):
            for where in ("block", "proof", "fix-line"):
                assert not any(c["later"] == SIDE_F for c in ifs.changers(*ctx, LEASE_F, lab, where=where)), (lab, where)
        assert any(c["later"] == AMEND_F for c in ifs.changers(*ctx, LEASE_F, "3.3"))


def test_an_unjudged_unit_is_not_admitted_at_one_and_is_listed_with_where_and_at_report_the_same_list_is_written(monkeypatch):
    ctx = ifs.context(R59 + CHECK)
    for mode, stands in (("1", False), ("report", True)):
        monkeypatch.setenv(SW, "1")
        monkeypatch.setenv(LE, mode)
        col: list = []
        with le.scope({}, col):
            got = [c["clause"] for c in ifs.changers(*ctx, LEASE_F, "3.3", where="proof")]
        assert (got == ["5", "2"] or sorted(got) == ["2", "5"]) is stands and (got == []) is (not stands)
        assert {(x["later"][:2], x["later_clause"], x["clause"], x["where"]) for x in col} == {("08", "2", "3.3", "proof"), ("03", "5", "3.3", "proof")}
        assert all(set(x) == {"earlier", "clause", "later", "later_clause", "where"} for x in col)
    monkeypatch.setenv(LE, "0")
    col = []
    with le.scope({}, col):
        ifs.changers(*ctx, LEASE_F, "3.3")
    assert col == []


def test_the_job_record_lists_the_units_a_reader_met_unjudged(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "1")
    d: dict = {}
    jdg = _judge(d, ask)
    helpers_call.clause_whole(ROWS_33, R59 + CHECK, [], ORDER, in_force=True, judge=jdg)
    assert d["later_effect_unjudged"] == []                                    # every unit was judged before the readers looked
    d["later_effect"] = [r for r in d["later_effect"] if r["later_clause"] != "5"]          # (the amendment's clause 5 loses its judgement)
    jdg.unjudged.clear()
    monkeypatch.setattr(job_chain, "_ask", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    helpers_call.clause_whole(ROWS_33, R59 + CHECK, [], ORDER, in_force=True, judge=_judge(d, ask))
    assert d["later_effect"][-1]["error"] == "RuntimeError"                     # the failed ask is kept as unclear: judged, not unjudged
    assert d["later_effect_unjudged"] == []


def test_a_fix_job_with_every_unit_judged_makes_no_call(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "report")
    d: dict = {}
    _whole(judge=_judge(d, ask))
    n = len(ask.calls)
    e = {"later_effect": list(d["later_effect"])}
    _whole(judge=_judge(e, ask))
    assert len(ask.calls) == n and e["later_effect_cost"] == {"calls": 0, "chars": 0, "pairs": 0}


def test_the_cost_of_one_ask_on_the_fixture_is_one_call_for_ten_units(monkeypatch, ask):
    monkeypatch.setenv(SW, "1")
    monkeypatch.setenv(LE, "report")
    d: dict = {}
    _whole(judge=_judge(d, ask))
    assert d["later_effect_cost"]["calls"] == 1 and d["later_effect_cost"]["pairs"] == 10 and 8000 < d["later_effect_cost"]["chars"] < 20000


def test_the_review_admits_a_unit_judged_for_other_earlier_clauses_and_lists_the_unjudged_ones(home, monkeypatch):
    """(a) the judgement was made for the unit's other earlier clauses (names 9.9); the row that cites 3.1 and quotes the later clause is proved
    through it at 1, and the fix line names the Amendment."""
    judged = [_j("amend.docx", "1", "sets", names=("9.9",)), _j("letter.txt", "1", "reports", names=("9.9",))]
    rec, draft = _rec(home, monkeypatch, Q_AMEND, judged, le_mode="1")
    res = _check(home, rec, draft)
    assert res["flags"] == [] and res["quote_seen"]["paired_proved"] == [{"field": "finding_3", "clause": "3.1", "file": "amend.docx", "later_clause": "1"}]
    rec, draft = _rec(home, monkeypatch, FS.OLD_ONLY, judged, le_mode="1")
    res = _check(home, rec, draft)
    assert [(r["later"], r["later_clause"]) for r in res["quote_in_force_reasons"]] == [("amend.docx", "1")]
    assert rec.get("later_effect_unjudged", []) == []
    # (d) the amendment's unit unjudged: not admitted, and the record lists it with where
    rec, draft = _rec(home, monkeypatch, Q_AMEND, [_j("letter.txt", "1", "reports", names=("3.1",))], le_mode="1")
    res = _check(home, rec, draft)
    assert "paired_proved" not in res["quote_seen"]
    listed = {(x["later"], x["later_clause"], x["where"]) for x in rec["later_effect_unjudged"]}
    assert ("amend.docx", "1", "proof") in listed and ("amend.docx", "1", "fix-line") in listed
    rec, draft = _rec(home, monkeypatch, Q_AMEND, [_j("letter.txt", "1", "reports", names=("3.1",))], le_mode="report")
    _check(home, rec, draft)
    assert any(x["later"] == "amend.docx" for x in rec["later_effect_unjudged"])      # at report the same list is written
