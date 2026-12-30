"""12-26 (build 31 wave 11, S43). THE ROW CARD: what each checklist row is about, asked of the brain once per chain before the first sums ask.
REPORT ONLY. Invented text only; a fake ask is injected (no brain, no port, no rehearsal folder read).
ONE switch, CRISSA_FILL_ROW_CARD (shipped and code default '0'): 0 = no ask, every ask and record as before; report = the card ask is made
before the first sums ask of a chain's first job and recorded, and every other ask, list and check equals the base to the character."""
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

import test_law_quote_20261224 as LQ  # noqa: E402
import test_row_block_20261224 as RB  # noqa: E402
from test_job_chain_20261216 import jc  # noqa: E402,F401  (the fixture)
from test_row_block_20261224 import law  # noqa: E402,F401  (the fixture)
from crissa_bridge import helpers_call, job_chain, row_card as rc  # noqa: E402

SW = rc.ROW_CARD_ENV
CAT = [{"file": "doc_a.docx", "date": "1 March 2024", "heads": ["AGREEMENT", "Dated 1 March 2024."],
        "clauses": [("1", "Basics"), ("1.1", "Definitions"), ("3.3", "Option to extend"), ("5", "Fees")]},
       {"file": "doc_b.docx", "date": "", "heads": ["FIRST AMENDMENT"], "clauses": [("1", "Replacement"), ("4", "Fees changed")]}]
V = [{"title": "Notice", "standard": "Notice is due 9 months before the term ends | Clause 3.3"},
     {"title": "Fee growth", "standard": "Increases of at most 4 percent a year | Clause 5"},
     {"title": "Plain rule", "standard": "Written in plain words"}]


class Ask:
    """A stand-in brain: answers each row by `rule(n, title, standard) -> an item dict without n`; every user message is kept."""

    def __init__(self, rule=None, fail=None, raw=None):
        self.calls, self.rule, self.fail, self.raw = [], rule or self.default, fail, raw

    @staticmethod
    def default(n, title, std):
        if title == "Notice":
            return {"clauses": [{"doc": "doc_a.docx", "clause": "3.3"}, {"doc": "doc_b.docx", "clause": "1"}]}
        if title == "Fee growth":
            return {"clauses": [{"doc": "doc_a.docx", "clause": "5"}, {"doc": "doc_b.docx", "clause": "4"}]}
        return {"clauses": []}

    def __call__(self, system, user, rfmt=None):
        self.calls.append(user)
        if self.fail:
            raise self.fail
        if self.raw is not None:
            return self.raw
        out = []
        for blk in user.split("\nROW ")[1:]:
            n = int(blk.split("\n", 1)[0])
            if "\nTITLE: " not in blk:
                continue
            title = re.search(r"TITLE: ([^\n]*)", blk).group(1)
            std = re.search(r"PRINTED: ([^\n]*)", blk).group(1)
            out.append(dict({"n": n}, **self.rule(n, title, std)))
        return {"items": out}


# ------------------------------------------------------------------ the switch and the words
def test_the_switch_reads_and_has_no_acting_value():
    assert rc.mode({}) == "0" and rc.mode({SW: "report"}) == "report" and rc.mode({SW: "REPORT"}) == "report"
    for v in ("0", "1", "on", "weird", ""):
        assert rc.mode({SW: v}) == "0"


def test_the_switch_ships_at_zero_with_a_why():
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"][SW] == "0" and len(cfg["why"][SW]) > 150


def test_the_banned_words_are_absent_from_the_ask_head_and_the_system_line():
    text = rc.SYSTEM + "\n" + rc.ASK_HEAD
    assert not re.search(r"\bnot\b|n't\b|\bno\b|\bnever\b|\bshe\b|\bher\b|\bhe\b|\bhis\b", text, re.I), text
    for w in ("lease", "renewal", "deposit", "tenant", "landlord"):
        assert w not in text.lower(), w
    assert '"clauses"' in text
    for gone in ("counts", "words", "back_from_a_day", '"none"'):          # S44: the judgement of how a standard counts failed its round and left the ask
        assert gone not in text, gone
    assert set(rc.SCHEMA["properties"]["items"]["items"]["properties"]) == {"n", "clauses"}
    assert rc.SCHEMA["properties"]["items"]["items"]["required"] == ["n", "clauses"]
    assert not hasattr(rc, "COUNTS") and not hasattr(rc, "would") and not hasattr(rc, "words_found")


