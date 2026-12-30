"""b31 12-24 (CRISSA_PROJECT_CURRENT): the CURRENT project. A spoken switch sets it, it is kept over a restart, the project verbs and the
document tools work inside it until the next switch, the User's turns carry one note about it, and a keep-current job brings PLAN.md and
a short state line up to date from the records (files made, jobs run, what is open) with no brain ask and no outside call.
A tmp home, no network, no port, no thread left running."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import board_call as BC  # noqa: E402
from crissa_bridge import job_chain, job_queue, library as L, local_docs, office_clean, projects as P, template_fill  # noqa: E402

try:
    from crissa_bridge import project_current as PC  # noqa: E402
except ImportError:                                   # red against the unchanged code: every test below fails by name
    PC = None


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    st = tmp_path / "state"
    for m in (L, BC, local_docs, template_fill, job_queue):
        monkeypatch.setattr(m, "HOME", st)
    for k in ("CRISSA_PROJECTS", "CRISSA_PROJECT_CURRENT", "CRISSA_PROJECT_CURRENT_NOTE", "CRISSA_PROJECT_KEEP_S", "CRISSA_BOARD",
              "CRISSA_PRIVACY_MODE", "CRISSA_TEMPLATE_OUT_DIR", "CRISSA_DOCS_ROOTS", "CRISSA_FILE_SKILL", "CRISSA_PROJECT_KEEP_NEW_PLAN"):
        monkeypatch.delenv(k, raising=False)
    P.note_asker("bau", True)
    BC.note_asker("bau", True)
    local_docs.note_asker("bau", True)
    BC.CHANGED["text"] = None
    P.OPENED["name"] = ""
    P.SHOWN.clear()
    assert PC is not None, "modules/ear/crissa_bridge/project_current.py is not there yet"
    PC.reset()
    yield st
    PC.reset()
    BC.CHANGED["text"] = None
    P.OPENED["name"] = ""


def run(**a):
    return P.run("project", a)


PIECES = [{"title": "Read the lease and the rent roll", "owner": "crissa"},
          {"title": "Pick the comparables", "owner": "user"},
          {"title": "Fill the analysis template", "owner": "crissa"}]


def staged(home, name, files):
    """A project folder as a person would drop it in: documents and templates only, no README, no PLAN."""
    d = home / "documents" / "Projects" / name
    d.mkdir(parents=True)
    for f, text in files.items():
        (d / f).write_text(text)
    return d


def two(home):
    a = staged(home, "Pacific Palms", {"01_offering_memo.txt": "The offering memo of Pacific Palms. SECRET-FIGURE 4,250,000.",
                                       "02_rent_roll.csv": "unit,rent\n1,900\n", "template_summary.md": "Name: {{deal_name}}\n"})
    b = staged(home, "Harborview MSA review", {"01_master_services_agreement.txt": "The agreement.", "02_rent_roll.csv": "x,y\n",
                                               "template_summary.md": "Matter: {{matter}}\n"})
    return a, b


def draft_record(home, d, template, output, *, reviews=0, flags=0, status="DRAFT"):
    out = home / "outputs"
    out.mkdir(parents=True, exist_ok=True)
    (out / output).write_text("filled")
    rec = {"template": template, "template_path": str((d / template).resolve()), "output": output, "status": status,
           "made_at": time.time(), "reviews": reviews, "last_flags": ["the loan rate 6.5 is not in the memo"] * flags,
           "fields": [{"name": "deal_name", "value": "SECRET-VALUE"}]}
    (out / (Path(output).stem + ".review.json")).write_text(json.dumps(rec))
    return rec


def job_record(seq, kind, args, state="done", finished=None, line="It says SECRET-LINE 4,250,000."):
    job = {"id": "job-%d" % seq, "seq": seq, "kind": kind, "title": "SECRET-TITLE", "args": args,
           "steps": [{"title": "s", "state": "done", "result": "SECRET-RESULT"}], "state": state, "created": time.time() - 60,
           "started": time.time() - 50, "finished": finished or (time.time() - 5 if state in ("done", "failed", "cancelled") else None),
           "limit_s": 1800.0, "waited_s": 0.0, "error": "", "line": line}
    job_queue._save(job)
    return job


FILL_ARGS = {"jobs": [{"document": "Projects/Pacific Palms/01_offering_memo.txt", "brief": "b"},
                      {"document": "Projects/Pacific Palms/02_rent_roll.csv", "brief": "b"}],
             "template": "Projects/Pacific Palms/template_summary.md"}


# ---------------------------------------------------------------- the switch

def test_switch_sets_the_current_project_and_it_is_kept(home):
    two(home)
    assert PC.name() == ""
    out = run(verb="switch", name="palms")
    assert "Pacific Palms" in out and "Now working in" in out
    assert PC.name() == "Pacific Palms" and PC.folder() == P.root() / "Pacific Palms"
    assert json.loads(PC.path().read_text())["name"] == "Pacific Palms"
    PC.reset()                                              # a restart: nothing in memory
    assert PC.name() == "Pacific Palms"
    out = run(verb="switch", name="Harborview")
    assert "Harborview MSA review" in out and "Pacific Palms" in out          # it says what it left
    assert PC.name() == "Harborview MSA review"
    assert "already" in run(verb="switch", name="harborview msa review")
    assert "no project like" in run(verb="switch", name="Nothing Like It").lower() and PC.name() == "Harborview MSA review"
    assert "needs" in run(verb="switch") and PC.name() == "Harborview MSA review"


def test_a_stranger_switches_nothing_and_gets_no_note(home):
    two(home)
    for level, voice in (("guest", True), ("bau", False), (None, False)):
        P.note_asker(level, voice)
        assert "identified" in run(verb="switch", name="Pacific Palms")
        assert "identified" in run(verb="current")
        assert "identified" in run(verb="leave")
    assert PC.name() == "" and not PC.path().exists()
    P.note_asker("bau", True)
    run(verb="switch", name="Pacific Palms")
    assert PC.note()
    P.note_asker("guest", True)
    assert PC.note() == ""                                   # the note rides the identified User's turns only


def test_current_and_leave(home):
    two(home)
    assert "No project is current" in run(verb="current")
    run(verb="switch", name="Pacific Palms")
    out = run(verb="current")
    assert "Pacific Palms" in out and "2 documents" in out and "1 template" in out
    assert "no project is current" in run(verb="leave").lower()
    assert PC.name() == "" and (P.root() / "Pacific Palms" / "01_offering_memo.txt").is_file()      # nothing is removed
    assert "No project" in run(verb="leave")


def test_open_makes_the_project_current(home):
    two(home)
    assert "Pacific Palms" in P.turn(P.parse("switch to the Pacific Palms project"))     # the plain ask (today: an open)
    assert PC.name() == "Pacific Palms"
    run(verb="open", name="Harborview")
    assert PC.name() == "Harborview MSA review"


def test_verbs_without_a_name_work_in_the_current_project(home):
    run(verb="new", name="Pacific Palms", goal="Fill the packet")
    run(verb="new", name="Harborview")
    assert "no project like" in run(verb="plan", pieces=PIECES).lower()        # no current project yet: as before
    run(verb="switch", name="Pacific Palms")
    assert "3 pieces" in run(verb="plan", pieces=PIECES)
    assert len(P.read_plan(P.root() / "Pacific Palms")[1]) == 3 and P.read_plan(P.root() / "Harborview")[1] == []
    assert "is done" in run(verb="step", piece="1", status="done")
    assert "Parked in \"Pacific Palms\"" in run(verb="park", note="ask about the roof")
    assert "Opened \"Pacific Palms\"" in run(verb="open")
    run(verb="plan", name="Harborview", pieces=PIECES[:1])                      # a NAMED project is worked on without a switch
    assert PC.name() == "Pacific Palms" and len(P.read_plan(P.root() / "Harborview")[1]) == 1


def test_list_marks_the_current_project(home):
    two(home)
    run(verb="switch", name="Pacific Palms")
    lines = run(verb="list").splitlines()
    assert any(ln.startswith("Pacific Palms:") and ln.endswith("(current)") for ln in lines)
    assert not any(ln.startswith("Harborview") and "(current)" in ln for ln in lines)


def test_a_current_project_whose_folder_went_away_is_said_plainly(home):
    a, _b = two(home)
    run(verb="switch", name="Pacific Palms")
    a.rename(home / "moved-away")
    assert PC.name() == "" and PC.folder() is None and PC.note() == ""
    out = run(verb="current")
    assert "Pacific Palms" in out and "not in Projects" in out
    assert "no project like" in run(verb="park", note="x").lower()
    (home / "moved-away").rename(a)                          # it came back: it is current again, nobody had to say so
    assert PC.name() == "Pacific Palms"


# ---------------------------------------------------------------- later asks work inside it

def test_a_bare_file_name_is_answered_with_its_path_in_the_current_project(home):
    a, b = two(home)
    got, why = local_docs.resolve_readable_file("02_rent_roll.csv")
    assert got is None and why == "File not found: 02_rent_roll.csv"                # no current project: as before
    run(verb="switch", name="Harborview")
    got, why = local_docs.resolve_readable_file("02_rent_roll.csv")
    assert got is None and why.endswith('In the current project the file\'s path is "Projects/Harborview MSA review/02_rent_roll.csv"')
    run(verb="switch", name="Pacific Palms")
    out = local_docs.run("read_document", {"path": "02_rent_roll.csv"})
    assert out.startswith("File not found") and '"Projects/Pacific Palms/02_rent_roll.csv"' in out
    # the path it names is read, and it still means the same file after the next switch (a read's record keeps the path it was given)
    assert "| 1 | 900 |" in local_docs.run("read_document", {"path": "Projects/Pacific Palms/02_rent_roll.csv"})
    run(verb="switch", name="Harborview")
    assert local_docs.resolve_readable_file("Projects/Pacific Palms/02_rent_roll.csv")[0] == (a / "02_rent_roll.csv").resolve()
    assert local_docs.resolve_readable_file("Projects/Harborview MSA review/02_rent_roll.csv")[0] == (b / "02_rent_roll.csv").resolve()
    # a name that leaves the project's folder gets no hint, and a file outside the documents folder is refused as before
    (home / "outside.txt").write_text("x")
    (home / "documents" / "loose.txt").write_text("x")
    assert local_docs.resolve_readable_file("../../loose_nothing.txt")[1] == "File not found: ../../loose_nothing.txt"
    got, why = local_docs.resolve_readable_file("../../../outside.txt")
    assert got is None and "current project" not in why
    assert "current project" not in local_docs.resolve_readable_file("nothing_like_it.csv")[1]
    assert "current project" not in local_docs.resolve_readable_file("02_rent_roll.csv", roots=[home / "documents"])[1]
    (b / ".hidden.txt").write_text("x")                                             # what the listing does not show is not named
    (b / ".env").write_text("x")
    for n in (".hidden.txt", ".env"):
        assert "current project" not in local_docs.resolve_readable_file(n)[1]
    local_docs.note_asker("guest", True)                                            # nor is anything named to a stranger
    assert local_docs.resolve_readable_file("02_rent_roll.csv")[1] == "File not found: 02_rent_roll.csv"


def test_a_loose_name_two_projects_share_means_the_current_project(home):
    two(home)
    assert job_chain.unique_file("summary template") is None                        # two answer it, none is current
    run(verb="switch", name="Harborview")
    assert job_chain.unique_file("summary template") == "Projects/Harborview MSA review/template_summary.md"
    run(verb="switch", name="Pacific Palms")
    assert job_chain.unique_file("summary template") == "Projects/Pacific Palms/template_summary.md"
    args = {"template": "summary template", "jobs": [{"document": "master services agreement"}]}
    job_chain._fix_names(args)                           # a job's list is written out in full when the job is filed ...
    assert args["template"] == "Projects/Pacific Palms/template_summary.md"
    assert args["jobs"][0]["document"] == "Projects/Harborview MSA review/01_master_services_agreement.txt"
    run(verb="switch", name="Harborview")                # ... so a switch while the job runs changes no file it opens
    assert local_docs.resolve_readable_file(args["template"])[0] == (home / "documents" / args["template"]).resolve()


def test_the_fill_ask_takes_the_current_projects_template_after_a_restart(home, monkeypatch):
    two(home)
    started = []
    monkeypatch.setattr(job_queue, "on", lambda *a, **k: True)
    monkeypatch.setattr(job_queue, "run", lambda name, args: started.append(args) or "Started job-1 in the background")
    assert P.turn(P.parse("fill the summary template")) is None                     # two projects hold one: not decided by code
    run(verb="switch", name="Harborview")
    P.OPENED["name"] = ""                                                           # a restart forgets what was opened; the pointer is kept
    PC.reset()
    say = P.turn(P.parse("fill the summary template"))
    assert say and "Harborview MSA review" in say
    assert started[0]["args"]["template"] == "Projects/Harborview MSA review/template_summary.md"


# ---------------------------------------------------------------- the note the brain reads

def test_the_note_names_the_project_its_folder_and_its_state(home):
    a, _b = two(home)
    assert PC.note() == ""                                   # no current project: nothing is added
    run(verb="switch", name="Pacific Palms")
    n = PC.note()
    assert '"Pacific Palms"' in n and "Projects/Pacific Palms" in n and "2 documents" in n and "1 template" in n
    assert "01_offering_memo.txt" in n and "template_summary.md" in n
    assert len(n) < 900 and "SECRET" not in n and not re.search(r"\b(her|she|hers)\b", n, re.I)
    for i in range(12):
        (a / ("extra_%02d.txt" % i)).write_text("x")
    PC.forget()
    n = PC.note()
    assert "14 documents" in n and "more" in n and len(n) < 900                # many files: a few names and a count


def test_the_note_switch_and_the_main_switch(home, monkeypatch):
    two(home)
    run(verb="switch", name="Pacific Palms")
    monkeypatch.setenv("CRISSA_PROJECT_CURRENT_NOTE", "0")
    assert PC.note() == "" and PC.name() == "Pacific Palms"                    # the note alone is off; the switch still works
    monkeypatch.delenv("CRISSA_PROJECT_CURRENT_NOTE")
    monkeypatch.setenv("CRISSA_PROJECT_CURRENT", "0")
    assert PC.on() is False and PC.note() == "" and PC.name() == ""
    assert "verb must be" in run(verb="switch", name="Pacific Palms")
    assert P.tools() == [P.TOOL]                                               # the tool's text is byte for byte the old one
    assert local_docs.resolve_readable_file("02_rent_roll.csv")[1] == "File not found: 02_rent_roll.csv"
    assert job_chain.unique_file("summary template") is None
    assert "no project like" in run(verb="park", note="x").lower()
    assert PC.refresh(P.root() / "Pacific Palms") is False and PC.keep_all() == 0 and PC.start() is None
    assert "(current)" not in run(verb="list")


def test_the_tool_text_with_the_switch_on(home):
    t = P.tools()[0]["function"]
    assert t["parameters"]["properties"]["verb"]["enum"] == list(P.VERBS) + ["switch", "current", "leave"]
    assert t["description"].startswith(P.TOOL["function"]["description"])      # the old text stays whole; one part is added
    assert "switch" in t["description"] and "current" in t["description"]
    assert "delete" not in json.dumps(t).lower().replace("nothing is ever deleted", "")
    assert P.TOOL["function"]["parameters"]["properties"]["verb"]["enum"] == list(P.VERBS)      # the old tool is not changed in place


def test_office_the_note_holds_counts_and_no_file_names(home, monkeypatch):
    two(home)
    run(verb="switch", name="Pacific Palms")
    monkeypatch.setattr(PC, "_office", lambda: True)
    PC.forget()
    n = PC.note()
    assert '"Pacific Palms"' in n and "2 documents" in n
    assert "01_offering_memo" not in n and "template_summary" not in n and "rent_roll" not in n


def test_office_mode_is_read_fail_closed(home, monkeypatch):
    from crissa_bridge import privacy_calls
    assert PC._office() is False                              # the Privacy row is off: Home
    monkeypatch.setenv("CRISSA_PRIVACY_MODE", "1")
    monkeypatch.setattr(privacy_calls, "_mod", lambda: None)
    assert PC._office() is True                               # on and not readable: as Office
    monkeypatch.setattr(privacy_calls, "_mod", lambda: type("M", (), {"mode": staticmethod(lambda h: "home")}))
    assert PC._office() is False
    monkeypatch.setattr(privacy_calls, "_mod", lambda: type("M", (), {"mode": staticmethod(lambda h: "office")}))
    assert PC._office() is True


def test_an_office_close_leaves_the_current_project_and_its_files(home):
    run(verb="new", name="Pacific Palms")
    run(verb="plan", name="Pacific Palms", pieces=PIECES)
    run(verb="switch", name="Pacific Palms")
    office_clean.clear_holders()
    assert PC.name() == "Pacific Palms" and len(P.read_plan(P.root() / "Pacific Palms")[1]) == 3


# ---------------------------------------------------------------- the keep-current job

def test_a_folder_with_no_work_in_it_is_left_as_it_is(home, monkeypatch):
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_NEW_PLAN", "1")
    a, _b = two(home)
    before = sorted(p.name for p in a.iterdir())
    assert PC.refresh(a) is False and PC.keep_all() == 0
    assert sorted(p.name for p in a.iterdir()) == before                       # no PLAN.md appears in a folder nothing was done in
    run(verb="new", name="Fresh")
    text = (P.root() / "Fresh" / "PLAN.md").read_text()
    assert PC.keep_all() == 0 and (P.root() / "Fresh" / "PLAN.md").read_text() == text and PC.KEPT not in text


def test_the_job_adds_no_file_to_a_folder_that_has_no_plan(home):
    a, _b = two(home)
    draft_record(home, a, "template_summary.md", "summary-DRAFT.md", reviews=1, flags=2)
    job_record(3, "helpers", FILL_ARGS)
    before = sorted(p.name for p in a.iterdir())
    PC.on_job("done", job_queue._load("job-3"))
    assert PC.refresh(a) is False and PC.keep_all() == 0
    assert sorted(p.name for p in a.iterdir()) == before                       # a dropped-in folder keeps the files it was given
    run(verb="switch", name="Pacific Palms")
    out = run(verb="current")                                                   # its state is still said, from the records
    assert "Files made: 1, 1 not checked" in out and "not checked yet: summary-DRAFT.md" in out
    assert "Files made: 1" in PC.note()
    run(verb="plan", pieces=PIECES)                                             # the day a plan is written there, the kept part comes with it
    text = (a / "PLAN.md").read_text()
    assert PC.KEPT in text and "summary-DRAFT.md" in text and "job-3 done: fill template_summary.md from 2 documents" in text
    assert len(P.read_plan(a)[1]) == 3


def test_work_in_a_project_is_written_into_its_plan(home, monkeypatch):
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_NEW_PLAN", "1")
    a, b = two(home)
    draft_record(home, a, "template_summary.md", "summary-DRAFT.md", reviews=1, flags=2)
    job_record(3, "helpers", FILL_ARGS)
    job_record(4, "judge", {"name": "summary-DRAFT.md", "out_dir": str(home / "outputs")})
    job_record(5, "helpers", FILL_ARGS, state="running")
    assert PC.refresh(a) is True
    text = (a / "PLAN.md").read_text()
    assert text.startswith("# Plan: Pacific Palms") and PC.KEPT in text
    kept = text.split(PC.KEPT, 1)[1]
    assert re.search(r"^State: 2 documents, 1 template", kept, re.M) and re.search(r"^As of: 20\d\d-\d\d-\d\d \d\d:\d\d$", kept, re.M)
    assert "summary-DRAFT.md" in kept and "2 flags" in kept and "NOT checked" in kept
    assert re.search(r"^- 20\d\d-\d\d-\d\d \d\d:\d\d job-3 done: fill template_summary.md from 2 documents$", kept, re.M)
    assert re.search(r"job-4 done: check summary-DRAFT.md$", kept, re.M)
    assert re.search(r"^- job-5 running: fill template_summary.md from 2 documents$", kept, re.M)
    # facts only: no figure, no value, no reason text, no line a brain wrote
    assert "SECRET" not in text and "6.5" not in text and "4,250,000" not in text
    assert not re.search(r"\b(her|she|hers)\b", text, re.I)
    assert not (b / "PLAN.md").exists()                                         # the other project had no work: untouched
    # the plan still reads as a plan, and the folder's documents are still the two
    assert P.read_plan(a) == ("", [])
    assert [p.name for p in job_chain.folder_docs(a / "template_summary.md")] == ["01_offering_memo.txt", "02_rent_roll.csv"]


def test_nothing_new_means_nothing_is_written(home, monkeypatch):
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_NEW_PLAN", "1")
    a, _b = two(home)
    draft_record(home, a, "template_summary.md", "summary-DRAFT.md")
    assert PC.refresh(a) is True
    st = (a / "PLAN.md").stat()
    text = (a / "PLAN.md").read_text()
    assert PC.refresh(a) is False and PC.keep_all() == 0
    assert (a / "PLAN.md").stat().st_mtime_ns == st.st_mtime_ns and (a / "PLAN.md").read_text() == text
    (home / "outputs" / "summary-CHECKED.md").write_text("checked")            # the check cleared it: the state changes
    assert PC.keep_all() == 1
    assert "checked copy written" in (a / "PLAN.md").read_text().lower()


def test_the_work_log_outlives_the_job_records(home, monkeypatch):
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_NEW_PLAN", "1")
    a, _b = two(home)
    job_record(3, "helpers", FILL_ARGS)
    assert PC.refresh(a) is True
    job_queue.clear("an Office close")                                          # every job record goes
    assert job_queue._all() == []
    draft_record(home, a, "template_summary.md", "summary-DRAFT.md")
    assert PC.refresh(a) is True
    kept = (a / "PLAN.md").read_text().split(PC.KEPT, 1)[1]
    assert kept.count("job-3 done: fill template_summary.md") == 1 and "summary-DRAFT.md" in kept


def test_plan_and_step_keep_the_kept_part_and_the_state_follows(home):
    run(verb="new", name="Pacific Palms", goal="Fill the packet")
    a = P.root() / "Pacific Palms"
    (a / "template_summary.md").write_text("Name: {{deal_name}}\n")
    (a / "01_offering_memo.txt").write_text("memo")
    run(verb="plan", name="Pacific Palms", pieces=PIECES)
    assert PC.KEPT not in (a / "PLAN.md").read_text()
    job_record(3, "helpers", {"jobs": [{"document": "Projects/Pacific Palms/01_offering_memo.txt"}],
                              "template": "Projects/Pacific Palms/template_summary.md"})
    PC.on_job("done", job_queue._load("job-3"))                                 # the queue's own call when a job ends
    text = (a / "PLAN.md").read_text()
    assert "job-3 done" in text and "Plan: 3 of 3 pieces open" in text
    assert P.read_plan(a)[0] == "Fill the packet" and len(P.read_plan(a)[1]) == 3
    run(verb="step", name="Pacific Palms", piece="1", status="done")
    run(verb="step", name="Pacific Palms", piece="2", status="for review", note="check the five")
    text = (a / "PLAN.md").read_text()
    assert "job-3 done" in text and "Plan: 2 of 3 pieces open, 1 for your review" in text
    assert "- piece 2 (You, for review): Pick the comparables" in text
    goal, pieces = P.read_plan(a)
    assert goal == "Fill the packet" and [p["status"] for p in pieces] == ["done", "for review", "open"]
    run(verb="plan", name="Pacific Palms", pieces=PIECES + [{"title": "Send the packet", "owner": "user"}])
    text = (a / "PLAN.md").read_text()
    assert text.count(PC.KEPT) == 1 and "job-3 done" in text and len(P.read_plan(a)[1]) == 4
    assert "README" not in text.split(PC.KEPT, 1)[1]


def test_a_job_event_for_no_project_or_a_running_step_writes_nothing(home, monkeypatch):
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_NEW_PLAN", "1")
    a, _b = two(home)
    PC.on_job("done", {"id": "job-9", "kind": "judge", "args": {"name": "elsewhere.md"}, "state": "done", "steps": []})
    PC.on_job("step_done", job_record(3, "helpers", FILL_ARGS, state="running"))
    PC.on_job("done", None)
    assert not (a / "PLAN.md").exists()


def test_the_timer_pass_and_its_thread(home, monkeypatch):
    a, _b = two(home)
    draft_record(home, a, "template_summary.md", "summary-DRAFT.md")
    rows = []
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_NEW_PLAN", "1")
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_S", "0")
    assert PC.start(rows.append) is None                                        # 0 = no timer; the job's end still keeps the plan
    assert PC.on_job in job_queue.LISTENERS
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_S", "30")
    t = PC.start(rows.append, first_wait_s=0.0)
    try:
        for _ in range(100):
            if (a / "PLAN.md").exists():
                break
            time.sleep(0.05)
        assert (a / "PLAN.md").exists() and job_queue.LISTENERS.count(PC.on_job) == 1
        assert any(r.get("event") == "project_kept" and r.get("n") == 1 for r in rows)
        assert all("Pacific" not in json.dumps(r) for r in rows)                 # the log row holds counts, no names
    finally:
        PC.stop()
        t.join(timeout=3.0)
        job_queue.LISTENERS[:] = [f for f in job_queue.LISTENERS if f is not PC.on_job]
    assert not t.is_alive()


def test_writes_stay_inside_the_project_and_a_linked_plan_is_refused(home, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_PROJECT_KEEP_NEW_PLAN", "1")
    a, _b = two(home)
    draft_record(home, a, "template_summary.md", "summary-DRAFT.md")
    outside = tmp_path / "outside.md"
    outside.write_text("mine")
    (a / "PLAN.md").symlink_to(outside)
    assert PC.refresh(a) is False and outside.read_text() == "mine"
    assert PC.refresh(home / "documents") is False and PC.refresh(tmp_path) is False


def test_the_bridge_adds_the_note_on_the_users_turn_only(home, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    two(home)
    run(verb="switch", name="Pacific Palms")
    logged = []
    monkeypatch.setattr(eb, "_log", lambda ev, *a, **k: logged.append(ev))
    payload = {"tools": [{"type": "function"}], "messages": [{"role": "system", "content": "SYS"}]}
    eb._project_current_note(payload)
    assert payload["messages"][0]["content"].startswith("SYS ") and '"Pacific Palms"' in payload["messages"][0]["content"]
    assert logged and logged[-1]["event"] == "project_current_note" and "Pacific" not in json.dumps(logged)
    for bad in ({"tools": [], "messages": [{"role": "system", "content": "SYS"}]},):
        eb._project_current_note(bad)
        assert bad["messages"][0]["content"] == "SYS"
    P.note_asker("guest", True)
    payload = {"tools": [{"type": "function"}], "messages": [{"role": "system", "content": "SYS"}]}
    eb._project_current_note(payload)
    assert payload["messages"][0]["content"] == "SYS"
