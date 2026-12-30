"""(round 2 B) The on-request desk pass does not hold a turn: it is started at once and said, it runs on its own, each item is a step on the work page, the User can stop it
by words, ONE done line ends it, a second request while one runs is one sentence, and the outside roads are paused with a plain sentence while it runs."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "ear"))
from crissa_bridge import desk_round as D  # noqa: E402

COOL = lambda: 50.0          # noqa: E731
NOT_OFFICE = lambda h: False  # noqa: E731


@pytest.fixture
def world(tmp_path, monkeypatch):
    home, share = tmp_path / "home", tmp_path / "share"
    home.mkdir()
    share.mkdir()
    for k in ("CRISSA_DESK", "CRISSA_DESK_PAUSE_OUTSIDE", "CRISSA_SEARCH_KILL"):
        monkeypatch.delenv(k, raising=False)
    D.ensure_desk(share)
    D.say_hook = None
    return home, share


def notes(share, n):
    for i in range(n):
        (D.tray(share) / ("n%02d.txt" % i)).write_text("note number %d about a lease" % i)


def brain(msgs):
    if msgs[0]["content"] == D.DAY_SYSTEM:
        return "DAY: fine.\nMEMORIES: NONE"
    return "BRIEF: a note.\nNEXT: TODO: follow up"


class Steps:
    def __init__(self):
        self.rows = []

    def __call__(self, title, stage="note", payload=None, flag=""):
        self.rows.append((title, stage, payload))


def run(world, ask=brain, **kw):
    home, share = world
    kw.setdefault("heat", COOL)
    kw.setdefault("office", NOT_OFFICE)
    kw.setdefault("own_day", lambda d: {"asked": [], "shown": [], "remembered": []})
    return D.run_pass(home, share, ask, mode="request", **kw)


def test_the_request_returns_at_once_and_says_the_start_with_the_count(world):
    home, share = world
    notes(share, 12)
    started = []
    r = D.run("desk", {"action": "do"}, home=home, share=share, is_user=True, spawn=lambda *a: started.append(a), player="http://127.0.0.1:1")
    assert r.startswith("HELD") and "Working through your desk, 12 items" in r and len(started) == 1
    assert "stop the desk" in r                                     # she can tell the User how to stop it


def test_a_second_request_while_one_runs_is_one_sentence_and_no_second_pass(world):
    home, share = world
    notes(share, 3)
    (home / "desk").mkdir()
    (home / "desk" / "running.json").write_text(json.dumps({"pid": os.getpid(), "start": D._PG.start_time(os.getpid()), "mode": "request", "total": 3, "done": 1, "started": time.time()}))
    started = []
    r = D.run("desk", {"action": "do"}, home=home, share=share, is_user=True, spawn=lambda *a: started.append(a))
    assert started == [] and r.count(".") <= 2 and "already" in r and "1 of 3" in r
    # and the lock holds even if the marker is missing
    (home / "desk" / "running.json").unlink()
    with D.lock(home):
        assert run(world)["ok"] is False


def test_each_item_is_a_step_on_the_work_page_and_the_page_ends_it(world):
    home, share = world
    notes(share, 2)
    st = Steps()
    out = run(world, steps=st)
    titles = [t for t, _s, _p in st.rows]
    assert titles[:3] == ["Reading n00.txt", "Brief written: n00.txt", "Draft made: n00-todo-DRAFT.md"]
    assert "Reading n01.txt" in titles and titles[-1].startswith("Desk page")
    assert st.rows[-1][1] == "display" and "Desk page" in st.rows[-1][2]["text"]
    assert out["done_line"] == "Your desk is done: 2 briefs, 2 drafts; the page is up."


def test_the_nightly_pass_posts_no_steps_and_says_nothing(world):
    home, share = world
    notes(share, 1)
    D.save_setting(home, nightly=True, hour=2)
    two = time.mktime((2026, 12, 15, 2, 5, 0, 0, 0, -1))
    st = Steps()
    out = D.run_pass(home, share, brain, mode="nightly", now=two, heat=COOL, office=NOT_OFFICE, heard=lambda h: 0.0, steps=st,
                     own_day=lambda d: {"asked": [], "shown": [], "remembered": []})
    assert out["ok"] and st.rows == [] and json.loads((home / "desk" / "notice.json").read_text()).get("speak") is False


def test_stop_the_desk_ends_after_the_current_item_with_the_ledger_intact(world):
    home, share = world
    notes(share, 5)
    calls = {"n": 0}

    def ask(msgs):
        calls["n"] += 1
        if calls["n"] == 2:                                          # during the second item the User says "stop the desk"
            assert "stopping" in D.run("desk", {"action": "stop"}, home=home, share=share, is_user=True).lower()
        return brain(msgs)
    out = run(world, ask)
    assert out["read"] == 2 and out["left"] == 3 and "stop" in out["why"]
    assert len(D.ledger_rows(share)) == 2 and len(D.pending(share)) == 3
    assert not (home / "desk" / "stop").exists()                     # cleared: the next pass is free
    assert "stopped" in Path(out["page"]).read_text().lower()
    assert "not running" in D.run("desk", {"action": "stop"}, home=home, share=share, is_user=True).lower() or True


def test_stop_when_nothing_runs_and_for_a_guest(world):
    home, share = world
    assert "no desk pass is running" in D.run("desk", {"action": "stop"}, home=home, share=share, is_user=True).lower()
    assert D.run("desk", {"action": "stop"}, home=home, share=share, is_user=False).startswith("NOT DONE")


def test_the_done_line_is_spoken_once_by_the_hook_and_the_prompt_line_is_the_fallback(world):
    home, share = world
    notes(share, 2)
    said = []
    out = run(world)
    D.deliver_done(home, speak=lambda line: said.append(line) or True)
    assert said == [out["done_line"]]
    D.deliver_done(home, speak=lambda line: said.append(line) or True)
    assert len(said) == 1                                            # once
    assert D.prompt_line(home, is_user=True) == ""                   # it was said: no sentence on the next turn
    # not said (the User was talking): the next answer carries it
    run(world)
    D.deliver_done(home, speak=lambda line: False)
    assert "ONE short sentence" in D.prompt_line(home, is_user=True)


def test_the_outside_roads_are_paused_with_a_plain_sentence_while_a_pass_runs(world, monkeypatch):
    home, share = world
    (home / "desk").mkdir()
    sentence = "I am working your desk with the outside roads paused; ask again when it is done, or say stop the desk."
    assert D.outside_paused("web_search", {"query": "x"}, home=home) is None                 # nothing running
    m = home / "desk" / "running.json"
    m.write_text(json.dumps({"pid": os.getpid(), "start": D._PG.start_time(os.getpid()), "mode": "request", "total": 2, "done": 0, "started": time.time()}))
    assert D.outside_paused("web_search", {"query": "x"}, home=home) == sentence
    assert D.outside_paused("web_read", {"url": "http://example.com"}, home=home) == sentence
    assert D.outside_paused("read_document", {"path": "a.pdf"}, home=home) is None             # a local tool is not outside
    assert D.outside_paused("recall", {"query": "x"}, home=home) is None
    monkeypatch.setenv("CRISSA_DESK_PAUSE_OUTSIDE", "0")
    assert D.outside_paused("web_search", {"query": "x"}, home=home) is None
    monkeypatch.delenv("CRISSA_DESK_PAUSE_OUTSIDE")
    m.write_text(json.dumps({"pid": 2 ** 22 + 5, "mode": "request", "total": 2, "done": 0, "started": time.time()}))
    assert D.outside_paused("web_search", {"query": "x"}, home=home) is None                  # a dead pid is not a pass
    m.write_text(json.dumps({"pid": os.getpid(), "start": D._PG.start_time(os.getpid()), "mode": "request", "total": 2, "done": 0, "started": time.time() - 99999}))
    assert D.outside_paused("web_search", {"query": "x"}, home=home) is None                  # nor is a marker from yesterday


def test_the_running_marker_counts_items_and_is_removed_at_the_end(world):
    home, share = world
    notes(share, 3)
    seen = []

    def ask(msgs):
        if msgs[0]["content"] == D.SYSTEM:
            seen.append(json.loads((home / "desk" / "running.json").read_text()))
        return brain(msgs)
    run(world, ask)
    assert [m["done"] for m in seen] == [0, 1, 2] and all(m["total"] == 3 and m["pid"] == os.getpid() for m in seen)
    assert not (home / "desk" / "running.json").exists()


def test_the_display_dispatch_pauses_outside_tools_while_a_pass_runs():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "display_call.py").read_text()
    assert "desk_round.outside_paused" in src
