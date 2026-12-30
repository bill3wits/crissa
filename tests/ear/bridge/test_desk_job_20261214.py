"""(round 2 D) A tray sub-folder holding a template (a file with {{placeholders}}) plus source documents is run through the SAME fill and review-loop code the
document job uses; the result lands in Desk/Drafts stamped DRAFT and the morning page names it with the judge's verdict line. Less than a full set = a brief
that says what is missing. No new filling path: the fill is template_fill.run, the check is review_call.run."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import desk_round as D  # noqa: E402
from crissa_bridge import review_call, review_ledger, review_stamp, template_fill  # noqa: E402

COOL = lambda: 50.0          # noqa: E731
NO = lambda h: False         # noqa: E731


class Brain:
    def __init__(self, values):
        self.values = values
        self.job_calls = 0

    def __call__(self, msgs):
        if msgs[0]["content"] == D.JOB_SYSTEM:
            self.job_calls += 1
            return json.dumps(self.values)
        if msgs[0]["content"] == D.DAY_SYSTEM:
            return "DAY: fine.\nMEMORIES: NONE"
        return "BRIEF: a note.\nNEXT: NONE"


@pytest.fixture
def world(tmp_path, monkeypatch):
    home, share = tmp_path / "home", tmp_path / "share"
    home.mkdir()
    share.mkdir()
    for k, v in (("CRISSA_DESK", "1"), ("CRISSA_TEMPLATE_TOOL", "1"), ("CRISSA_REVIEW_LOOP", "1")):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("CRISSA_REVIEW_SUB", raising=False)
    D.ensure_desk(share)
    review_ledger.clear()
    # the asker state of this process is put back by the test (the pass sets it for its own run only)
    saved = [dict(m._ASKER) for m in (template_fill, review_call)]
    yield home, share
    for m, s in zip((template_fill, review_call), saved):
        m._ASKER.update(s)


def deal(share, name="Oak Plaza", template=True, source=True):
    d = D.tray(share) / name
    d.mkdir()
    if template:
        (d / "packet-template.md").write_text("Deal: {{deal_name}}\nPrice: {{price}}\n")
    if source:
        (d / "offering-memo.txt").write_text("Deal name: Oak Plaza. The asking price is $4,500,000.\n")
    return d


def run(world, brain, **kw):
    home, share = world
    return D.run_pass(home, share, brain, mode="request", heat=COOL, office=NO, own_day=lambda d: {"asked": [], "shown": [], "remembered": []}, **kw)


def test_a_full_set_runs_the_same_fill_and_review_code_and_lands_a_draft_in_drafts(world, monkeypatch):
    home, share = world
    deal(share)
    seen = []
    real_fill, real_review = template_fill.run, review_call.run
    monkeypatch.setattr(template_fill, "run", lambda *a, **k: seen.append("fill") or real_fill(*a, **k))
    monkeypatch.setattr(review_call, "run", lambda *a, **k: seen.append("review") or real_review(*a, **k))
    out = run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}))
    assert seen.count("fill") >= 2 and "review" in seen              # inspect + write, then the check: the job's own code
    drafts = sorted(p.name for p in (D.tray(share) / "Drafts").iterdir())
    filled = [n for n in drafts if n.endswith(".md") and review_stamp.tag_of(n) == "DRAFT"]
    assert filled and any(n.endswith(".review.json") or ".review" in n for n in drafts)
    assert "Oak Plaza" in (D.tray(share) / "Drafts" / filled[0]).read_text() and "DRAFT" in (D.tray(share) / "Drafts" / filled[0]).read_text()
    page = Path(out["page"]).read_text()
    assert "## Deliverables" in page and filled[0] in page and "REVIEW PASSED" in page
    assert out["drafts"] >= 1 and out["forms"] == 1


def test_a_failed_check_is_named_and_the_file_stays_a_draft(world):
    home, share = world
    deal(share)
    out = run(world, Brain({"deal_name": "Oak Plaza", "price": "$5,100,000"}))     # a figure that is in no source
    page = Path(out["page"]).read_text()
    assert "REVIEW FAILED" in page and "5,100,000" in page
    names = [p.name for p in (D.tray(share) / "Drafts").iterdir()]
    assert not any(review_stamp.tag_of(n) == "CHECKED" for n in names) and any(review_stamp.tag_of(n) == "DRAFT" for n in names)


def test_the_job_folder_is_worked_once_and_its_files_are_ledgered(world):
    home, share = world
    d = deal(share)
    run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}))
    rows = D.ledger_rows(share)
    assert {Path(r["path"]).name for r in rows} == {"packet-template.md", "offering-memo.txt"} and all(r["status"] == "worked" for r in rows)
    b = Brain({"deal_name": "x", "price": "y"})
    out = run(world, b)
    assert b.job_calls == 0 and out["read"] == 0                        # nothing new: nothing worked again


def test_a_template_with_no_sources_is_a_brief_that_says_what_is_missing(world):
    home, share = world
    deal(share, source=False)
    b = Brain({})
    out = run(world, b)
    page = Path(out["page"]).read_text()
    assert b.job_calls == 0 and "no source documents" in page and "packet-template.md" in page
    assert not list((D.tray(share) / "Drafts").glob("*"))              # nothing was filled


def test_sources_without_a_template_are_ordinary_items(world):
    home, share = world
    deal(share, template=False)
    b = Brain({})
    out = run(world, b)
    assert b.job_calls == 0 and out["read"] == 1


def test_the_job_is_off_when_the_document_tool_or_review_loop_is_off(world, monkeypatch):
    home, share = world
    deal(share)
    monkeypatch.setenv("CRISSA_TEMPLATE_TOOL", "0")
    b = Brain({"deal_name": "a", "price": "b"})
    out = run(world, b)
    page = Path(out["page"]).read_text()
    assert b.job_calls == 0 and "document tool is off" in page and not list((D.tray(share) / "Drafts").glob("*"))


def test_stop_the_desk_is_honoured_between_job_folders(world):
    home, share = world
    deal(share, "A deal")
    deal(share, "B deal")

    class Stopper(Brain):
        def __call__(self, msgs):
            r = super().__call__(msgs)
            if msgs[0]["content"] == D.JOB_SYSTEM:
                D.run("desk", {"action": "stop"}, home=home, share=share, is_user=True)
            return r
    b = Stopper({"deal_name": "Oak Plaza", "price": "$4,500,000"})
    out = run(world, b)
    assert b.job_calls == 1 and out["left"] == 2 and "stop" in out["why"]
    assert len(D.pending(share)) == 2                                    # the second folder waits for next time


def test_the_asker_is_the_user_only_for_the_run_and_is_put_back(world):
    home, share = world
    deal(share)
    template_fill.note_asker("guest", False)
    review_call.note_asker("guest", False)
    run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}))
    assert template_fill._ASKER == {"level": "guest", "voice": False} and review_call._ASKER == {"level": "guest", "voice": False}


def test_each_leaf_asks_the_one_gate_and_a_refusal_makes_no_file(world, monkeypatch):
    home, share = world
    deal(share)
    from crissa_bridge import tool_gate_call
    asked = []
    monkeypatch.setattr(tool_gate_call, "decide_call", lambda name, args, who="user": asked.append((name, who)) or ("NOT DONE: gate says no" if name == "fill_template" else None))
    out = run(world, Brain({"deal_name": "Oak Plaza", "price": "$4,500,000"}))
    assert ("read_document", "user") in asked and ("fill_template", "user") in asked and "review_deliverable" not in [n for n, _w in asked]
    assert not [p for p in (D.tray(share) / "Drafts").glob("*") if p.is_file()] and "gate says no" in Path(out["page"]).read_text()
