"""B30 the compare job (CRISSA_JOB_COMPARE, default on): a helpers job with compare: true over two deals' documents (two practice
deals made by make_practice_deal) -> the sums -> ONE brain turn fills the kit's compare-and-recommend template -> DRAFT -> the judge
clears it. Fake brain only: no port, no card, no network."""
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
from crissa_bridge import (board_call, calculate_call, helpers_call, job_chain, job_queue, judge_call,  # noqa: E402
                           practice_deal, review_ledger, review_stamp)

SEEN: dict = {}


def _deal(home: Path, name: str, **k) -> dict:
    g = practice_deal.make(dict({"name": name, "units": 8, "gaps": ["memo_overstates_occupancy"]}, **k),
                           docs_root=home / "documents", key_root=home / "keys")
    return {"folder": g["folder"], "xlsx": g["folder"] / g["files"][1], "plan": g["plan"]}


def _brain(deals: dict, values=None):
    def ask(messages, *, timeout, max_tokens):
        system, user = messages[0]["content"], messages[1]["content"]
        if system.startswith("You are a careful reader"):
            d = next(v for v in deals.values() if v["xlsx"].name in user or v["folder"].name in user) \
                if any(v["xlsx"].name in user or v["folder"].name in user for v in deals.values()) else None
            if d is None:                                         # the helper's message names its document's places only
                d = next(v for v in deals.values() if str(v["plan"]["annual_rent"]) in user)
            p = d["plan"]
            return json.dumps({"facts": [
                {"fact": "Annual rent, rent roll total", "figure": str(p["annual_rent"]), "place": "Rent_Roll!F%d" % (4 + p["units"]),
                 "quote": str(p["annual_rent"])}], "calcs": [], "not_found": []})
        if system.startswith("You prepare the calculations"):
            SEEN["sums"] = user
            return json.dumps({"calcs": []})
        SEEN["fill_system"], SEEN["fill"] = system, user
        return json.dumps({"values": values(deals) if callable(values) else (values or {})})
    return ask


@pytest.fixture()
def cj(tmp_path, monkeypatch):
    h = RL._home(tmp_path, monkeypatch)
    for m in (job_queue, board_call, judge_call, job_chain, practice_deal):
        monkeypatch.setattr(m, "HOME", h)
    monkeypatch.setenv("CRISSA_JOB_QUEUE", "1")
    monkeypatch.setenv("CRISSA_JUDGE_BACKGROUND", "1")
    monkeypatch.setenv("CRISSA_HELPERS", "1")
    monkeypatch.setenv("CRISSA_HELPERS_FACE_FIRST", "off")
    monkeypatch.setenv("CRISSA_HELPERS_CONFIG", str(tmp_path / "none.json"))
    for k in ("CRISSA_JOB_CHAIN", "CRISSA_JOB_COMPARE", "HOUSE_FACE_FIRST"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(job_queue, "HEAT_READ", lambda: None)
    monkeypatch.setattr(helpers_call, "read_heat", lambda: {})
    monkeypatch.setattr(job_queue, "gate_wait", lambda label="job": None)
    helpers_call.note_asker("bau", True)
    calculate_call.note_asker("bau", True)
    job_queue.reset_for_tests()
    job_queue.note_asker("bau", True)
    judge_call.note_asker("bau", True, "the User")
    judge_call.register()
    helpers_call.register_on(job_queue)
    review_ledger.clear()
    SEEN.clear()
    deals = {"a": _deal(h, "Alpha Court"), "b": _deal(h, "Beta Place", avg_rent=3100)}
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(deals, values=_good_values))
    yield h, deals
    job_queue.reset_for_tests()
    review_ledger.clear()


def _good_values(deals):
    a, b = deals["a"]["plan"], deals["b"]["plan"]
    better = "deal_b" if b["annual_rent"] > a["annual_rent"] else "deal_a"
    return {"deal_a_name": "a name the brain made up", "deal_b_name": "another",
            "deal_a_annual_rent": str(a["annual_rent"]), "deal_b_annual_rent": str(b["annual_rent"]),
            "recommendation": "Beta Place-INVENTED: its rent roll shows %s a year against %s." % (
                b["annual_rent"], a["annual_rent"]) if better == "deal_b" else "Alpha Court-INVENTED.",
            "reasons": "- Higher rent on the rent roll.", "risks": "- Check the occupancy the memo claims."}


def _args(deals, **k):
    a = {"jobs": [{"document": str(deals["a"]["xlsx"]), "brief": "annual rent"},
                  {"document": str(deals["b"]["xlsx"]), "brief": "annual rent"}], "compare": True}
    a.update(k)
    return a


