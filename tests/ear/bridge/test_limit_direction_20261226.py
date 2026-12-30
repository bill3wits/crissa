"""12-26 (build 31, S55): WHICH WAY A ROW'S LIMIT RUNS, asked of the brain once per row by worked examples and derived by code. REPORT BUILD.
Invented text only; a stand-in brain, no port, no rehearsal folder read (values copied from the stored runs).
ONE switch, CRISSA_FILL_LIMIT_DIRECTION (0 | report | 1; ships 0): at report the answer is kept in the chain (limit_direction, limit_direction_unjudged,
limit_direction_cost) and every number limit sum the brain lists gets limit_direction_would; every prior-guard drop says which side agrees with the
row's kind. NOTHING is enforced and every other ask equals the base to the character. At 1 nothing is built: the road falls back to report and says so."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_law_quote_20261224 as LQ  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain  # noqa: E402

try:
    from crissa_bridge import limit_direction as ld  # noqa: E402
except ImportError:                                    # the base: every test that needs the module fails in `need`
    ld = None

SW = "CRISSA_FILL_LIMIT_DIRECTION"
CARD_SW = "CRISSA_FILL_ROW_CARD"
GOLDEN = ROOT / "tests" / "fixtures" / "limit_direction_asks_base_20261226.json"       # the asks of the scenario below, captured from the BASE code


def need():
    assert ld is not None, "crissa_bridge.limit_direction does not exist"
    return ld


def _entry(limit, unit, meets, fails, itself, counted="months of fees"):
    return {"limit": limit, "limit_unit": unit, "counted_as": counted, "meets": meets, "fails": fails, "limit_itself_meets": itself}


# ------------------------------------------------------------------ the switch and the words
def test_the_switch_reads_report_and_one_and_nothing_else():
    m = need()
    assert m.mode({}) == "0" and m.mode({SW: "report"}) == "report" and m.mode({SW: "REPORT"}) == "report" and m.mode({SW: "1"}) == "1"
    for v in ("0", "on", "weird", "", "2"):
        assert m.mode({SW: v}) == "0"


def test_the_switch_ships_at_zero_with_a_why_and_the_registers_name_it():
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"][SW] == "1" and len(cfg["why"][SW]) > 150          # armed 12-28 (round sp6)
    sw = json.loads((ROOT / "config" / "crissa-switches.json").read_text())
    assert SW in json.dumps(sw)
    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text())
    assert SW in json.dumps(docs)
    owed = json.loads((ROOT / "config" / "owed-verdicts.json").read_text())
    assert SW in json.dumps(owed)


def test_the_ask_head_and_the_system_line_state_facts_in_plain_words_and_name_no_matter():
    m = need()
    text = m.SYSTEM + "\n" + m.ASK_HEAD
    assert not re.search(r"\bnot\b|n't\b|\bno\b|\bnever\b|\bshe\b|\bher\b|\bhe\b|\bhis\b", text, re.I), text
    for w in ("lease", "renewal", "deposit", "tenant", "landlord", "at_most", "at_least", "more_than", "less_than"):
        assert w not in text.lower(), w
    for w in ('"limits"', '"limit"', '"limit_unit"', '"counted_as"', '"meets"', '"fails"', '"limit_itself_meets"'):
        assert w in text, w
    item = m.SCHEMA["properties"]["items"]["items"]
    assert set(item["properties"]) == {"n", "limits"} and item["required"] == ["n", "limits"]
    lim = item["properties"]["limits"]["items"]
    assert set(lim["properties"]) == {"limit", "limit_unit", "counted_as", "meets", "fails", "limit_itself_meets"}
    assert set(lim["required"]) == set(lim["properties"])
    assert m.RESPONSE_FORMAT["json_schema"]["strict"] is True


def test_no_list_of_words_and_no_matter_word_stands_in_the_module():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "limit_direction.py").read_text() if ld else ""
    assert src
    for w in ("lease", "landlord", "tenant", "Harborview", "Vendor", "renewal", "deposit", "holdover", "estoppel"):
        assert w.lower() not in src.lower(), w
    assert "_DERIVED_WORDS" not in src and "re.compile(" not in src


# ------------------------------------------------------------------ the kind, derived by arithmetic from the examples
@pytest.mark.parametrize("e, kind", [
    (_entry(9, "months", 6, 12, True), "at_most"),                  # up to 9 months: 6 meets, 12 fails, the limit itself meets
    (_entry(9, "months", 6, 12, False), "less_than"),
    (_entry(12, "months", 18, 3, True), "at_least"),
    (_entry(12, "months", 18, 3, False), "more_than"),
    (_entry(3, "percent", 2, 4, True), "at_most"),
    (_entry(150, "percent", 150, 200, True), "at_most"),            # the limit itself is the meeting example
    (_entry(10, "days", 10, 5, True), "at_least"),
    (_entry(10, "days", 15, 10, False), "more_than"),   # the limit itself is the failing example
    (_entry(1.5, "x", 1, 2, True), "at_most"),
])
def test_the_kind_is_derived_from_where_the_examples_stand_against_the_limit(e, kind):
    m = need()
    got, why = m.derive(e)
    assert got == kind and why == "", (got, why)


@pytest.mark.parametrize("e", [
    _entry(9, "months", 6, 7, True),                                 # both examples under the limit
    _entry(9, "months", 12, 15, True),                               # both over
    _entry(9, "months", 12, 12, True),                               # the same number twice
    _entry(9, "months", 9, 9, True),
    _entry(9, "months", 9, 12, False),                               # the limit itself meets and does not
    _entry(9, "months", 6, 9, True),                                 # the limit itself fails and meets
    _entry(9, "months", None, 12, True),
    _entry(9, "months", "six", 12, True),
    _entry(None, "months", 6, 12, True),
    _entry(9, "months", 6, 12, "yes"),
    {"limit": 9},
    "text",
])
def test_an_inconsistent_or_missing_answer_derives_unknown_with_a_reason(e):
    m = need()
    got, why = m.derive(e)
    assert got == "unknown" and why, (got, why)


def test_the_unit_and_the_words_of_the_answer_move_nothing():
    m = need()
    a = _entry(9, "months", 6, 12, True, counted="months before the end of the term")
    b = _entry(9, "dollars", 6, 12, True, counted="x")
    assert m.derive(a) == m.derive(b) == ("at_most", "")


# ------------------------------------------------------------------ the ask
ROWS = [
    {"title": "Liability cap", "printed": ["Liability cap", "Cap of no less than 12 months of fees paid or payable", "Clause 12.1"]},
    {"title": "Plain rule", "printed": ["Plain rule", "Written in plain words"]},
    {"title": "Fee growth", "printed": ["Fee growth", "Increases of at most 4 percent a year"]},
]


def _views(m):
    from crissa_bridge import row_card
    return [row_card.row_view(r) for r in ROWS]


def test_only_rows_whose_standard_holds_a_figure_are_asked_and_a_row_is_asked_once():
    m = need()
    v = _views(m)
    assert [n for n, _x in m.todo(v, [], [])] == [1, 3]
    prior = [{"row": 1, "title": v[0]["title"], "standard": v[0]["standard"], "limits": []}]
    assert [n for n, _x in m.todo(v, prior, [])] == [3]
    unj = [{"row": 3, "title": v[2]["title"], "standard": v[2]["standard"], "error": "X"}]
    assert m.todo(v, prior, unj) == []


def test_the_ask_shows_each_row_as_printed_with_its_clause_lines():
    m = need()
    v = _views(m)
    rows = [dict(v[0], clauses=[("msa.docx", "12.1", "The Vendor's liability will not exceed the Fees paid in the three (3) months before the claim.")]),
            dict(v[2], clauses=[])]
    u = m.ask_text(rows)
    assert u.startswith(m.ASK_HEAD)
    assert "ROW 1\nTITLE: Liability cap\nPRINTED: Cap of no less than 12 months of fees paid or payable | Clause 12.1\nCLAUSES:\nmsa.docx 12.1: The Vendor's liability" in u
    assert "ROW 2\nTITLE: Fee growth\nPRINTED: Increases of at most 4 percent a year\nCLAUSES:\n" in u
    assert u.count("\nROW ") == 2


def test_a_clause_line_is_cut_and_a_clause_the_card_names_is_read_from_the_documents():
    m = need()
    assert len(m.clause_line("d.docx", "5", "x" * 5000)) <= len("d.docx 5: ") + m.CLAUSE_CHARS + len(" [cut]")
    units = [{"file": "d.docx", "place": "line 1", "text": "AGREEMENT"}, {"file": "d.docx", "place": "line 2", "text": "5. Fees are 4 percent.\nsecond line"}]
    out = m.clause_texts(units, [["d.docx", "5"], ["d.docx", "9.9"], ["other.docx", "5"]])
    assert out and out[0][0] == "d.docx" and out[0][1] == "5" and "Fees are 4 percent" in out[0][2] and len(out) == 1


# ------------------------------------------------------------------ the answer, checked by code
class Ask:
    """A stand-in brain: answers each row by rule(n, title, standard) -> {"limits": [...]}; every user message is kept."""

    def __init__(self, rule=None, fail=None, raw=None):
        self.calls, self.rule, self.fail, self.raw = [], rule or self.default, fail, raw

    @staticmethod
    def default(n, title, std):
        if title == "Liability cap":
            return {"limits": [_entry(12, "months", 18, 3, True)]}
        if title == "Fee growth":
            return {"limits": [_entry(4, "percent", 3, 5, True)]}
        return {"limits": []}

    def __call__(self, system, user, rfmt=None):
        self.calls.append(user)
        if self.fail:
            raise self.fail
        if self.raw is not None:
            return self.raw
        out = []
        for blk in user.split("\nROW ")[1:]:
            n = int(blk.split("\n", 1)[0])
            title = re.search(r"TITLE: ([^\n]*)", blk).group(1)
            std = re.search(r"PRINTED: ([^\n]*)", blk).group(1)
            out.append(dict({"n": n}, **self.rule(n, title, std)))
        return {"items": out}


def _ask_rows(m, ask, prior=None, unj=None, clauses=None):
    v = _views(m)
    return m.run(v, lambda view: (clauses or {}).get(view["title"], []), prior or [], unj or [], ask, now=100.0)


def test_each_answer_is_recorded_with_its_derived_kind_and_the_row_number_of_the_template():
    m = need()
    recs, unj, cost = _ask_rows(m, Ask())
    assert unj == [] and [r["row"] for r in recs] == [1, 3]
    r1 = recs[0]
    assert set(r1) == {"row", "title", "standard", "limits", "asked_at"} and r1["title"] == "Liability cap"
    l1 = r1["limits"][0]
    assert (l1["limit"], l1["limit_unit"], l1["meets"], l1["fails"], l1["limit_itself_meets"], l1["kind"], l1["why"]) == (12, "months", 18, 3, True, "at_least", "")
    assert recs[1]["limits"][0]["kind"] == "at_most"
    assert cost["calls"] == 1 and cost["chars"] > len(m.ASK_HEAD) and set(cost) == {"calls", "chars", "seconds"}


def test_a_figureless_answer_and_an_inconsistent_one_are_kept_as_unknown_and_never_guessed():
    m = need()
    ask = Ask(rule=lambda n, t, s: {"limits": [_entry(12, "months", 3, 5, True)]})                  # both examples under the limit
    recs, unj, _c = _ask_rows(m, ask)
    assert unj == [] and [x["limits"][0]["kind"] for x in recs] == ["unknown", "unknown"] and all(x["limits"][0]["why"] for x in recs)


def test_a_broken_answer_is_unjudged_rows_and_the_run_goes_on():
    m = need()
    recs, unj, cost = _ask_rows(m, Ask(raw={"items": [{"n": 1, "limits": "none"}, {"n": 2}]}))
    assert recs == [] and [(u["row"], u["title"]) for u in unj] == [(1, "Liability cap"), (3, "Fee growth")] and cost["calls"] == 1
    recs, unj, _c = _ask_rows(m, Ask(fail=RuntimeError("down")))
    assert recs == [] and [u["error"] for u in unj] == ["RuntimeError"] * 2
    recs, unj, _c = _ask_rows(m, Ask(raw={"items": [{"n": 1, "limits": [{"limit": 12}]}, {"n": 2, "limits": []}]}))
    assert [r["row"] for r in recs] == [3] and [u["row"] for u in unj] == [1]


def test_seven_rows_an_ask():
    m = need()
    views = [{"title": "Row %d" % i, "standard": "At most %d days" % i} for i in range(1, 16)]
    ask = Ask(rule=lambda n, t, s: {"limits": []})
    recs, unj, cost = m.run(views, lambda v: [], [], [], ask)
    assert len(recs) == 15 and cost["calls"] == 3 and ask.calls[0].count("\nROW ") == m.ROWS_PER_CALL


def test_a_row_is_asked_once_per_chain():
    m = need()
    ask = Ask()
    recs, unj, _c = _ask_rows(m, ask)
    n = len(ask.calls)
    again, unj2, cost2 = _ask_rows(m, ask, recs, unj)
    assert len(ask.calls) == n and again == [] and cost2 == {"calls": 0, "chars": 0, "seconds": 0.0}


# ------------------------------------------------------------------ the kind of a sum's row
def _recs(m):
    return [{"row": 1, "title": "Liability cap", "standard": "s", "limits": [
        {"limit": 12, "limit_unit": "months", "kind": "at_least", "why": ""}], "asked_at": 1.0},
        {"row": 2, "title": "Default and cure", "standard": "s", "limits": [
            {"limit": 5, "limit_unit": "Business Days", "kind": "at_least", "why": ""}, {"limit": 30, "limit_unit": "days", "kind": "at_most", "why": ""}], "asked_at": 1.0},
        {"row": 3, "title": "Twice", "standard": "s", "limits": [
            {"limit": 5, "limit_unit": "days", "kind": "at_least", "why": ""}, {"limit": 5, "limit_unit": "months", "kind": "at_most", "why": ""}], "asked_at": 1.0},
        {"row": 4, "title": "Muddled", "standard": "s", "limits": [{"limit": 7, "limit_unit": "days", "kind": "unknown", "why": "both examples stand on one side of the limit"}], "asked_at": 1.0}]


def test_the_kind_for_a_sum_is_the_rows_entry_that_has_the_sums_limit():
    m = need()
    r = _recs(m)
    assert m.kind_for(r, [], "Liability cap", 12.0) == ("at_least", "")
    assert m.kind_for(r, [], "Default and cure", 30.0) == ("at_most", "")
    assert m.kind_for(r, [], "Default and cure", 5.0) == ("at_least", "")


def test_a_sum_whose_row_is_not_judged_or_whose_limit_is_not_in_the_answer_or_is_ambiguous_has_no_kind_and_says_why():
    m = need()
    r = _recs(m)
    k, why = m.kind_for(r, [], "Nothing", 12.0)
    assert k == "unknown" and "answer" in why
    k, why = m.kind_for(r, [{"row": 9, "title": "Gone", "standard": "s", "error": "X"}], "Gone", 4.0)
    assert k == "unknown" and why
    assert m.kind_for(r, [], "Liability cap", 13.0)[0] == "unknown"
    assert m.kind_for(r, [], "Twice", 5.0)[0] == "unknown"
    assert m.kind_for(r, [], "Muddled", 7.0)[0] == "unknown"


def test_the_would_line_says_agree_would_override_or_unknown():
    m = need()
    r = _recs(m)
    base = {"label": "Liability cap: 3 months vs 12", "title": "Liability cap", "value": 3.0, "limit": 12.0}
    assert m.would(r, [], dict(base, kind="least"))["would"] == "agree"
    assert m.would(r, [], dict(base, kind="at_least"))["would"] == "agree"
    w = m.would(r, [], dict(base, kind="more_than"))
    assert w["would"] == "strictness" and w["row_kind"] == "at_least" and w["asked_kind"] == "more_than"      # b31 S65: strictness alone is not an override
    w = m.would(r, [], dict(base, kind="at_most"))
    assert w["would"] == "would_override"
    assert m.would(r, [], dict(base, title="Muddled", limit=7.0, kind="at_most"))["would"] == "unknown"
    assert m.would(r, [], dict(base, kind="sideways"))["would"] == "unknown"
    assert m.would(r, [], dict(base, title=None))["would"] == "no_row"                           # b31 S60: a sum that names no row is counted apart from unknown


def test_the_side_of_a_prior_guard_drop_is_the_one_that_agrees_with_the_rows_kind():
    m = need()
    r = _recs(m)
    assert m.drop_side(r, [], "Liability cap", 12.0, "at_least", "at_most") == "kept"
    assert m.drop_side(r, [], "Liability cap", 12.0, "at_most", "at_least") == "refused"
    assert m.drop_side(r, [], "Liability cap", 12.0, "more_than", "less_than") == "neither"
    assert m.drop_side(r, [], "Muddled", 7.0, "at_least", "at_most") == "unknown"


# ------------------------------------------------------------------ in the job chain
LIMIT_SWITCHES = ("CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_ROW_SUMS", "CRISSA_FIX_ROWS_WHOLE")
DIR_SYSTEM = "You read checklist rows"


def _wrap(monkeypatch, rule=None, fail=None, card_rule=None, default_card=True):
    """The job's brain stand-in of the row-block tests with the direction ask (and the card ask) caught before the old branches."""
    seen = {"dir": [], "card": [], "order": []}
    if default_card and card_rule is None and os.environ.get(SW) == "1" and CARD_SW not in os.environ:          # b31 S80: value 1 acts only for a row asked with clause lines: the card names the liability clause
        monkeypatch.setenv(CARD_SW, "report")
        card_rule = lambda n, t, s: {"clauses": [{"doc": "msa.docx", "clause": "12.1"}]} if t == "Liability cap" else {"clauses": []}  # noqa: E731
    brain_dir = Ask(rule=rule, fail=fail)
    from crissa_bridge import row_card
    card = None
    if card_rule is not None:
        import test_row_card_20261226 as RCT
        card = RCT.Ask(rule=card_rule)

    def install(brain):
        def wrapped(messages, *, timeout, max_tokens, **_kw):
            s, u = messages[0]["content"], messages[1]["content"]
            if ld is not None and s == ld.SYSTEM:
                seen["order"].append("dir")
                seen["dir"].append(u)
                return json.dumps(brain_dir(s, u))
            if s == row_card.SYSTEM:
                seen["order"].append("card")
                seen["card"].append(u)
                return json.dumps(card(s, u) if card else {"items": []})
            if s.startswith("You prepare the calculations"):
                seen["order"].append("sums")
            return brain(messages, timeout=timeout, max_tokens=max_tokens)
        return wrapped
    real = RB._brain

    def brain_factory(*a, **k):
        return install(real(*a, **k))
    monkeypatch.setattr(RB, "_brain", brain_factory)
    return seen, brain_dir


