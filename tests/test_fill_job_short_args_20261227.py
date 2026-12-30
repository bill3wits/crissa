"""b31 12-27 (CRISSA_FILL_SHORT_CALL; S100 part C): A FILL / REVIEW JOB READS ALL ITS SOURCES BY CODE.

His live legal-demo try 12-27 10:35: the brain wrote the 42 values of the issue list by hand (a 4,096-token call that came back cut) where the
rehearsals' typed asks made the kit start the background job (job_chain.start_fill_job: every document beside the template, read by code).
Now the fill tool takes a SHORT call: template_path (and output_name; checklist, the file's name, for a review against it) and no values; the
kit gathers the sources beside the template by code and starts the same job. report = the call still gets today's answer and a row logs what the
job would have been; 1 = it starts the job (the tool's description also says so). A call WITH values is as before. No word matcher decides.
A tmp home, no network, no port: the queue's start is a stand-in."""
from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import board_call as BC  # noqa: E402
from crissa_bridge import display_call as DC, job_chain, job_queue, library as L, local_docs, projects as P, template_fill  # noqa: E402

_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
ENV = "CRISSA_FILL_SHORT_CALL"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    st = tmp_path / "state"
    for m in (L, BC, local_docs, template_fill, job_queue):
        monkeypatch.setattr(m, "HOME", st)
    for k in ("CRISSA_PROJECTS", "CRISSA_PROJECT_CURRENT", "CRISSA_TEMPLATE_OUT_DIR", "CRISSA_DOCS_ROOTS", "CRISSA_FILE_SKILL", ENV,
              "CRISSA_FILL_BULK_TO_JOB", "CRISSA_PRIVACY_MODE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv(local_docs.SWITCH_ENV, "1")
    monkeypatch.setenv(template_fill.SWITCH_ENV, "1")
    for m in (P, BC, local_docs, template_fill):
        m.note_asker("bau", True)
    yield st


def _xlsx(path: Path, rows: list):
    def cell(r, c, v):
        return '<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % ("ABCDEFGH"[c], r, v)
    body = "".join('<row r="%d">%s</row>' % (i, "".join(cell(i, j, v) for j, v in enumerate(r))) for i, r in enumerate(rows, 1))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook %s><sheets><sheet name="S" sheetId="1" r:id="rId1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets></workbook>' % _NS)
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet %s><sheetData>%s</sheetData></worksheet>' % (_NS, body))


def matter(home, n_docs=7, name="Lantern Wharf lease review"):
    d = home / "documents" / "Projects" / name
    d.mkdir(parents=True)
    for i in range(1, n_docs + 1):
        (d / ("%02d_paper_%d.txt" % (i, i))).write_text("Paper %d states a figure of %d.\n" % (i, i * 10))
    _xlsx(d / ("%02d_firm_checklist.xlsx" % (n_docs + 1)), [["#", "Item", "Standard"], ["1", "Term", "24 months"]])
    _xlsx(d / "template_issue_list.xlsx", [["Row", "Call"], ["Term", "{{term_call}}"], ["Notice", "{{notice_call}}"]])
    return d


class Queue:
    def __init__(self, monkeypatch):
        self.jobs = []
        monkeypatch.setattr(job_queue, "on", lambda *a, **k: True)
        monkeypatch.setattr(job_queue, "run", self.run)

    def run(self, name, args):
        self.jobs.append(args)
        return "Started job-1 in the background."


@pytest.fixture()
def q(monkeypatch):
    return Queue(monkeypatch)


@pytest.fixture()
def rows(monkeypatch):
    out = []
    monkeypatch.setitem(DC._JWLOG, "fn", out.append)
    return out


def short(**kw):
    a = {"template_path": "Projects/Lantern Wharf lease review/template_issue_list.xlsx"}
    a.update(kw)
    return a


def docs_of(job):
    return [Path(j["document"]).name for j in job["args"]["jobs"]]


def test_mode_values():
    assert template_fill.short_call_mode({}) == "report"
    assert template_fill.short_call_mode({ENV: "1"}) == "1" and template_fill.short_call_mode({ENV: "0"}) == "0"


def test_mode_1_a_short_call_starts_the_job_with_every_source_beside_the_template(home, q, monkeypatch):
    matter(home)
    monkeypatch.setenv(ENV, "1")
    out = job_chain.short_to_job(short(output_name="issues"))
    assert out and "background job" in out and "nothing was written in this turn" in out and "Started job-1" in out
    assert len(q.jobs) == 1
    job = q.jobs[0]
    assert job["kind"] == "helpers" and job["args"]["template"].endswith("template_issue_list.xlsx") and job["args"]["output_name"] == "issues"
    assert docs_of(job) == ["01_paper_1.txt", "02_paper_2.txt", "03_paper_3.txt", "04_paper_4.txt", "05_paper_5.txt", "06_paper_6.txt",
                            "07_paper_7.txt", "08_firm_checklist.xlsx"]                           # the code gathered them: the brain named none
    assert "08_firm_checklist.xlsx" in out                                                          # the line says which documents it reads


def test_the_short_call_is_the_same_job_the_typed_road_starts(home, q, monkeypatch):
    d = matter(home)
    monkeypatch.setenv(ENV, "1")
    job_chain.start_fill_job(d / "template_issue_list.xlsx")
    typed = q.jobs[-1]
    job_chain.short_to_job(short())
    assert q.jobs[-1] == typed


def test_report_acts_as_today_and_logs_what_the_job_would_be(home, q, rows):
    matter(home)
    assert job_chain.short_to_job(short()) is None and not q.jobs                                   # the shipped value: nothing starts
    r = [x for x in rows if x.get("event") == "fill_short_would"]
    assert r and r[0]["n_docs"] == 8 and "08_firm_checklist.xlsx" in r[0]["docs"] and r[0]["over_limit"] == 0


def test_mode_0_logs_nothing_and_starts_nothing(home, q, rows, monkeypatch):
    matter(home)
    monkeypatch.setenv(ENV, "0")
    assert job_chain.short_to_job(short()) is None and not q.jobs and not rows


def test_a_call_with_values_is_as_before(home, q, monkeypatch):
    matter(home)
    monkeypatch.setenv(ENV, "1")
    assert job_chain.short_to_job(short(values={"term_call": "meets"})) is None
    assert job_chain.short_to_job(short(inspect_only=True)) is None
    assert not q.jobs


def test_the_checklist_is_read_even_past_the_eight_document_limit(home, q, rows, monkeypatch):
    matter(home, n_docs=14)                                                                         # 14 papers + the checklist as file 15
    monkeypatch.setenv(ENV, "1")
    out = job_chain.short_to_job(short(checklist="15_firm_checklist.xlsx"))
    got = docs_of(q.jobs[0])
    assert len(got) == 8 and got[0] == "15_firm_checklist.xlsx"                                     # first, so the limit never drops it
    over = [x for x in rows if x.get("event") == "fill_docs_over_limit"]
    assert over and over[0]["n_docs"] == 15 and len(over[0]["dropped"]) == 7
    assert "not read" in out.lower() and "15_firm_checklist.xlsx" in out                          # the brain is told which were left out


def test_without_a_checklist_over_the_limit_is_still_logged_and_said(home, q, rows, monkeypatch):
    matter(home, n_docs=14)
    monkeypatch.setenv(ENV, "1")
    out = job_chain.short_to_job(short())
    assert len(docs_of(q.jobs[0])) == 8 and "not read" in out.lower()
    assert any(x.get("event") == "fill_docs_over_limit" for x in rows)


def test_a_checklist_that_is_not_in_the_folder_is_a_plain_fact_and_no_job(home, q, monkeypatch):
    matter(home)
    monkeypatch.setenv(ENV, "1")
    out = job_chain.short_to_job(short(checklist="no_such_checklist.xlsx"))
    assert out and "no_such_checklist.xlsx" in out and "not started" in out.lower() and not q.jobs
    assert "08_firm_checklist.xlsx" in out                                                          # what the folder does hold


def test_no_documents_beside_the_template_falls_back_to_the_old_call(home, q, monkeypatch):
    d = home / "documents" / "Projects" / "Lonely"
    d.mkdir(parents=True)
    _xlsx(d / "template_x.xlsx", [["Row", "Call"], ["T", "{{a}}"]])
    monkeypatch.setenv(ENV, "1")
    assert job_chain.short_to_job({"template_path": "Projects/Lonely/template_x.xlsx"}) is None and not q.jobs


def test_the_display_road_hands_the_short_call_to_the_job_and_writes_nothing(home, q, monkeypatch):
    matter(home)
    monkeypatch.setenv(ENV, "1")
    real_run = template_fill.run

    def run_no_write(name, a, **k):
        if isinstance(a, dict) and a.get("inspect_only"):          # the places count (the same inspect bulk_to_job uses) writes nothing
            return real_run(name, a, **k)
        raise AssertionError("the tool wrote")
    monkeypatch.setattr(template_fill, "run", run_no_write)
    c = DC.Calls()
    c.fold([{"index": 0, "id": "f", "function": {"name": "fill_template", "arguments": json.dumps(short(output_name="issues"))}}])
    ran = DC.run(c, "http://127.0.0.1:1")
    assert "Started job-1" in ran[0]["result"] and len(q.jobs) == 1


def test_the_display_road_at_report_gives_today_s_answer(home, q, monkeypatch):
    matter(home)
    c = DC.Calls()
    c.fold([{"index": 0, "id": "f", "function": {"name": "fill_template", "arguments": json.dumps(short())}}])
    ran = DC.run(c, "http://127.0.0.1:1")
    assert "needs an output_name" in ran[0]["result"] and not q.jobs                           # today's answer to a call with no values


def test_the_tools_description_changes_only_at_1(monkeypatch, rows):
    old = template_fill.tools()[0]["function"]
    assert "checklist" not in old["parameters"]["properties"] and "with only template_path" not in old["description"]
    monkeypatch.setenv(ENV, "1")
    new = template_fill.tools()[0]["function"]
    assert new["description"].startswith(old["description"]) and "with only template_path" in new["description"]
    assert "checklist" in new["parameters"]["properties"] and new["parameters"]["required"] == ["template_path"]
    assert json.dumps(old) == json.dumps(template_fill.TOOL["function"])                           # the shared tool dict is never changed in place
    monkeypatch.setenv(ENV, "0")
    assert json.dumps(template_fill.tools()[0]["function"]) == json.dumps(old)


def test_report_logs_the_would_be_description_once(monkeypatch, rows):
    monkeypatch.setattr(template_fill, "_SHORT_SAID", {"v": False})
    template_fill.tools()
    template_fill.tools()
    r = [x for x in rows if x.get("event") == "fill_short_tool_text_would"]
    assert len(r) == 1 and "with only template_path" in r[0]["text"]


def test_shipped_value_is_report():
    cfg = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert cfg["env"][ENV] == "report" and ENV in cfg["why"]


def test_a_checklist_passed_as_the_template_starts_no_job(home, q, monkeypatch):
    """Mend 1 point 5: the places are counted by the SAME function bulk_to_job uses; a file with none is no template."""
    d = matter(home)
    monkeypatch.setenv(ENV, "1")
    r = job_chain.short_to_job({"template_path": "Projects/Lantern Wharf lease review/%02d_firm_checklist.xlsx" % 8})
    assert r and r.startswith("NOT STARTED") and "no places to fill" in r and not q.jobs
    assert job_chain.short_to_job({"template_path": "Projects/Lantern Wharf lease review/template_issue_list.xlsx"}) and len(q.jobs) == 1


def test_a_checklist_template_at_report_logs_would_and_starts_nothing(home, q, monkeypatch):
    matter(home)
    rows = []
    monkeypatch.setitem(DC._JWLOG, "fn", rows.append)
    monkeypatch.setenv(ENV, "report")
    assert job_chain.short_to_job({"template_path": "Projects/Lantern Wharf lease review/%02d_firm_checklist.xlsx" % 8}) is None
    assert any(r["event"] == "fill_short_no_places_would" for r in rows) and not q.jobs
