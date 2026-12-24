"""b30 12-17: her Projects folders (README, PLAN, notes, drafts, sources), the `project` tool, the plain asks, the board copy, the shipped
new-project skill, the Office close leaving the files. A tmp home, no network, no port."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))

from crissa_bridge import board_call as BC  # noqa: E402
from crissa_bridge import display_call, library as L, office_clean, projects as P, skills  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "HOME", tmp_path / "state")
    monkeypatch.setattr(BC, "HOME", tmp_path / "state")
    monkeypatch.delenv("CRISSA_PROJECTS", raising=False)
    monkeypatch.delenv("CRISSA_BOARD", raising=False)
    P.note_asker("bau", True)
    BC.note_asker("bau", True)
    BC.CHANGED["text"] = None
    yield tmp_path / "state"
    BC.CHANGED["text"] = None


def run(**a):
    return P.run("project", a)


PIECES = [{"title": "Read the lease and the rent roll", "owner": "crissa", "note": "figures from the PDF"},
          {"title": "Pick the comparables", "owner": "user"},
          {"title": "Fill the analysis template", "owner": "crissa"}]


def test_a_guest_is_refused_and_nothing_is_written(home):
    for level, voice in (("guest", True), ("bau", False), (None, False)):
        P.note_asker(level, voice)
        assert "identified" in run(verb="new", name="Pacific Palms")
    assert not P.root().exists()


def test_new_makes_the_tree(home):
    out = run(verb="new", name="Pacific Palms", goal="Fill the investor packet", for_whom="Stockdale")
    assert "Made the project" in out
    d = P.root() / "Pacific Palms"
    assert d == home / "documents" / "Projects" / "Pacific Palms"
    for n in ("README.md", "PLAN.md"):
        assert (d / n).is_file()
    for n in P.SUBDIRS:
        assert (d / n).is_dir()
    assert "Fill the investor packet" in (d / "README.md").read_text() and "Stockdale" in (d / "README.md").read_text()
    assert "already" in run(verb="new", name="pacific palms")                 # never overwritten
    assert "Fill the investor packet" in (d / "README.md").read_text()


def test_plan_step_and_readme_follow(home):
    run(verb="new", name="Pacific Palms", goal="Fill the packet")
    out = run(verb="plan", name="palms", pieces=PIECES)
    assert "3 pieces" in out
    d = P.root() / "Pacific Palms"
    goal, pieces = P.read_plan(d)
    assert goal == "Fill the packet" and [p["owner"] for p in pieces] == ["Crissa", "You", "Crissa"]
    assert all(p["status"] == "open" for p in pieces) and pieces[0]["note"] == "figures from the PDF"
    out = run(verb="step", name="Pacific Palms", piece="2", status="for review", note="check the five comps")
    assert "HANDOFF" in out and "check the five comps" in out
    assert "check the five comps" in (d / "notes" / "handoffs.md").read_text()
    assert run(verb="step", name="Pacific Palms", piece="lease", status="done").count("is done") == 1
    assert "waiting on your review" in (d / "README.md").read_text() and "(1 done, 1 for review)" in (d / "README.md").read_text()
    # a revision keeps the states of the pieces whose titles are unchanged
    run(verb="plan", name="Pacific Palms", pieces=PIECES + [{"title": "Send the packet", "owner": "user"}])
    _, again = P.read_plan(d)
    assert [p["status"] for p in again] == ["done", "for review", "open", "open"] and len(again) == 4
    assert "cannot find" in run(verb="step", name="Pacific Palms", piece="zebra", status="done")


def test_open_puts_the_open_pieces_on_the_board_and_steps_follow(home):
    run(verb="new", name="Pacific Palms", goal="g")
    run(verb="plan", name="Pacific Palms", pieces=PIECES)
    run(verb="step", name="Pacific Palms", piece="1", status="done")
    assert not BC.path().exists()                          # not opened yet: the board is not touched
    out = run(verb="open", name="Pacific Palms")
    assert "On the board: 2 lines" in out
    text = BC.render()
    assert "# Project: Pacific Palms" in text and "Pick the comparables (You, open)" in text and "Read the lease" not in text
    assert BC.take_changed() == text
    run(verb="step", name="Pacific Palms", piece="2", status="doing")
    assert "Pick the comparables (You, doing)" in BC.render()
    # another board section stays; opening a different project swaps the project section only
    BC._save(BC._load() + [{"t": "Other", "h": True}, {"t": "buy milk", "m": ""}])
    run(verb="new", name="Second")
    run(verb="plan", name="Second", pieces=[{"title": "One thing"}])
    run(verb="open", name="Second")
    t = BC.render()
    assert "Project: Second" in t and "buy milk" in t and "Pacific Palms" not in t


def test_board_caps_trim_with_a_note(home):
    run(verb="new", name="Big")
    run(verb="plan", name="Big", pieces=[{"title": "piece number %d with some words in it" % i, "owner": "crissa"} for i in range(1, 31)])
    run(verb="open", name="Big")
    rows = BC._load()
    assert len(rows) <= BC.MAX_LINES and BC._size(rows) <= BC.MAX_CHARS
    assert "more in the plan" in rows[-1]["t"] or len(rows) == 31
    assert BC._over(rows) is None
    _, pieces = P.read_plan(P.root() / "Big")
    assert len(pieces) == 30                                # the folder keeps every piece


def test_board_off_the_plan_still_opens(home, monkeypatch):
    monkeypatch.setenv("CRISSA_BOARD", "0")
    run(verb="new", name="X")
    run(verb="plan", name="X", pieces=[{"title": "a"}])
    out = run(verb="open", name="X")
    assert "1. [open]" in out and not BC.path().exists()


def test_park_notes_and_no_delete_verb(home):
    run(verb="new", name="Pacific Palms")
    assert "Parked" in run(verb="park", name="palms", note="Ask about the roof warranty")
    assert "Parked" in run(verb="park", name="palms", note="Second thought")
    note = next((P.root() / "Pacific Palms" / "notes").glob("20*.md")).read_text()
    assert "roof warranty" in note and "Second thought" in note and note.count("## ") == 2
    assert "delete" not in P.VERBS and "delete" not in json.dumps(P.TOOL).lower().replace("nothing is ever deleted", "")
    assert "verb must be" in run(verb="delete", name="Pacific Palms")
    assert (P.root() / "Pacific Palms").is_dir()


def test_writes_stay_inside_projects(home, tmp_path):
    out = run(verb="new", name="../../escape")
    assert not (tmp_path / "escape").exists() and not (home / "escape").exists()
    for d in P.root().iterdir():
        assert d.resolve().parent == P.root().resolve(), out
    with pytest.raises(ValueError):
        P._write(home / "documents" / "elsewhere.md", "x")
    # a symlinked project folder is refused for writes
    P.ensure()
    target = tmp_path / "outside"
    target.mkdir()
    os.symlink(target, P.root() / "Linked")
    assert P.find("Linked") is None and "Linked" not in P.names()
    assert not list(target.iterdir())


def test_list_and_status(home):
    assert "no projects" in run(verb="list")
    run(verb="new", name="Alpha")
    run(verb="plan", name="Alpha", pieces=PIECES)
    run(verb="step", name="Alpha", piece="1", status="for review")
    out = run(verb="list")
    assert "Alpha: waiting on your review, 3 open of 3" in out


def test_plain_asks_parse():
    p = P.parse
    assert p("new project Pacific Palms") == {"op": "new", "name": "Pacific Palms"}
    assert p("Let's start a new project called the Q1 lease review.")["name"] == "the Q1 lease review"
    assert p("open the Pacific Palms project") == {"op": "open", "name": "Pacific Palms"}
    assert p("what projects do we have?") == {"op": "list"}
    r = p("park this in Pacific Palms: ask about the roof")
    assert r["op"] == "park" and r["name"] == "Pacific Palms" and r["note"] == "ask about the roof"
    assert p("park this in the Pacific Palms project")["name"] == "Pacific Palms"
    for t in ("what's in my library", "keep reading the Iliad", "what time is it", "the project went well yesterday", "open the window"):
        assert p(t) is None


def test_plain_turn_new_open_park_list(home):
    ask = P.parse
    assert "Made the project" in P.turn(ask("new project Pacific Palms"))
    assert "What shall I call" in P.turn({"op": "new", "name": ""})
    assert P.turn(ask("open the Nothing Like It project")) is None                   # unknown: the brain's road
    run(verb="plan", name="Pacific Palms", pieces=PIECES)
    assert "Opened" in P.turn(ask("open the Pacific Palms project"))
    assert "Project: Pacific Palms" in BC.render()
    assert "Parked" in P.turn(ask("park this in Pacific Palms"), last_said="Here is what I found about the roof.")
    note = next((P.root() / "Pacific Palms" / "notes").glob("20*.md")).read_text()
    assert "what I found about the roof" in note
    assert "Pacific Palms" in P.turn(ask("what projects do we have"))
    P.note_asker("guest", True)
    assert P.turn(ask("what projects do we have")) is None


def test_switch_off_changes_nothing(home, monkeypatch):
    monkeypatch.setenv("CRISSA_PROJECTS", "0")
    assert P.on() is False and P.tools() == [] and P.handles("project") is False
    assert P.on({}) is True
    assert not P.root().exists()


def test_the_tool_is_offered_and_routed_by_the_display_call(home):
    names = [t["function"]["name"] for t in display_call.tools()] if hasattr(display_call, "tools") else []
    assert "project" in names or not names
    calls = type("C", (), {"done": lambda self: [{"id": "c1", "name": "project", "args": json.dumps({"verb": "new", "name": "Via Display"})}]})()
    posts = []
    out = display_call.run(calls, "http://x/v1/display-tool", post=lambda url, body: posts.append(body) or "shown")[0]["result"]
    assert "Made the project" in out and (P.root() / "Via Display" / "PLAN.md").is_file()
    calls = type("C", (), {"done": lambda self: [{"id": "c2", "name": "project", "args": json.dumps(
        {"verb": "plan", "name": "Via Display", "pieces": [{"title": "a"}]})}]})()
    display_call.run(calls, "http://x/v1/display-tool", post=lambda url, body: posts.append(body) or "shown")
    calls = type("C", (), {"done": lambda self: [{"id": "c3", "name": "project", "args": json.dumps({"verb": "open", "name": "Via Display"})}]})()
    display_call.run(calls, "http://x/v1/display-tool", post=lambda url, body: posts.append(body) or "shown")
    assert any("Project: Via Display" in json.dumps(b) for b in posts)               # the board was re-shown


def test_shipped_skill_loads_and_needs_only_the_project_tool():
    found = {s["name"]: s for s in skills._load_dir(skills.SHIPPED)}
    s = found["new-project"]
    assert s["tools"] == ["project"] and "project" in s["description"]
    assert skills.usable([s], ["project"]) == [s] and skills.usable([s], ["board"]) == []


def test_text_a_person_sees_names_no_her_or_she(home):
    run(verb="new", name="Pacific Palms", goal="g")
    run(verb="plan", name="Pacific Palms", pieces=PIECES)
    d = P.root() / "Pacific Palms"
    import re
    seen = (d / "README.md").read_text() + (d / "PLAN.md").read_text() + (ROOT / "modules/ear/skills/new-project/SKILL.md").read_text()
    seen += run(verb="open", name="Pacific Palms") + run(verb="list")
    assert not re.search(r"\b(her|she|hers)\b", seen, re.I)


def test_an_office_close_leaves_the_project_files_and_clears_the_board(home):
    run(verb="new", name="Pacific Palms")
    run(verb="plan", name="Pacific Palms", pieces=PIECES)
    run(verb="open", name="Pacific Palms")
    assert BC.path().exists()
    done = office_clean.clear_holders()
    assert "board" in " ".join(done)
    assert not BC.path().exists()
    d = P.root() / "Pacific Palms"
    assert (d / "PLAN.md").is_file() and (d / "README.md").is_file() and len(P.read_plan(d)[1]) == 3


def test_the_bridge_turn_answers_plain_asks_and_shows_the_board(home, monkeypatch):
    from crissa_bridge import ear_bridge as eb
    shown, said, rm = [], [], {}
    monkeypatch.setattr(eb.display_call, "show_document", lambda url, title, text, **k: shown.append((title, text)) or "shown")
    monkeypatch.setattr(eb, "_log", lambda *a, **k: None)
    payload = {"messages": [{"role": "assistant", "content": "The roof warranty runs to 2031."}, {"role": "user", "content": "x"}]}
    assert eb._projects_turn("new project Pacific Palms", payload, rm, said.append).startswith("Made the project")
    run(verb="plan", name="Pacific Palms", pieces=PIECES)
    assert "Opened" in eb._projects_turn("open the Pacific Palms project", payload, rm, said.append)
    assert shown and shown[-1][0] == "Board" and "Project: Pacific Palms" in shown[-1][1]
    assert eb._projects_turn("park this in Pacific Palms", payload, rm, said.append).startswith("Parked")
    assert "roof warranty" in next((P.root() / "Pacific Palms" / "notes").glob("20*.md")).read_text()
    assert eb._projects_turn("what time is it", payload, rm, said.append) is None and rm["finish_reason"] == "stop"