# ------------------------------------------------------------------ the ask
def test_the_ask_holds_each_document_once_with_its_opening_lines_and_clause_labels_with_headings_and_each_row_as_printed():
    u = rc.ask_text(CAT, V)
    assert u.count("DOCUMENT\ndoc_a.docx\nDATED: 1 March 2024\nOPENING LINES") == 1 and u.count("DOCUMENT\ndoc_b.docx\nOPENING LINES") == 1
    assert "\ndoc_a.docx\n" in u and "\ndoc_b.docx\n" in u                  # S44: a name stands alone on its line, to be copied whole
    assert "DOCUMENT doc_a.docx" not in u and "DOCUMENT doc_b.docx" not in u
    assert "OPENING LINES: AGREEMENT | Dated 1 March 2024." in u
    assert "3.3 Option to extend" in u and "4 Fees changed" in u
    assert "ROW 1\nTITLE: Notice\nPRINTED: Notice is due 9 months before the term ends | Clause 3.3" in u
    assert "ROW 3\nTITLE: Plain rule" in u
    assert u.startswith(rc.ASK_HEAD)


def test_no_clause_body_is_in_the_ask_only_the_heading_line_cut():
    long_line = "5. Fees " + "x" * 300
    spans = {"d.docx": [{"label": "", "place": "line 1", "text": "TITLE"}, {"label": "5", "place": "line 2", "text": long_line + "\nsecond line body"}]}
    units = [{"file": "d.docx", "place": "line 1", "text": "TITLE"}, {"file": "d.docx", "place": "line 2", "text": long_line + "\nsecond line body"}]
    cat = rc.catalog(units)
    assert cat[0]["file"] == "d.docx" and cat[0]["heads"] == ["TITLE"]
    (lab, hd), = cat[0]["clauses"]
    assert lab == "5" and len(hd) <= rc.HEADING_CHARS + len(" [cut]") and "second line body" not in hd and not hd.startswith("5")
    assert spans


def test_twelve_rows_an_ask_and_a_fourteen_row_checklist_makes_two_asks():
    ask = Ask(rule=lambda n, t, s: {"clauses": []})
    views = [{"title": "Row %d" % i, "standard": "Standard %d" % i} for i in range(1, 15)]
    recs, unj, cost = rc.run(views, CAT, [], [], ask)
    assert cost["calls"] == 2 and len(ask.calls) == 2 and len(recs) == 14 and unj == []
    assert ask.calls[0].count("\nROW ") == 12 and ask.calls[1].count("\nROW ") == 2
    assert all("ROW 13\n" not in c for c in ask.calls[:1]) and [r["row"] for r in recs] == list(range(1, 15))
    assert cost["chars"] == sum(len(rc.SYSTEM) + len(c) for c in ask.calls) and set(cost) == {"calls", "chars", "seconds"}


# ------------------------------------------------------------------ what code checks
def test_a_clause_label_the_document_lacks_goes_to_not_found_and_a_document_not_listed_too():
    ask = Ask(rule=lambda n, t, s: {"clauses": [{"doc": "doc_a.docx", "clause": "3.3"}, {"doc": "doc_a.docx", "clause": "9.9"}, {"doc": "doc_b.docx", "clause": "3.3"},
                                                {"doc": "other.docx", "clause": "1"}]})
    recs, unj, _c = rc.run(V[:1], CAT, [], [], ask)
    assert recs[0]["clauses"] == [["doc_a.docx", "3.3"]]
    assert recs[0]["not_found"] == [["doc_a.docx", "9.9"], ["doc_b.docx", "3.3"], ["other.docx", "1"]]


def test_a_record_holds_the_clauses_only_no_counts_no_words_no_found():
    recs, _u, _c = rc.run(V[:2], CAT, [], [], Ask())
    assert all(set(r) == {"row", "title", "standard", "clauses", "not_found", "asked_at"} for r in recs)
    assert [r["clauses"] for r in recs] == [[["doc_a.docx", "3.3"], ["doc_b.docx", "1"]], [["doc_a.docx", "5"], ["doc_b.docx", "4"]]]


