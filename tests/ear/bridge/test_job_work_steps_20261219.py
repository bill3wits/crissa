"""b30 12-19 (CRISSA_JOB_WORK_STEPS): the background fill job feeds the work page its REAL steps (documents read, sums, the fill, the check), the
work page (not the Board) holds the sheet while it runs, the ask for the fill re-shows it, and the done line names the Not stated fields.
Fake brain, a stub for the player: no port, no card."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_job_chain_20261216 import jc, _args, _run  # noqa: E402,F401  (the fixture and its helpers)
from crissa_bridge import display_call, job_chain, job_queue, local_docs  # noqa: E402

URL = "http://127.0.0.1:8223/v1/display-tool"


class Player:
    """A stand-in for the player: every /v1/work-step body is kept; the display tool's calls are kept."""

    def __init__(self, ok=True):
        self.steps, self.bodies, self.shown, self.ok = [], [], [], ok

    def __call__(self, url, body):
        if url.endswith("/v1/work-step"):
            if not self.ok:
                raise OSError("player down")
            self.bodies.append(body)
            self.steps.append(body["step"])
            return {"ok": True, "seq": len(self.steps)}
        self.shown.append(body)
        return {"ok": True, "result": "shown"}


def _wire(monkeypatch, player, work=True):
    monkeypatch.setenv("CRISSA_WORK_ON_SCREEN", "1" if work else "0")
    monkeypatch.delenv("CRISSA_JOB_WORK_STEPS", raising=False)
    local_docs.note_asker("bau", True)
    display_call._JOBW.clear()
    display_call._WOS.update(armed=False, round=0, new_job=False, dead=False, sent=0)
    job_queue.set_screen_sink(lambda step: display_call.job_step_send(step, URL, player))
    job_queue.set_work_sink(lambda ev, jid, **kw: display_call.job_work(ev, jid, URL, post=player, **kw))


def _start(args=None):
    """The brain's start_background_job road (the start line and the sheet), then the worker runs it."""
    raw = job_queue.run("start_background_job", {"kind": "helpers", "args": args or _args()})
    job_queue.drain()
    jid = raw.split(" ", 2)[1]
    return raw, jid, job_queue.status(jid)


def _stages(p):
    return [s["stage"] for s in p.steps]


def test_the_job_sends_its_real_steps_in_its_own_order(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p)
    raw, jid, j = _start()
    assert j["state"] == "done"
    rich = [s for s in p.steps if s["stage"] != "note"]
    kinds = [s["stage"] for s in rich]
    assert kinds[0] in ("doc", "table") and "calc" in kinds and kinds.count("template_fill") == 1 and kinds[-1] == "review", kinds
    assert kinds.index("calc") > kinds.index(kinds[0]) and kinds.index("template_fill") > max(i for i, k in enumerate(kinds) if k == "calc")
    read = rich[0]["payload"]
    assert read["file"] == "deal.xlsx" and "16000000" in read["text"] or "16,000,000" in read["text"]
    calc = next(s for s in rich if s["stage"] == "calc")["payload"]
    assert calc["action"] == "cap_rate" and calc["inputs"] and "6.5" in calc["result"]
    fill = next(s for s in rich if s["stage"] == "template_fill")["payload"]
    names = {f["name"] for f in fill["fields"]}
    assert names == {"price", "cap", "name", "sqft"}, fill
    byname = {f["name"]: f for f in fill["fields"]}
    assert byname["price"]["value"] == "$16,000,000" and "deal.xlsx" in byname["price"]["source"]
    assert byname["cap"]["source"].startswith("calculate")
    assert byname["sqft"]["value"] == "Not stated"
    rev = rich[-1]["payload"]
    assert rev["verdict"] == "CHECKED" and rev["rows"], rev
    assert any(s["stage"] == "note" for s in p.steps)                # the one-line job notes stay as section markers
    assert p.bodies[0].get("new_job") is True and not any(b.get("new_job") for b in p.bodies[1:])


def test_the_result_of_the_fill_is_the_same_with_the_steps_on_and_off(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p)
    _start()
    on = json.loads((jc / "outputs" / "summary-DRAFT.review.json").read_text())["fields"]
    # switch 0
    for f in (jc / "outputs").glob("*"):
        f.unlink()
    for f in (jc / "jobs").glob("*"):
        f.unlink()
    job_queue.reset_for_tests(keep_kinds=True)
    job_queue.note_asker("bau", True)
    monkeypatch.setenv("CRISSA_JOB_WORK_STEPS", "0")
    q = Player()
    job_queue.set_screen_sink(lambda step: display_call.job_step_send(step, URL, q))
    job_queue.set_work_sink(lambda ev, jid, **kw: display_call.job_work(ev, jid, URL, post=q, **kw))
    _jid, j = _run(_args())
    off = json.loads((jc / "outputs" / "summary-DRAFT.review.json").read_text())["fields"]
    assert on == off


