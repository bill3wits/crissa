"""(round 2 C) The morning page numbers the proposed memories; 'keep 1 and 3' / 'keep them all' / 'none' on a later turn of the User's writes the chosen lines through the
EXISTING memory road (own_tools.remember), never the pass itself; a guest cannot; Office with a document refuses; kept ones are marked kept on the page's next showing."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import desk_round as D  # noqa: E402


def brain(msgs):
    if msgs[0]["content"] == D.DAY_SYSTEM:
        return ("DAY: a day.\nMEMORIES:\n- Rent is quoted monthly -- said twice\n- Call the plumber Friday -- a dated task\n"
                "- The lease ends in June -- from the lease note")
    return "BRIEF: a note.\nNEXT: NONE"


@pytest.fixture
def made(tmp_path, monkeypatch):
    home, share = tmp_path / "home", tmp_path / "share"
    home.mkdir()
    share.mkdir()
    monkeypatch.delenv("CRISSA_DESK", raising=False)
    D.ensure_desk(share)
    (D.tray(share) / "a.txt").write_text("a note")
    called = []
    out = D.run_pass(home, share, brain, mode="request", heat=lambda: 40.0, office=lambda h: False,
                     own_day=lambda d: {"asked": ["q one two three"], "shown": [], "remembered": []}, remember=lambda n: called.append(n) or "kept: " + n)
    assert called == []                                           # the pass itself never keeps anything
    return home, share, out


def keep(home, share, which, **kw):
    kept = []
    kw.setdefault("is_user", True)
    kw.setdefault("office_active", lambda: False)
    r = D.run("desk", {"action": "keep", "which": which}, home=home, share=share, remember=lambda n: kept.append(n) or "kept: " + n, **kw)
    return r, kept


def test_the_page_numbers_the_proposals(made):
    home, share, out = made
    page = Path(out["page"]).read_text()
    assert "1. Rent is quoted monthly (said twice)" in page and "3. The lease ends in June (from the lease note)" in page


def test_keep_1_and_3_writes_exactly_those_through_the_memory_road(made):
    home, share, out = made
    r, kept = keep(home, share, "1 and 3")
    assert kept == ["Rent is quoted monthly", "The lease ends in June"] and "kept 2" in r.lower()
    page = D.run("desk", {"action": "show"}, home=home, share=share, is_user=True)
    assert "1. Rent is quoted monthly (said twice) [kept]" in page and "3. The lease ends in June (from the lease note) [kept]" in page
    assert "2. Call the plumber Friday (a dated task) [kept]" not in page and "2. Call the plumber Friday (a dated task)" in page
    r2, kept2 = keep(home, share, "1")
    assert kept2 == [] and "already kept" in r2.lower()           # never twice


def test_all_and_none(made):
    home, share, out = made
    r, kept = keep(home, share, "none")
    assert kept == [] and "nothing" in r.lower()
    r, kept = keep(home, share, "all")
    assert len(kept) == 3
    r, kept = keep(home, share, "them all")
    assert kept == [] and "already kept" in r.lower()


def test_a_number_that_is_not_there_and_words_that_are_not_a_choice(made):
    home, share, out = made
    r, kept = keep(home, share, "7")
    assert kept == [] and "no memory 7" in r.lower()
    r, kept = keep(home, share, "banana")
    assert kept == [] and r.startswith("NOT DONE")


def test_a_guest_cannot_and_office_with_a_document_refuses(made):
    home, share, out = made
    r, kept = keep(home, share, "all", is_user=False)
    assert kept == [] and r.startswith("NOT DONE")
    r, kept = keep(home, share, "all", office_active=lambda: True)
    assert kept == [] and "Office" in r


def test_nothing_proposed_is_said_plainly(tmp_path):
    home, share = tmp_path / "h", tmp_path / "s"
    home.mkdir()
    share.mkdir()
    r = D.run("desk", {"action": "keep", "which": "all"}, home=home, share=share, is_user=True, remember=lambda n: "kept", office_active=lambda: False)
    assert "no proposed memories" in r.lower()