def test_a_doc_that_is_the_listed_name_with_the_listings_own_leading_word_is_the_listed_document():
    """S44: the brain copied 'DOCUMENT <name>' in 3 of 5 law cards and every clause was dropped as not_found."""
    ask = Ask(rule=lambda n, t, s: {"clauses": [{"doc": "DOCUMENT doc_a.docx", "clause": "3.3"}, {"doc": "document  doc_b.docx", "clause": "1"},
                                                {"doc": "Document: doc_a.docx", "clause": "5"}, {"doc": "DOCUMENT other.docx", "clause": "1"}]})
    recs, _u, _c = rc.run(V[:1], CAT, [], [], ask)
    assert recs[0]["clauses"] == [["doc_a.docx", "3.3"], ["doc_b.docx", "1"], ["doc_a.docx", "5"]]
    assert recs[0]["not_found"] == [["DOCUMENT other.docx", "1"]]


def test_a_listed_name_that_itself_begins_with_that_word_is_matched_whole_first():
    cat = [{"file": "Document plan.docx", "date": "", "heads": [], "clauses": [("1", "A")]}, {"file": "plan.docx", "date": "", "heads": [], "clauses": [("1", "B")]}]
    ask = Ask(rule=lambda n, t, s: {"clauses": [{"doc": "Document plan.docx", "clause": "1"}, {"doc": "Document Document plan.docx", "clause": "1"}]})
    recs, _u, _c = rc.run(V[:1], cat, [], [], ask)
    assert recs[0]["clauses"] == [["Document plan.docx", "1"]] and recs[0]["not_found"] == []          # the whole name is the listed one first; one prefix taken off


def test_a_broken_answer_is_unjudged_rows_and_the_run_goes_on():
    recs, unj, cost = rc.run(V, CAT, [], [], Ask(raw={"items": [{"n": 1, "clauses": "none"}, {"n": 2}]}))
    assert recs == [] and [(u["row"], u["title"]) for u in unj] == [(1, "Notice"), (2, "Fee growth"), (3, "Plain rule")]
    assert unj[2]["error"] == "no answer for this row" and cost["calls"] == 1
    recs, unj, cost = rc.run(V, CAT, [], [], Ask(fail=RuntimeError("down")))
    assert recs == [] and [u["error"] for u in unj] == ["RuntimeError"] * 3 and cost["calls"] == 1
    good = Ask(raw={"items": [dict(Ask.default(1, "Notice", ""), n=1), {"n": 2, "clauses": [{"doc": "doc_a.docx"}]}]})
    recs, unj, _c = rc.run(V[:2], CAT, [], [], good)
    assert [r["row"] for r in recs] == [1] and [u["row"] for u in unj] == [2]


def test_a_row_is_asked_once_per_chain_the_prior_records_and_the_failed_rows_are_not_asked_again():
    ask = Ask()
    recs, unj, cost = rc.run(V, CAT, [], [], ask)
    n = len(ask.calls)
    again, unj2, cost2 = rc.run(V, CAT, recs, unj, ask)
    assert len(ask.calls) == n and again == [] and unj2 == [] and cost2 == {"calls": 0, "chars": 0, "seconds": 0.0}
    only = Ask(fail=RuntimeError("down"))
    _r, failed, _c = rc.run(V, CAT, [], [], only)
    rc.run(V, CAT, [], failed, ask)
    assert len(ask.calls) == n                                                      # a failed row is asked no more in the chain


# ------------------------------------------------------------------ in the job chain
CARD_SYSTEM = rc.SYSTEM


def _wrap(monkeypatch, card_rule=None, fail=None):
    """The job's brain stand-in of the row-block tests, with the card ask caught before it reaches the old branches."""
    inner = {}
    seen = {"card": [], "order": []}
    card = Ask(rule=card_rule, fail=fail)

    def install(brain):
        def wrapped(messages, *, timeout, max_tokens, **_kw):
            s, u = messages[0]["content"], messages[1]["content"]
            if s == CARD_SYSTEM:
                seen["order"].append("card")
                seen["card"].append(u)
                return json.dumps(card(s, u))
            if s.startswith("You prepare the calculations"):
                seen["order"].append("sums")
            return brain(messages, timeout=timeout, max_tokens=max_tokens)
        return wrapped
    real = RB._brain

    def brain_factory(*a, **k):
        return install(real(*a, **k))
    monkeypatch.setattr(RB, "_brain", brain_factory)
    return seen, card


def _msa_card(n, title, std):
    if title == "Liability cap":
        return {"clauses": [{"doc": "msa.docx", "clause": "12.1"}, {"doc": "msa.docx", "clause": "99.9"}], }
    return {"clauses": []}


