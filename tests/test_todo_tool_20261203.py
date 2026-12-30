"""Her own to-do list (modules/ear/crissa_bridge/todo.py, dark: CRISSA_TODO=1; build 25, 2026-12-03): four verbs (add /
list / done / due) on one plain file under her state home; no scheduler, no speech of its own. No model, network
service or sound; the file is a tmp_path."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import todo  # noqa: E402

NOW = time.mktime(time.strptime("2026-12-03 10:00", "%Y-%m-%d %H:%M"))


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(todo, "FILE", tmp_path / "memory" / "todo.jsonl")
    monkeypatch.setenv("CRISSA_TODO", "1")
    return tmp_path


def test_dark_by_default(monkeypatch):
    monkeypatch.delenv("CRISSA_TODO", raising=False)
    assert todo.tools() == [] and not todo.handles("todo")
    monkeypatch.setenv("CRISSA_TODO", "1")
    assert todo.tools()[0]["function"]["name"] == "todo" and todo.handles("todo")


def test_off_the_bridge_offers_nothing_new(monkeypatch):
    from crissa_bridge import display_call
    monkeypatch.delenv("CRISSA_TODO", raising=False)
    off = [t["function"]["name"] for t in display_call.tools("")]
    assert "todo" not in off
    monkeypatch.setenv("CRISSA_TODO", "1")
    on = [t["function"]["name"] for t in display_call.tools("")]
    if off or on:                                         # the display tool may be off in this tree: then both are []
        # (b31 12-24; an older red since b30) the switch adds the one tool and nothing else; tools that ship on by their own switch
        # (the board, projects, the practice deal, the desk) ride after it, so the order is not compared at the end of the list
        assert [n for n in on if n != "todo"] == off and on.count("todo") == 1


def test_add_list_done_round_trip_in_a_plain_file(world):
    assert todo.add("Call the plumber", "2026-12-04", now=NOW) == "added: 1. Call the plumber (due 2026-12-04)"
    assert todo.add("Buy coffee", now=NOW).startswith("added: 2. Buy coffee")
    rows = [json.loads(x) for x in todo.FILE.read_text().splitlines()]
    assert [r["text"] for r in rows] == ["Call the plumber", "Buy coffee"] and rows[0]["added"] == "2026-12-03 10:00"
    assert todo.list_open() == "2 open: 1. Call the plumber (due 2026-12-04); 2. Buy coffee"
    assert todo.done(1, now=NOW).startswith("done: 1. Call the plumber")
    assert todo.list_open() == "1 open: 2. Buy coffee"
    assert todo.done(1).startswith("NOT DONE: no open item number 1")
    assert todo.done(None, "coffee").startswith("done: 2. Buy coffee")
    assert todo.list_open() == "the to-do list is empty"
    assert todo.add("Next", now=NOW).startswith("added: 3.")                 # numbers are never reused


def test_due_is_items_at_or_before_now(world):
    todo.add("past", "2026-12-02", now=NOW)
    todo.add("this morning", "2026-12-03 09:59", now=NOW)
    todo.add("this afternoon", "2026-12-03 14:00", now=NOW)
    todo.add("today, no hour", "today", now=NOW)
    todo.add("no date", now=NOW)
    got = todo.due_now(now=NOW)
    assert got.startswith("3 due:") and "past" in got and "this morning" in got and "today, no hour" in got
    assert "afternoon" not in got and "no date" not in got
    todo.done(1)
    assert "past" not in todo.due_now(now=NOW)


def test_refusals_are_lines_not_errors(world):
    assert todo.run("todo", {"verb": "add", "text": ""}).startswith("NOT DONE")
    assert todo.run("todo", {"verb": "add", "text": "x" * 301}).startswith("NOT DONE")
    assert todo.run("todo", {"verb": "add", "text": "x", "due": "next blue moon"}).startswith("NOT DONE: the due date")
    assert todo.run("todo", {"verb": "dance"}).startswith("NOT DONE")
    todo.add("water the plants", now=NOW)
    todo.add("water the lawn", now=NOW)
    assert "2 open items have those words" in todo.run("todo", {"verb": "done", "text": "water"})
    assert not todo.FILE.with_name("todo.jsonl.tmp").exists()


def test_due_dates_are_read_plainly():
    assert todo.parse_due("") == ""
    assert todo.parse_due("2026-12-05T14:30", NOW) == "2026-12-05 14:30"
    assert todo.parse_due("tomorrow", NOW) == "2026-12-04"
    assert todo.parse_due("Friday", NOW) is None


def test_the_bridge_runs_todo_calls_itself(world):
    from crissa_bridge import display_call, own_tools
    c = display_call.Calls()
    c.fold([{"index": 0, "id": "t0", "function": {"name": "todo", "arguments": json.dumps({"verb": "add",
                                                                                            "text": "Feed the cat"})}}])
    ran = display_call.run(c, "http://127.0.0.1:9", post=lambda *a, **k: pytest.fail("not the conductor"))
    assert ran[0]["result"].startswith("added: 1. Feed the cat")
    assert "todo (" in own_tools.tools_paragraph(["todo"])


def test_the_module_runs_nothing_and_reaches_nothing():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "todo.py").read_text()
    for bad in ("import subprocess", "import urllib", "import socket", "import requests"):
        assert bad not in src
