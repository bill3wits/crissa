"""Item 4 (12-18 review): 'her own output' is decided by PROVENANCE (a record she wrote), never by the file NAME.
A seller's 'Offer-DRAFT.txt' is evidence; a file with her record beside it, or in the file skill's written-ledger, is not."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import file_skill_call, local_docs, review_call  # noqa: E402


@pytest.fixture()
def box(tmp_path, monkeypatch):
    h = tmp_path / "home"
    (h / "documents").mkdir(parents=True)
    monkeypatch.setattr(local_docs, "HOME", h)
    monkeypatch.setattr(file_skill_call, "HOME", h)
    monkeypatch.setenv("CRISSA_LOCAL_DOCS", "1")
    monkeypatch.delenv("CRISSA_TEMPLATE_OUT_DIR", raising=False)
    return h


def _units(box, name):
    reads = [{"path": str(box / "documents" / name)}]
    return review_call.source_units(reads, roots=[box / "documents"])


def test_a_sellers_draft_named_file_is_a_source(box):
    (box / "documents" / "Offer-DRAFT.txt").write_text("Purchase Price: 9,600,000\n", encoding="utf-8")
    units, notes = _units(box, "Offer-DRAFT.txt")
    assert units and not any("own output" in n for n in notes), notes


def test_a_file_with_her_record_beside_it_is_not_a_source(box):
    p = box / "documents" / "mine-DRAFT.txt"
    p.write_text("Purchase Price: 9,600,000\n", encoding="utf-8")
    review_call.record_path(p).write_text(json.dumps({"status": "DRAFT"}), encoding="utf-8")
    units, notes = _units(box, "mine-DRAFT.txt")
    assert not units and any("own output" in n for n in notes)


def test_a_file_the_file_skill_wrote_is_not_a_source_whatever_its_name(box):
    p = box / "documents" / "notes.txt"
    p.write_text("Purchase Price: 9,600,000\n", encoding="utf-8")
    file_skill_call._ledger_add(p, p.stat().st_size)
    units, notes = _units(box, "notes.txt")
    assert not units and any("own output" in n for n in notes)


def test_a_stamped_name_alone_proves_nothing(box):
    (box / "documents" / "Lender-CHECKED.txt").write_text("Loan Amount: 6,000,000\n", encoding="utf-8")
    units, _n = _units(box, "Lender-CHECKED.txt")
    assert units
