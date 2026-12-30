"""b31 12-27 (S100 mend 3, CRISSA_FILL_NOT_READ_SAID): THE DESK'S TRAY JOB WRITES THE SAME not_read RECORD.
A tray folder's source cut at 7,000 characters is read in part; a source the kit could not read is named; the draft carries the footnote and the
review does not stamp CHECKED. Invented text only; a stand-in brain."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_desk_job_20261214 import world, deal, run, Brain  # noqa: E402,F401
from crissa_bridge import desk_round as D, not_read, template_fill  # noqa: E402


def _drafts(share):
    return sorted((D.tray(share) / "Drafts").iterdir())


def test_a_cut_text_and_an_unreadable_source_are_recorded_footnoted_and_never_checked(world, monkeypatch):
    home, share = world
    d = deal(share)
    (d / "long-memo.txt").write_text("Deal name: Oak Plaza.\n" + ("A long paragraph of the memo that goes on and on. " * 300))
    (d / "broken.docx").write_bytes(b"not a zip")
    real_gated = D._gated
    monkeypatch.setattr(D, "_gated", lambda name, a: "broken.docx could not be read: unsupported file" if str(a.get("path", "")).endswith("broken.docx") else real_gated(name, a))
    out = run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}))
    recs = [json.loads(p.read_text()) for p in _drafts(share) if p.name.endswith(".review.json")]
    assert recs and recs[0].get("not_read"), (recs, open(out["page"]).read()[:1500], [p.name for p in _drafts(share)])
    got = {x["name"]: x["why"] for x in recs[0]["not_read"]}
    assert got.get("long-memo.txt") == "part" and "broken.docx" in got
    body = next(p for p in _drafts(share) if p.suffix == ".md" and "CHECKED" not in p.name).read_text()
    assert "Not read" in body and "long-memo.txt" in body
    assert not [p for p in _drafts(share) if "CHECKED" in p.name]
    assert template_fill._NOT_READ["set"] is None


def test_all_sources_read_no_record(world):
    home, share = world
    deal(share)
    run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}))
    recs = [json.loads(p.read_text()) for p in _drafts(share) if p.name.endswith(".review.json")]
    assert recs and not recs[0].get("not_read")
