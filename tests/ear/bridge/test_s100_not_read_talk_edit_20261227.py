"""b31 12-27 (S100 mend 2, CRISSA_FILL_NOT_READ_SAID): THE PAPERS NOT READ BELONG TO THE DELIVERABLE'S RECORD AND SURVIVE A TALK EDIT.
Invented text only; a stand-in brain, no port. Fill (2 papers recorded as not read) -> talk edit of one row -> review: the record still lists
them, the footnote is still on the sheet, and no CHECKED copy is made."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import test_law_quote_20261224 as LQ  # noqa: E402
import test_talk_refill_20261225 as TR  # noqa: E402
from test_talk_refill_20261225 import law, _clean, _talk, _latest  # noqa: E402,F401
from test_job_chain_20261216 import jc, _run  # noqa: E402,F401
from crissa_bridge import job_chain, not_read, review_call  # noqa: E402


@pytest.fixture(autouse=True)
def _no_bulk(monkeypatch):
    monkeypatch.setenv("CRISSA_FILL_BULK_TO_JOB", "0")


NR = [{"name": "09_paper.txt", "why": "limit"}, {"name": "10_paper.pdf", "why": "held"}]


def _inject(law):
    for p in (law / "outputs").glob("*.review.json"):
        r = json.loads(p.read_text())
        r["not_read"] = NR
        p.write_text(json.dumps(r))


def _sheet_text(f):
    z = zipfile.ZipFile(f)
    return " ".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))


def test_a_talk_edit_keeps_the_papers_not_read_the_footnote_and_the_draft_stays_a_draft(law, monkeypatch):
    _clean(law, monkeypatch)
    _inject(law)
    checked_before = sorted(p.name for p in (law / "outputs").glob("*CHECKED*"))
    out = _talk({"finding_3": LQ.BAR["finding_3"].replace("twelve months", "eighteen months")})
    assert "Wrote" in out
    new = _latest(law)
    assert [x["name"] for x in new["not_read"]] == ["09_paper.txt", "10_paper.pdf"]
    f = next(p for p in (law / "outputs").glob("*.xlsx") if p.name.startswith("talk-fill"))
    assert "Not read" in _sheet_text(f) and "09_paper.txt" in _sheet_text(f) and "10_paper.pdf" in _sheet_text(f) and "held back" in _sheet_text(f)
    res = review_call.run("review_deliverable", {"deliverable": f.name})
    assert "NOT READ" in res
    assert sorted(p.name for p in (law / "outputs").glob("*CHECKED*")) == checked_before      # no new CHECKED copy of the edited list


def test_the_switch_off_the_edit_does_not_carry_it(law, monkeypatch):
    monkeypatch.setenv(not_read.ENV, "0")
    _clean(law, monkeypatch)
    _inject(law)
    _talk({"finding_3": LQ.BAR["finding_3"].replace("twelve months", "eighteen months")})
    assert "not_read" not in _latest(law)
