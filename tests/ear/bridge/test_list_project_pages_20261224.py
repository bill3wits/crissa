"""b31 12-24: A PROJECT'S OWN PAGES ARE MARKED IN list_documents (CRISSA_LIST_PROJECT_PAGES, default 1; 0 = the list as before).

The finding (projects-current Q4, there since build 30): the brain builds a job's document list from what list_documents prints,
and a project folder's PLAN.md / README.md were printed like any deal document, so they could be handed to the helpers as sources.
The road that builds the list in code (job_chain.folder_docs) already leaves them out. Now the listing says what they are: the
two pages a project folder holds of its own, directly in <documents>/Projects/<name>/, get a mark on their line and are named apart
in the 'Also in this folder' line. A README.md or PLAN.md anywhere else is a document like any other. A folder with neither page
lists byte for byte as before.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "modules" / "ear") not in sys.path:
    sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import job_chain, local_docs  # noqa: E402

MARK = "the project's own"


@pytest.fixture
def docs(tmp_path, monkeypatch):
    home = tmp_path / "crissa-home"
    monkeypatch.setattr(local_docs, "HOME", home)
    for k in ("CRISSA_DOCS_ROOTS", "CRISSA_TEMPLATE_OUT_DIR", "CRISSA_LIST_PROJECT_PAGES", "CRISSA_FILE_SKILL"):
        monkeypatch.delenv(k, raising=False)
    d = local_docs.default_docs_dir()
    p = d / "Projects" / "Pacific Palms"
    p.mkdir(parents=True)
    (p / "01_offering_memo.txt").write_text("The asking price is $4,500,000.\n")
    (p / "02_rent_roll.csv").write_text("unit,rent\n1,1200\n")
    (p / "template_ic_memo.md").write_text("Price: {{price}}\n")
    saved = dict(local_docs._ASKER)
    local_docs.note_asker("bau", True)
    yield d, p
    local_docs._ASKER.update(saved)


def _lines(out: str) -> dict:
    return {ln.split(" | ")[0][2:]: ln for ln in out.splitlines() if ln.startswith("- ")}


def test_a_project_with_no_page_of_its_own_lists_byte_for_byte_as_before(docs, monkeypatch):
    d, p = docs
    on = local_docs.run("list_documents", {"folder": "documents"})
    q = local_docs.run("list_documents", {"folder": "documents", "query": "rent roll"})
    monkeypatch.setenv("CRISSA_LIST_PROJECT_PAGES", "0")
    assert local_docs.run("list_documents", {"folder": "documents"}) == on and MARK not in on
    assert local_docs.run("list_documents", {"folder": "documents", "query": "rent roll"}) == q and MARK not in q


def test_the_plan_and_the_readme_of_a_project_are_marked_and_its_documents_are_not(docs):
    d, p = docs
    (p / "PLAN.md").write_text("# Plan\n1. read the memo\n")
    (p / "README.md").write_text("# Pacific Palms\n")
    rows = _lines(local_docs.run("list_documents", {"folder": "documents"}))
    assert len(rows) == 5
    plan, readme = rows["Projects/Pacific Palms/PLAN.md"], rows["Projects/Pacific Palms/README.md"]
    assert MARK in plan and "plan" in plan.split(MARK, 1)[1] and "not a source document" in plan
    assert MARK in readme and "readme" in readme.split(MARK, 1)[1] and "not a source document" in readme
    for name in ("01_offering_memo.txt", "02_rent_roll.csv", "template_ic_memo.md"):
        assert MARK not in rows["Projects/Pacific Palms/" + name]
    assert plan.split(" | ")[3] == str(p / "PLAN.md")                  # the line keeps its four parts; the mark is a fifth


def test_the_also_in_this_folder_line_names_the_pages_apart(docs):
    d, p = docs
    (p / "PLAN.md").write_text("# Plan\n")
    (p / "README.md").write_text("# Pacific Palms\n")
    out = local_docs.run("list_documents", {"folder": "documents", "query": "rent roll"})
    also = [ln for ln in out.splitlines() if ln.startswith("Also in this folder")]
    assert len(also) == 1 and "01_offering_memo.txt" in also[0] and "template_ic_memo.md" in also[0]
    assert "PLAN.md" not in also[0] and "README.md" not in also[0]
    own = [ln for ln in out.splitlines() if MARK in ln]
    assert len(own) == 1 and "PLAN.md" in own[0] and "README.md" in own[0] and "Projects/Pacific Palms" in own[0]


def test_a_readme_or_a_plan_anywhere_else_is_a_document_like_any_other(docs):
    d, p = docs
    (d / "README.md").write_text("about this folder\n")                # the documents folder's own
    (d / "Projects" / "PLAN.md").write_text("not in a project\n")       # beside the projects, not in one
    (p / "sources").mkdir()
    (p / "sources" / "PLAN.md").write_text("the seller's site plan\n")  # a deal document that happens to be called so
    other = d / "Deals" / "Oak Plaza"
    other.mkdir(parents=True)
    (other / "README.md").write_text("a folder that is not a project\n")
    out = local_docs.run("list_documents", {"folder": "documents"})
    assert MARK not in out, out


def test_the_kill_switch_is_the_list_as_before(docs, monkeypatch):
    d, p = docs
    (p / "PLAN.md").write_text("# Plan\n")
    monkeypatch.setenv("CRISSA_LIST_PROJECT_PAGES", "0")
    out = local_docs.run("list_documents", {"folder": "documents"})
    assert MARK not in out and "Projects/Pacific Palms/PLAN.md" in out
    q = local_docs.run("list_documents", {"folder": "documents", "query": "rent roll"})
    also = [ln for ln in q.splitlines() if ln.startswith("Also in this folder")]
    assert len(also) == 1 and "PLAN.md" in also[0]


def test_the_road_that_builds_the_list_in_code_still_leaves_them_out(docs):
    d, p = docs
    (p / "PLAN.md").write_text("# Plan\n")
    (p / "README.md").write_text("# Pacific Palms\n")
    names = sorted(q.name for q in job_chain.folder_docs(p / "template_ic_memo.md"))
    assert names == ["01_offering_memo.txt", "02_rent_roll.csv"]


def test_a_guest_is_still_refused(docs):
    d, p = docs
    (p / "PLAN.md").write_text("# Plan\n")
    local_docs.note_asker("guest", False)
    out = local_docs.run("list_documents", {"folder": "documents"})
    assert "only for the person who is identified" in out and "PLAN.md" not in out
