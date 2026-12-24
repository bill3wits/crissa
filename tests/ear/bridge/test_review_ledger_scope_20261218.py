"""Item L (12-18 review): the review ledger keeps reads for 2 hours ACROSS deals. It is scoped to the current deal folder: a figure
read from another deal can never trace for this deliverable, and a calculation made before the switch is not carried over."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import review_call, review_ledger  # noqa: E402


def setup_function(_f):
    review_ledger.clear()


def test_deal_key_is_the_folder_under_the_documents_root():
    k = review_ledger.deal_key
    assert k("/h/documents/Harbor/rent roll/a.xlsx") == k("/h/documents/Harbor/t12.pdf") == "/h/documents/Harbor"
    assert k("/h/documents/Oak/x.pdf") != k("/h/documents/Harbor/x.pdf")
    assert k("/h/documents/a.xlsx") == k("/h/documents/b.xlsx") == "/h/documents"
    assert k("/elsewhere/deal1/a.txt") == "/elsewhere/deal1"


def test_a_second_deal_leaves_the_first_deals_reads_and_calcs_behind():
    review_ledger.note_read({"path": "/h/documents/Harbor/om.pdf"})
    review_ledger.note_calc({"action": "cap_rate", "noi": 1}, "cap rate 6.5%")
    review_ledger.note_read({"path": "/h/documents/Oak/om.pdf"})
    review_ledger.note_calc({"action": "mortgage", "principal": 2}, "pmt 3")
    snap = review_ledger.snapshot()
    assert [r["path"] for r in snap["reads"]] == ["/h/documents/Oak/om.pdf"]
    assert [c["args"]["action"] for c in snap["calcs"]] == ["mortgage"] and snap["deal"] == "/h/documents/Oak"


def test_back_to_the_first_deal_keeps_its_own_earlier_reads():
    review_ledger.note_read({"path": "/h/documents/Harbor/om.pdf"})
    review_ledger.note_read({"path": "/h/documents/Oak/om.pdf"})
    review_ledger.note_read({"path": "/h/documents/Harbor/t12.pdf"})
    assert sorted(r["path"] for r in review_ledger.snapshot()["reads"]) == ["/h/documents/Harbor/om.pdf", "/h/documents/Harbor/t12.pdf"]


def test_a_draft_does_not_take_up_reads_of_another_deal_made_after_it():
    rec = {"made_at": 1.0, "deal": "/h/documents/Harbor", "reads": [], "calcs": []}
    review_ledger.note_read({"path": "/h/documents/Oak/om.pdf"})
    out = review_call.merge_since_fill(rec)
    assert out["reads"] == []
    rec2 = dict(rec, deal="/h/documents/Oak")
    assert len(review_call.merge_since_fill(rec2)["reads"]) == 1


def test_a_declared_set_of_deals_keeps_both_and_never_a_third():
    review_ledger.note_read({"path": "/h/documents/A/om.pdf"})
    review_ledger.note_read({"path": "/h/documents/C/om.pdf"})
    review_ledger.note_read({"path": "/h/documents/B/om.pdf"})
    review_ledger.declare_deals(["/h/documents/A", "/h/documents/B"])
    try:
        snap = review_ledger.snapshot()
    finally:
        review_ledger.clear_declared()
    assert sorted(r["path"] for r in snap["reads"]) == ["/h/documents/A/om.pdf", "/h/documents/B/om.pdf"]
    assert snap["deals"] == ["/h/documents/A", "/h/documents/B"]


def test_a_compare_memo_does_not_trace_a_figure_only_deal_c_holds():
    from crissa_bridge import review_call as RC
    rec = {"made_at": 1.0, "deals": ["/h/documents/A", "/h/documents/B"], "reads": [], "calcs": []}
    review_ledger.note_read({"path": "/h/documents/C/om.pdf"})
    review_ledger.note_read({"path": "/h/documents/B/om.pdf"})
    paths = [r["path"] for r in RC.merge_since_fill(rec)["reads"]]
    assert paths == ["/h/documents/B/om.pdf"]
