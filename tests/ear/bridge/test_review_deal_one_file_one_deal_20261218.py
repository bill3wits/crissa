"""Checker item 2 (12-18): the in-turn check and the background check must see the SAME sources. Cause found on the rehearsal's own
runs: a read made by the absolute path (as list_documents prints it) and a read of the same file by its relative path got two
different 'deals', so the ledger dropped the earlier reads and every calculation made before the switch (loan, DSCR, 22 of 24),
and a project folder (documents/Projects/<name>) was keyed 'Projects', shared by all projects. No network, no brain."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import local_docs, review_call, review_ledger  # noqa: E402


@pytest.fixture()
def box(tmp_path, monkeypatch):
    h = tmp_path / "home"
    for n in ("Pacific Palms", "Harbor Point"):
        (h / "documents" / "Projects" / n).mkdir(parents=True)
        (h / "documents" / "Projects" / n / "om.txt").write_text("Purchase Price: 9,600,000\n", encoding="utf-8")
    monkeypatch.setattr(local_docs, "HOME", h)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.setattr(local_docs, "_allowed_roots", lambda env=None: [h / "documents"])
    review_ledger.clear()
    yield h
    review_ledger.clear()


def test_two_projects_are_two_deals(box):
    k = review_ledger.deal_key
    a = k(str(box / "documents/Projects/Pacific Palms/om.txt"))
    b = k(str(box / "documents/Projects/Harbor Point/om.txt"))
    assert a != b and a.endswith("Projects/Pacific Palms")


def test_absolute_and_relative_read_of_one_file_are_one_deal(box):
    review_ledger.note_read({"path": str(box / "documents/Projects/Pacific Palms/om.txt")})
    review_ledger.note_calc({"action": "mortgage", "principal": 1}, "Annual Debt Service: $461,049.04")
    review_ledger.note_read({"path": "Projects/Pacific Palms/om.txt", "sheet": "x"})
    snap = review_ledger.snapshot()
    assert len(snap["reads"]) == 2, snap
    assert len(snap["calcs"]) == 1, "a calculation made between the two reads was dropped"
    assert len(snap["deals"]) == 1


def test_a_different_project_still_leaves_the_first_behind(box):
    review_ledger.note_read({"path": str(box / "documents/Projects/Pacific Palms/om.txt")})
    review_ledger.note_read({"path": "Projects/Harbor Point/om.txt"})
    snap = review_ledger.snapshot()
    assert len(snap["reads"]) == 1 and snap["deal"].endswith("Projects/Harbor Point")


def test_the_background_check_sees_what_the_turn_check_sees(box):
    rec = {"made_at": 1.0, "deals": [review_ledger.deal_key(str(box / "documents/Projects/Pacific Palms/om.txt"))],
           "reads": [], "calcs": []}
    review_ledger.note_read({"path": "Projects/Pacific Palms/om.txt"})
    review_ledger.note_read({"path": str(box / "documents/Projects/Pacific Palms/om.txt")})
    assert len(review_call.merge_since_fill(rec)["reads"]) == 2