def _liab(n, title, std):
    if title == "Liability cap":
        return {"limits": [_entry(12, "months", 18, 3, True)]}
    return {"limits": []}


def _first(law, monkeypatch, calcs=None, **kw):
    RB._on(monkeypatch, *LIMIT_SWITCHES)
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    rec: dict = {}
    jid, side, st = RB._go(law, monkeypatch, rec, sums_calcs=(lambda n, u: [dict(c) for c in calcs] if n == 1 else []) if calcs else None, **kw)
    return rec, side, st


def _calc(kind):
    c = json.loads(json.dumps(RB.LIMIT_CALC))
    c["args"]["limit_kind"] = kind
    return c


def test_at_zero_no_direction_ask_is_made_and_the_record_holds_nothing(law, monkeypatch):
    seen, _b = _wrap(monkeypatch, _liab)
    _r, side, _st = _first(law, monkeypatch, [_calc("least")])
    assert seen["dir"] == [] and not any(k.startswith("limit_direction") for k in side)
    review = RB._rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    assert not any(k.startswith("limit_direction") for k in review)


def test_at_report_the_ask_is_made_once_after_the_card_before_the_sums_and_recorded(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    monkeypatch.setenv(CARD_SW, "report")
    seen, _b = _wrap(monkeypatch, _liab, card_rule=lambda n, t, s: {"clauses": [{"doc": "msa.docx", "clause": "12.1"}]} if t == "Liability cap" else {"clauses": []})
    _r, side, _st = _first(law, monkeypatch, [_calc("least")])
    assert len(seen["dir"]) == 1 and seen["order"][:3] == ["card", "dir", "sums"]
    u = seen["dir"][0]
    assert "TITLE: Liability cap" in u and "msa.docx 12.1:" in u                                    # the clause the card names rides in the ask
    assert side["limit_direction"][0]["title"] == "Liability cap" and side["limit_direction_unjudged"] == []
    assert side["limit_direction"][0]["limits"][0]["kind"] == "at_least" and side["limit_direction_cost"]["calls"] == 1
    w = side["limit_direction_would"]
    assert len(w) == 1 and w[0]["would"] == "agree" and w[0]["row_kind"] == "at_least" and w[0]["asked_kind"] == "at_least"
    review = RB._rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    assert review["limit_direction"] == side["limit_direction"] and review["limit_direction_unjudged"] == []


def test_at_report_a_sum_whose_kind_runs_the_other_way_is_recorded_would_override_and_still_runs_as_listed(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    _wrap(monkeypatch, _liab)
    _r, side, _st = _first(law, monkeypatch, [_calc("most")])
    w = side["limit_direction_would"]
    assert [x["would"] for x in w] == ["would_override"] and w[0]["row_kind"] == "at_least" and w[0]["asked_kind"] == "at_most"
    assert any("at most" in str(s.get("result")) for s in side["sums"]), side["sums"]               # the sum ran with the brain's own kind


def test_a_failed_ask_leaves_the_rows_unjudged_the_sum_unknown_and_the_job_goes_on(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    _wrap(monkeypatch, fail=RuntimeError("the brain is down"))
    _r, side, st = _first(law, monkeypatch, [_calc("least")])
    assert st["state"] == "done" and side["limit_direction"] == [] and side["limit_direction_unjudged"] and side["limit_direction_cost"]["calls"] == 1
    assert [x["would"] for x in side["limit_direction_would"]] == ["unknown"]


def test_a_fix_job_makes_no_direction_ask_and_holds_the_first_jobs_answer(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    seen, _b = _wrap(monkeypatch, _liab)
    _r1, first, _st = _first(law, monkeypatch, [_calc("least")])
    assert len(seen["dir"]) == 1
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    rec2: dict = {}
    _jid, fix, _st2 = RB._go(law, monkeypatch, rec2, answers=[{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}],
                             sums_calcs=lambda n, u: [_calc("most")] if n == 1 else [])
    assert rec2.get("fix") and len(seen["dir"]) == 1
    assert fix["limit_direction"] == first["limit_direction"] and fix["limit_direction_cost"]["calls"] == 0
    assert [x["would"] for x in fix["limit_direction_would"]] == ["would_override"]               # the held answer judged this round's sum too


def test_at_one_the_acting_road_is_built_and_the_record_never_says_not_built(law, monkeypatch):
    monkeypatch.setenv(SW, "1")
    seen, _b = _wrap(monkeypatch, _liab)
    _r, side, st = _first(law, monkeypatch, [_calc("most")])
    assert st["state"] == "done" and len(seen["dir"]) == 1 and "limit_direction_not_built" not in side        # b31 S60: value 1 acts
    assert [x["would"] for x in side["limit_direction_would"]] == ["would_override"]
    assert any("at least" in str(s.get("result")) for s in side["sums"])                              # the row's kind ran
    assert not hasattr(need(), "acting_road")


def test_at_report_the_record_never_says_not_built(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    _wrap(monkeypatch, _liab)
    _r, side, _st = _first(law, monkeypatch, [_calc("least")])
    assert "limit_direction_not_built" not in side


def test_a_prior_guard_drop_records_which_side_agrees_with_the_rows_kind(monkeypatch):
    monkeypatch.setenv(SW, "report")
    monkeypatch.setenv("CRISSA_FILL_LIMIT_SUMS", "1")
    m = need()
    d = {"row_index": [{"title": "Liability cap", "standard": "x"}], "limit_prior": {}, "sums": [],
         "limit_direction": [{"row": 1, "title": "Liability cap", "standard": "x", "limits": [{"limit": 9, "limit_unit": "months", "kind": "at_least", "why": ""}], "asked_at": 1.0}],
         "limit_direction_unjudged": []}
    c = {"label": "Liability cap: 12 months vs 9", "action": "limit_check", "args": {"value": 12, "limit": 9, "limit_kind": "at_least", "value_unit": "months", "limit_unit": "months"}}
    refused = job_chain._limit_key_for(c, d)
    kept = refused.replace("|at_least|", "|at_most|")
    fk, _dr = job_chain._limit_figures_key(refused)
    d["limit_prior"] = {fk: {"key": kept, "dir": "upper", "label": "Liability cap: 12 months vs 9", "result": "r"}}
    out = job_chain._limit_prior_refuse(d, [c])
    assert out == [] and d["limit_prior_refused"] and d["limit_direction_drops"] == [
        {"label": "Liability cap: 12 months vs 9", "kept": kept, "refused": refused, "row_kind": "at_least", "agrees": "refused"}]
    d0 = dict(d, limit_direction_drops=None)
    d0.pop("limit_direction_drops")
    d0["limit_direction"] = []
    d0["limit_prior_refused"] = []
    job_chain._limit_prior_refuse(d0, [c])
    assert d0["limit_direction_drops"][0]["agrees"] == "unknown"
    monkeypatch.setenv(SW, "0")
    d1 = {"row_index": d["row_index"], "limit_prior": d["limit_prior"], "sums": []}
    job_chain._limit_prior_refuse(d1, [c])
    assert "limit_direction_drops" not in d1


# ------------------------------------------------------------------ the golden: every other ask equals the base, to the character
def _scenario_limits(law, monkeypatch) -> dict:
    """The first fill and the row-fix round with the limit switches on and a limit sum listed in round 1. The asks of both."""
    RB._on(monkeypatch, *LIMIT_SWITCHES)
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    r1: dict = {}
    _j, side1, _s = RB._go(law, monkeypatch, r1, sums_calcs=lambda n, u: [_calc("least")] if n == 1 else [])
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    r2: dict = {}
    RB._go(law, monkeypatch, r2, answers=[{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}], sums_calcs=lambda n, u: [_calc("least")] if n == 1 else [])
    return {"sums1": r1["sums"], "fill1": r1["fill"], "sums2": r2["sums"], "fix2": r2["fix"], "calcs1": [s["result"] for s in side1.get("sums") or []]}


def test_capture_the_base_asks_with_the_limit_switches_on(law, monkeypatch):
    """Run with LIMIT_DIRECTION_CAPTURE=<path> on the BASE code to write the golden; otherwise a no-op."""
    path = os.environ.get("LIMIT_DIRECTION_CAPTURE")
    if not path:
        pytest.skip("capture only")
    Path(path).write_text(json.dumps(_scenario_limits(law, monkeypatch), indent=1, sort_keys=True))


def test_at_zero_and_at_report_every_sums_fill_and_fix_ask_equals_the_base_to_the_character(law, monkeypatch):
    gold = json.loads(GOLDEN.read_text())
    for v in ("0", "report"):
        monkeypatch.setenv(SW, v)
        _wrap(monkeypatch, _liab)
        got = _scenario_limits(law, monkeypatch)
        assert json.loads(json.dumps(got, sort_keys=True)) == gold, "an ask moved at %s" % v
