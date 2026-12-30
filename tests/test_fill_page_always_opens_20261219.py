"""12-19 live take ('why am i not seeing her fill the template again'): the Board took the sheet from the fill job's work page and the page, already
opened by the turn's own steps, never came back; a one-word 'Good.' started a SECOND fill. Fake player (it models the sheet), no port."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_job_chain_20261216 import jc, _args  # noqa: E402,F401
from crissa_bridge import board_call, display_call, job_queue, local_docs, projects  # noqa: E402

URL = "http://127.0.0.1:8223/v1/display-tool"


class Player:
    """The player's sheet in miniature: a work step opens the work page only when the buffer was not already 'opened' (as the real one does);
    a display call puts its page on the sheet."""

    def __init__(self):
        self.sheet, self.opened, self.steps, self.calls = "", False, [], []

    def __call__(self, url, body):
        if url.endswith("/v1/work-step"):
            if body.get("new_job"):
                self.steps, self.opened = [], False
            self.steps.append(body["step"])
            if not self.opened:
                self.opened, self.sheet = True, "work"
            return {"ok": True, "seq": len(self.steps)}
        args = body.get("arguments") or {}
        self.calls.append(args)
        if args.get("what") == "page" and str(args.get("url", "")).endswith("/work"):
            self.sheet = "work"
        elif args.get("what") == "document":
            self.sheet = str(args.get("title") or "doc")
        elif args.get("what") == "clear":
            self.sheet, self.opened, self.steps = "", False, []
        return {"ok": True, "result": "shown: " + self.sheet}


@pytest.fixture()
def wired(jc, monkeypatch):
    p = Player()
    rows = []
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1")
    for k in ("CRISSA_JOB_WORK_STEPS", "CRISSA_JOB_DUP_GUARD"):
        monkeypatch.delenv(k, raising=False)
    local_docs.note_asker("bau", True)
    display_call._JOBW.clear()
    display_call._WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)
    display_call._ASKED["t"] = ""
    job_queue.set_screen_sink(lambda step: display_call.job_step_send(step, URL, p))
    job_queue.set_work_sink(lambda ev, jid, **kw: display_call.job_work(ev, jid, URL, post=p, **kw))
    display_call.set_job_work_log(lambda r: rows.append(r) if r.get("event") in ("job_work", "job_start_refused_duplicate") else None)   # b31: other rows share the sink
    yield p, rows
    display_call.set_job_work_log(None)
    display_call._ASKED["t"] = ""


def _start():
    raw = job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
    job_queue.drain()
    return raw


def test_the_turns_own_steps_then_the_board_then_the_job_the_sheet_ends_on_the_work_page(wired):
    p, rows = wired
    # his morning: the turn's own work page was up (steps sent, buffer 'opened'), a take-down, an artifact, the Board on the sheet
    p("http://x/v1/work-step", {"step": {"stage": "note", "title": "t", "payload": {}}})
    display_call._WOS["sent"] = 1
    p.sheet = "Board"
    raw = _start()
    assert "WORK PAGE IS UP" in raw
    assert p.sheet == "work", "the Board stayed on the sheet while the fill job ran"
    stages = [s["stage"] for s in p.steps]
    assert "template_fill" in stages and "review" in stages and "calc" in stages, stages
    assert any(r["ev"] == "begin" and r["ok"] and r["reopened"] for r in rows), rows


def test_a_fresh_sheet_opens_by_the_first_step_alone(wired):
    p, rows = wired
    _start()
    assert p.sheet == "work" and not p.calls                 # the player's own first-step open did it; the bridge asked for nothing
    assert [r["ev"] for r in rows][0] == "begin" and rows[0]["reopened"] is False


def test_a_fill_ask_does_not_put_the_board_over_the_job_but_open_does(wired, monkeypatch, tmp_path):
    from crissa_bridge import ear_bridge as eb
    p, rows = wired
    monkeypatch.setattr(eb, "DISPLAY_TOOL_URL", URL)
    monkeypatch.setattr(eb.display_call, "show_document", lambda url, title, text, **k: setattr(p, "sheet", title) or "shown")
    monkeypatch.setattr(eb, "_log", lambda *a, **k: None)
    payload = {"messages": [{"role": "user", "content": "x"}]}

    def fake_fill(ask):
        job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
        board_call.CHANGED["text"] = "Board: the fill job"
        return "On it."
    monkeypatch.setattr(projects, "fill_turn", fake_fill)
    monkeypatch.setattr(projects, "fill_on", lambda: True)
    projects.note_asker("bau", True)
    board_call.note_asker("bau", True)
    said = []
    assert eb._projects_turn("Fill the underwriting summary template for it.", payload, {}, said.append) == "On it."
    assert p.sheet == "work", p.sheet
    # the switch off = today: the Board is taken
    p.sheet = "work"
    monkeypatch.setenv("CRISSA_JOB_WORK_STEPS", "0")
    board_call.CHANGED["text"] = "Board: again"
    eb._projects_turn("Fill the underwriting summary template for it.", payload, {}, said.append)
    assert p.sheet == "Board"


def test_every_decision_leaves_one_log_row_with_its_reason(wired, monkeypatch):
    p, rows = wired
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "0")
    assert display_call.job_work("begin", "job-9", URL, post=p) is False
    assert rows[-1] == {"event": "job_work", "ev": "begin", "jid": "job-9", "ok": False, "why": "CRISSA_WORK_ON_SCREEN is off"}
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1")
    local_docs.note_asker("guest", False)
    display_call.job_work("begin", "job-9", URL, post=p)
    assert rows[-1]["ok"] is False and "identified" in rows[-1]["why"]
    local_docs.note_asker("bau", True)
    display_call.job_work("step", "job-404", URL, post=p, tool="x")
    assert rows[-1]["ok"] is False and "never began" in rows[-1]["why"]
    n = len(rows)
    monkeypatch.setenv("CRISSA_JOB_WORK_STEPS", "0")
    display_call.job_work("begin", "job-9", URL, post=p)
    assert len(rows) == n + 1 and "CRISSA_JOB_WORK_STEPS" in rows[-1]["why"]


def test_a_start_through_the_real_road_logs_begin_steps_and_end(wired):
    p, rows = wired
    _start()
    evs = [r["ev"] for r in rows]
    assert evs[0] == "begin" and "step" in evs and "end" in evs and all(r["event"] == "job_work" for r in rows)
    assert all(r["ok"] for r in rows if r["ev"] in ("begin", "end")), rows


# ---- the duplicate fill -------------------------------------------------------------------------------------------------------------
def test_a_backchannel_while_the_job_runs_or_just_ended_starts_no_second_fill(wired):
    p, rows = wired
    display_call._ASKED["t"] = "Fill the underwriting summary template for it."
    first = _start()
    assert first.startswith("Started")
    n = len([j for j in job_queue._all() if j["kind"] == "helpers"])
    for words in ("Good.", "Okay.", "Thanks.", "Good, how is it going?"):
        display_call._ASKED["t"] = words
        raw = job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
        assert raw.startswith("NOT STARTED") and "job-1" in raw, (words, raw)
    assert len([j for j in job_queue._all() if j["kind"] == "helpers"]) == n
    assert sum(1 for r in rows if r.get("event") == "job_start_refused_duplicate") == 4


def test_his_plain_new_ask_still_starts_one_and_so_does_a_different_template(wired):
    p, rows = wired
    display_call._ASKED["t"] = "Fill the underwriting summary template for it."
    _start()
    for words in ("Fill it again.", "Redo it.", "Please run it once more"):
        display_call._ASKED["t"] = words
        job_queue.reset_turn_starts()           # each ask is its own user turn (ear_bridge.crissa_reply resets the per-turn start count once a turn)
        assert job_queue.run("start_background_job", {"kind": "helpers", "args": _args()}).startswith("Started"), words
        job_queue.drain()                       # the earlier job ends the way the queue ends it: one fill a template at a time (b31 S108), so a plain new ask starts one when the last has finished
    display_call._ASKED["t"] = "Good."
    other = _args(template="other-template.xlsx")
    assert not job_queue.run("start_background_job", {"kind": "helpers", "args": other}).startswith("NOT STARTED")   # the guard passes it (the file is not here)


def test_a_plain_new_ask_while_the_last_fill_is_still_queued_starts_none_and_names_it(wired):
    p, rows = wired
    display_call._ASKED["t"] = "Fill the underwriting summary template for it."
    _start()
    display_call._ASKED["t"] = "Redo it."
    job_queue.reset_turn_starts()
    first = job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
    assert first.startswith("Started")
    n = len([j for j in job_queue._all() if j["kind"] == "helpers"])
    job2 = [j for j in job_queue._all() if j["kind"] == "helpers"][-1]["id"]
    display_call._ASKED["t"] = "Redo it."
    job_queue.reset_turn_starts()
    raw = job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
    assert raw.startswith("NOT STARTED: %s is still queued for this template" % job2), raw
    assert len([j for j in job_queue._all() if j["kind"] == "helpers"]) == n
    job_queue.drain()
    assert job_queue.run("start_background_job", {"kind": "helpers", "args": _args()}).startswith("Started")      # the job ended: a new ask starts one


def test_no_turn_words_or_a_job_long_over_is_not_refused(wired, monkeypatch):
    p, rows = wired
    display_call._ASKED["t"] = "Fill it."
    _start()
    display_call._ASKED["t"] = ""
    assert job_queue.run("start_background_job", {"kind": "helpers", "args": _args()}).startswith("Started")
    job_queue.drain()
    display_call._ASKED["t"] = "Good."
    monkeypatch.setattr(job_queue, "DUP_WINDOW_S", -1.0)
    assert job_queue.run("start_background_job", {"kind": "helpers", "args": _args()}).startswith("Started")


def test_the_duplicate_guard_off_is_today(wired, monkeypatch):
    p, rows = wired
    display_call._ASKED["t"] = "Fill it."
    _start()
    monkeypatch.setenv("CRISSA_JOB_DUP_GUARD", "0")
    display_call._ASKED["t"] = "Good."
    assert job_queue.run("start_background_job", {"kind": "helpers", "args": _args()}).startswith("Started")