def _first(law, monkeypatch, **kw):
    monkeypatch.delenv("CRISSA_FILL_FIX_ROWS", raising=False)
    rec: dict = {}
    jid, side, st = RB._go(law, monkeypatch, rec, **kw)
    return rec, side, st


def test_at_zero_no_card_ask_is_made_and_the_record_holds_no_card(law, monkeypatch):
    seen, _card = _wrap(monkeypatch, _msa_card)
    _rec1, side, _st = _first(law, monkeypatch)
    assert seen["card"] == [] and not any(k.startswith("row_card") for k in side)
    rec = RB._rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")
    assert not any(k.startswith("row_card") for k in rec)


def test_at_report_the_card_is_asked_once_before_the_first_sums_ask_and_recorded(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    seen, _card = _wrap(monkeypatch, _msa_card)
    _rec1, side, _st = _first(law, monkeypatch)
    assert len(seen["card"]) == 1 and seen["order"][0] == "card" and seen["order"].index("sums") == 1
    u = seen["card"][0]
    assert "DOCUMENT\nmsa.docx\n" in u and "12.1 " in u and "TITLE: Liability cap" in u and "PRINTED: Cap of no less than 12 months of fees paid or payable" in u
    assert len(side["row_card"]) == 5 and side["row_card_unjudged"] == []
    r1 = side["row_card"][0]
    assert set(r1) == {"row", "title", "standard", "clauses", "not_found", "asked_at"}
    assert (r1["row"], r1["title"], r1["clauses"], r1["not_found"]) == (1, "Liability cap", [["msa.docx", "12.1"]], [["msa.docx", "99.9"]])
    assert side["row_card_cost"]["calls"] == 1 and side["row_card_cost"]["chars"] > len(rc.ASK_HEAD) and "seconds" in side["row_card_cost"]
    assert "row_card_would" not in side
    review = RB._rec(law, side["written"]["name"].rsplit(".", 1)[0] + ".review.json")           # the card travels with the list's review record
    assert review["row_card"] == side["row_card"] and review["row_card_unjudged"] == [] and "row_card_would" not in review


def test_at_zero_and_at_report_every_sums_fill_and_fix_ask_equals_the_base_to_the_character(law, monkeypatch):
    gold = json.loads(RB.GOLDEN.read_text())
    for v in ("0", "report"):
        monkeypatch.setenv(SW, v)
        _wrap(monkeypatch, _msa_card)
        got = RB._scenario(law, monkeypatch)
        assert json.loads(json.dumps(got, sort_keys=True)) == gold, "an ask moved at %s" % v


def test_a_fix_job_makes_no_card_ask_and_holds_the_first_jobs_card(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    seen, _card = _wrap(monkeypatch, _msa_card)
    _rec1, first, _st = _first(law, monkeypatch)
    n = len(seen["card"])
    assert n == 1
    monkeypatch.setenv("CRISSA_FILL_FIX_ROWS", "1")
    rec2: dict = {}
    _jid, fix, _st2 = RB._go(law, monkeypatch, rec2, answers=[{k: LQ.BAR[k] for k in ("finding_4", "finding_6", "finding_8")}])
    assert rec2.get("fix") and len(seen["card"]) == n                                    # the fix round ran and asked no card
    assert [r["row"] for r in fix["row_card"]] == [r["row"] for r in first["row_card"]] and fix["row_card_cost"]["calls"] == 0
    assert [(r["title"], r["clauses"]) for r in fix["row_card"]] == [(r["title"], r["clauses"]) for r in first["row_card"]]


def test_a_broken_card_answer_leaves_the_rows_unjudged_and_the_job_goes_on(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    _wrap(monkeypatch, fail=RuntimeError("the brain is down"))
    _rec1, side, st = _first(law, monkeypatch)
    assert st["state"] == "done" and side["row_card"] == [] and len(side["row_card_unjudged"]) == 5
    assert side["row_card_unjudged"][0]["error"] == "RuntimeError" and side["row_card_cost"]["calls"] == 1


def test_no_would_line_is_written_in_a_job(law, monkeypatch):
    monkeypatch.setenv(SW, "report")
    RB._on(monkeypatch, "CRISSA_FILL_LIMIT_SUMS", "CRISSA_FILL_ROW_SUMS")
    _wrap(monkeypatch, _msa_card)
    _rec1, side, _st = _first(law, monkeypatch, sums_calcs=lambda n, u: [RB.LIMIT_CALC] if n == 1 else [])
    assert "row_card_would" not in side and job_chain and helpers_call