def test_two_deals_side_by_side_to_a_checked_compare_memo(cj, monkeypatch):
    h, deals = cj
    monkeypatch.setenv("CRISSA_REVIEW_NOT_STATED_CLAIM", "0")   # b31 S107: this fake reader states the rent only; the hold has its own row below
    jid = job_queue.enqueue("helpers", _args(deals))
    job_queue.drain()
    j = job_queue.status(jid)
    assert j["state"] == "done", j
    assert [s["title"] for s in j["steps"]][1:] == ["Run the sums the compare and recommend memo needs",
                                                     "Fill the compare and recommend memo as a draft"]
    assert "DEAL A = Alpha-Court-INVENTED\nDEAL B = Beta-Place-INVENTED" in SEEN["fill"]
    assert "DOCUMENT Alpha-Court-INVENTED/02_rent_roll" in SEEN["fill"] and "DOCUMENT Beta-Place-INVENTED/02_" in SEEN["fill"]
    assert SEEN["fill_system"].startswith("You compare two property deals")
    out = h / "outputs" / "compare-and-recommend-Alpha-Court-INVENTED-vs-Beta-Place-INVENTED-DRAFT.md"
    assert out.is_file()
    text = out.read_text()
    assert "Compare and recommend: Alpha-Court-INVENTED and Beta-Place-INVENTED" in text      # the names are code's, not the brain's
    assert "a name the brain made up" not in text and "{{" not in text
    assert "Not stated" in text                                                             # the fields no fact answers
    checked = h / "outputs" / "compare-and-recommend-Alpha-Court-INVENTED-vs-Beta-Place-INVENTED-CHECKED.md"
    assert checked.is_file() and review_stamp.read_stamp(checked).startswith("CHECKED")
    assert not list((h / "documents").rglob(job_chain.COMPARE_NAME))                      # the kit's template never in a documents folder
    assert (h / "jobs" / "compare-template" / job_chain.COMPARE_NAME).read_text() == job_chain.COMPARE_TEMPLATE


def test_a_compare_memo_saying_not_stated_for_figures_the_papers_hold_stays_a_draft(cj):
    """b31 S107 (CRISSA_REVIEW_NOT_STATED_CLAIM ships 1): the papers state the units, the NOI and the rent roll's occupancy, the memo
    says Not stated for them: never CHECKED."""
    h, deals = cj
    jid = job_queue.enqueue("helpers", _args(deals))
    job_queue.drain()
    assert job_queue.status(jid)["state"] == "done"
    stem = h / "outputs" / "compare-and-recommend-Alpha-Court-INVENTED-vs-Beta-Place-INVENTED"
    assert not Path(str(stem) + "-CHECKED.md").is_file()
    rec = json.loads(Path(str(stem) + "-DRAFT.review.json").read_text())
    assert any(f.startswith("NOT STATED CLAIM: deal_a_units") for f in rec["last_flags"]), rec["last_flags"]
    assert not any("figs" in r for r in rec["reads"])                  # a record never holds a paper's figures


def test_a_figure_the_brain_made_up_is_not_cleared(cj, monkeypatch):
    h, deals = cj
    monkeypatch.setattr(helpers_call, "ask_brain", _brain(deals, values={"deal_a_annual_rent": "9,999,999", "recommendation": "Neither."}))
    jid = job_queue.enqueue("helpers", _args(deals))
    job_queue.drain()
    assert job_queue.status(jid)["state"] == "done"
    assert list((h / "outputs").glob("compare-and-recommend-*-DRAFT.md"))
    assert not list((h / "outputs").glob("compare-and-recommend-*-CHECKED.md"))           # 9,999,999 traces to nothing


def test_one_folder_is_refused_at_the_start(cj):
    h, deals = cj
    a = _args(deals)
    a["jobs"][1]["document"] = str(deals["a"]["folder"] / next(p.name for p in deals["a"]["folder"].glob("03_*")))
    assert "two deals" in job_chain.validate(a) and "nothing was started" in job_chain.validate(a)


def test_a_missing_document_is_refused_at_the_start(cj):
    h, deals = cj
    a = _args(deals)
    a["jobs"][1]["document"] = "no-such-file.xlsx"
    assert job_chain.validate(a).startswith("The document no-such-file.xlsx could not be found")


def test_the_users_own_template_wins_and_switch_off_is_a_plain_helpers_job(cj, monkeypatch):
    h, deals = cj
    assert job_chain.is_compare(_args(deals)) and job_chain.wants_chain(_args(deals))
    own = _args(deals, template="summary-template.xlsx")
    assert not job_chain.is_compare(own) and job_chain.template_of(own) == "summary-template.xlsx"
    monkeypatch.setenv("CRISSA_JOB_COMPARE", "0")
    assert not job_chain.is_compare(_args(deals)) and not job_chain.wants_chain(_args(deals))


def test_the_tool_description_tells_the_brain_how_to_ask_for_a_compare(cj):
    t = [x for x in job_queue.tools() if x["function"]["name"] == "start_background_job"][0]
    assert "compare: true" in json.dumps(t)