def test_switch_0_is_today_notes_only_and_the_board_is_not_held(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p)
    monkeypatch.setenv("CRISSA_JOB_WORK_STEPS", "0")
    raw, jid, j = _start()
    assert j["state"] == "done" and p.steps and set(_stages(p)) == {"note"}, _stages(p)
    assert "WORK PAGE IS UP" not in raw
    assert display_call.job_sheet_held() is False
    assert display_call.put_board(URL, "1. a line", post=p) is True and p.shown[-1]["arguments"]["title"] == "Board"


def test_a_guest_started_job_sends_nothing(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p)
    job_queue.note_asker("bau", False)                              # not the identified User: the tool refuses to start the job
    local_docs.note_asker("bau", False)
    raw = job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
    assert "works only for the person who is identified" in raw and not p.steps and not display_call._JOBW
    assert "WORK PAGE IS UP" not in raw
    # and a begin heard from a guest turn is refused too
    assert display_call.job_work("begin", "job-x", URL, post=p) is False and not p.steps


def test_work_on_screen_off_sends_nothing(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p, work=False)
    raw, jid, j = _start()
    assert j["state"] == "done" and not p.steps and "WORK PAGE IS UP" not in raw


def test_a_failing_player_never_fails_or_changes_the_job(jc, monkeypatch):
    p = Player(ok=False)
    _wire(monkeypatch, p)
    raw, jid, j = _start()
    assert j["state"] == "done" and (jc / "outputs" / "summary-CHECKED.xlsx").is_file()
    assert "WORK PAGE IS UP" not in raw                              # nothing was put up, so nothing is promised
    assert display_call.job_sheet_held() is False


def test_the_sheet_choice_work_page_while_the_job_runs_then_the_board_again(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p)
    import threading
    gate = threading.Event()
    monkeypatch.setattr(job_queue, "gate_wait", lambda label="job": gate.wait(30))          # the job waits at its first step: it is "running"
    raw = job_queue.run("start_background_job", {"kind": "helpers", "args": _args()})
    assert "WORK PAGE IS UP" in raw and "watch it fill on the sheet" in raw
    assert display_call.job_sheet_held() is True
    assert display_call.put_board(URL, "1. line", post=p) is False and not p.shown                       # the Board waits
    assert display_call.put_board(URL, "1. line", post=p, explicit=True) is True and p.shown[-1]["arguments"]["title"] == "Board"   # asked for
    th = threading.Thread(target=job_queue.drain)
    th.start()
    gate.set()
    th.join(30)
    assert not th.is_alive()
    assert display_call.job_sheet_held() is False                  # job and checker done: the work page stays up, the Board may show again
    assert display_call.put_board(URL, "1. line", post=p) is True


@pytest.mark.parametrize("said,heard", [
    ("Can you display that template being filled out with our tool that we use? This is underwhelming. The board that you put up.", True),
    ("show me the fill", True),
    ("show me the template being filled", True),
    ("show your work", True),
    ("let me watch it filling in", True),
    ("fill the underwriting template from the folder", False),
    ("show me the template", False),
])
def test_the_ask_for_the_fill_reshows_the_work_page_when_a_job_record_exists(jc, monkeypatch, said, heard):
    p = Player()
    _wire(monkeypatch, p)
    if said.startswith("show your work"):
        assert display_call.work_reshow_heard(said) is True            # the old rule, with or without a job
    display_call._JOBW["job-1"] = {"live": False, "up": True, "dead": False, "t": __import__("time").time()}
    assert display_call.work_reshow_heard(said) is heard, said


def test_no_job_record_no_fill_reshow(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p)
    assert display_call.work_reshow_heard("show me the template being filled") is False


def test_the_reshow_puts_the_work_page_on_the_sheet(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p)
    display_call._JOBW["job-1"] = {"live": False, "up": True, "dead": False, "t": __import__("time").time()}
    display_call._RESHOW["t"] = 0.0
    assert display_call.work_reshow("display that template being filled out", URL, post=p) is True
    assert p.shown[-1]["arguments"]["url"].endswith("/work")


def test_the_done_line_names_the_not_stated_fields_and_the_record_holds_them(jc, monkeypatch):
    p = Player()
    _wire(monkeypatch, p)
    raw, jid, j = _start()
    assert j["line"] == "Done: the summary is filled as a draft, 1 of 4 fields said Not stated (sqft); the checker is on it.", j["line"]
    assert "sqft" in job_chain.facts_for_status(jid) and "NOT STATED" in job_chain.facts_for_status(jid)
    assert "sqft" in j["steps"][2]["result"]


def test_not_stated_names_use_the_template_label_and_cap_at_three():
    r = job_chain.not_stated_names(["a_b", "c", "d", "e", "f"], {"a_b": "Roof Warranty Expiration", "c": "x" * 60})
    assert r["spoken"] == "roof warranty expiration, c, d and 2 more" and len(r["all"]) == 5
