"""b31 12-25, S11 chat-refill. Cause: with no deal declared (a fill made in a talk turn, not through a job), the ledger takes the
deal of the LATEST read. In a talk turn the brain's last reads are of its own earlier output (the list's .review.json and the
earlier .xlsx), whose deal is the outputs folder; the reads of the documents (another deal) are then dropped from the snapshot, so
the fill's record holds only reads of its own outputs and every cell is NOT TRACED (r39B1-lease-1 v3 / v5 / v6).
Cure (CRISSA_LEDGER_DEAL_FROM_SOURCES, ships 0: turned on 25 Dec after r41 and back off the same morning after r42, see the why line): a read of a file in the outputs folder never picks the undeclared deal.
"""
from __future__ import annotations

import os

import pytest

from modules.ear.crissa_bridge import review_ledger as L

SW = "CRISSA_LEDGER_DEAL_FROM_SOURCES"


@pytest.fixture()
def rig(tmp_path, monkeypatch):
    out = tmp_path / "home" / "outputs"
    out.mkdir(parents=True)
    docs = tmp_path / "home" / "documents" / "Projects" / "Lantern Wharf"
    docs.mkdir(parents=True)
    (out / "list-DRAFT.review.json").write_text("{}")
    (out / "list-v2-DRAFT.xlsx").write_text("x")
    (docs / "lease.docx").write_text("x")
    monkeypatch.setenv("CRISSA_TEMPLATE_OUT_DIR", str(out))
    L.clear()
    L.clear_declared()
    yield {"out": out, "lease": docs / "lease.docx", "deal": str(docs)}
    L.clear()


def _talk_turn_reads(rig):
    L.note_read({"path": str(rig["lease"])}, "text")                       # the job's own read, earlier
    L.note_read({"path": str(rig["out"] / "list-DRAFT.review.json")}, "text")   # the talk turn re-reads its own output
    L.note_read({"path": str(rig["out"] / "list-v2-DRAFT.xlsx")}, "text")


def test_red_first_default_off_keeps_the_latest_read_rule(rig, monkeypatch):
    monkeypatch.delenv(SW, raising=False)
    _talk_turn_reads(rig)
    s = L.snapshot()
    assert s["deal"] != rig["deal"]                      # as before: the outputs folder
    assert not any(r["path"].endswith("lease.docx") for r in s["reads"])


def test_switch_on_the_documents_stay_the_deal(rig, monkeypatch):
    monkeypatch.setenv(SW, "1")
    _talk_turn_reads(rig)
    s = L.snapshot()
    assert s["deal"] == rig["deal"] and s["deals"] == [rig["deal"]]
    assert [r["path"] for r in s["reads"]] == [str(rig["lease"])]       # only text a reader really returned


def test_switch_on_calcs_after_the_output_reads_survive(rig, monkeypatch):
    monkeypatch.setenv(SW, "1")
    L.note_read({"path": str(rig["lease"])}, "text")
    L.note_read({"path": str(rig["out"] / "list-DRAFT.review.json")}, "text")
    L.note_calc({"action": "date_between", "start_date": "2026-01-01", "end_date": "2026-02-01"}, "31 days")
    assert len(L.snapshot()["calcs"]) == 1


def test_switch_on_only_output_reads_fall_back_to_the_latest(rig, monkeypatch):
    monkeypatch.setenv(SW, "1")
    L.note_read({"path": str(rig["out"] / "list-DRAFT.review.json")}, "text")
    s = L.snapshot()
    assert len(s["reads"]) == 1 and s["deal"].endswith("outputs")


def test_switch_on_declared_deal_is_untouched(rig, monkeypatch):
    monkeypatch.setenv(SW, "1")
    _talk_turn_reads(rig)
    L.declare_deals([rig["deal"]])
    assert L.snapshot()["deals"] == [rig["deal"]]


def test_switch_off_event_has_no_new_key(rig, monkeypatch):
    monkeypatch.delenv(SW, raising=False)
    monkeypatch.setenv("CRISSA_CALC_ONE_ROAD_CHECKS", "0")   # b31 S116: at report / 1 a read keeps its figures in memory for the calculator only
    L.note_read({"path": str(rig["lease"])}, "text")
    assert set(L.EVENTS[0]) == {"kind", "ts", "path", "sheet", "page_start", "page_end", "part", "deal"}


def test_shipped_value_is_0_with_a_why_line():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    d = json.loads((root / "config" / "crissa-wall-defaults.json").read_text())
    assert d["env"][SW] == "0" and d["why"][SW]
