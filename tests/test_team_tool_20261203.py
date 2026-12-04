"""Her team tool (modules/ear/crissa_bridge/team.py, dark: CRISSA_TEAM=1; foreman 02, 2026-12-03): three verbs (file /
state / result); a job is filed and answered AT ONCE and runs on its own; a finished job leaves result.txt and ONE line
for her to say, said only when she is idle. A fake `openmausbot` stands in for the backend: no model, no server, no
sound."""
from __future__ import annotations

import json
import os
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from crissa_bridge import team  # noqa: E402

FAKE = '''#!%s
import json, os, sys, time
a = sys.argv[1:]
open(os.path.join(os.getcwd(), "argv.json"), "w").write(json.dumps({"argv": a, "url": os.environ.get("OPENMAUSBOT_URL")}))
mode = os.environ.get("FAKE_MODE", "ok")
time.sleep(float(os.environ.get("FAKE_S", "0.6")))
if mode == "ok":
    print(json.dumps({"state": "completed", "reply": {"text": "Tides rise and fall twice a day.", "files": []}}))
    sys.exit(0)
if mode == "stopped":
    print(json.dumps({"state": "cancelled", "reply": None}))
    sys.exit(1)
sys.stderr.write('{"event":"job","state":"failed","reason":"Lead\\'s work ended as provider_error"}\\n')
print(json.dumps({"state": "failed", "reply": None}))
sys.exit(1)
''' % sys.executable


@pytest.fixture
def world(tmp_path, monkeypatch):
    fake = tmp_path / "openmausbot"
    fake.write_text(FAKE)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(team, "ROOT", tmp_path / "team")
    monkeypatch.setattr(team, "JOBS", tmp_path / "team" / "jobs")
    monkeypatch.setattr(team, "SAID", tmp_path / "team" / "said.json")
    monkeypatch.setenv("CRISSA_TEAM", "1")
    monkeypatch.setenv("CRISSA_TEAM_CMD", str(fake))
    monkeypatch.setenv("CRISSA_TEAM_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("FAKE_MODE", "ok")
    monkeypatch.setenv("FAKE_S", "0.6")
    return tmp_path


def _wait(pred, s=10.0):
    end = time.time() + s
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def test_dark_by_default(monkeypatch):
    monkeypatch.delenv("CRISSA_TEAM", raising=False)
    monkeypatch.setenv("CRISSA_TEAM_URL", "http://127.0.0.1:9")
    assert team.tools() == [] and not team.handles("team")
    monkeypatch.setenv("CRISSA_TEAM", "1")
    assert team.tools()[0]["function"]["name"] == "team" and team.handles("team")


def test_no_team_server_named_no_tool_and_no_job(world, monkeypatch):
    """12-03: no default address (the old default was a proof server's port, and the loopback guard refused it)."""
    monkeypatch.delenv("CRISSA_TEAM_URL", raising=False)
    assert team.tools() == []
    assert team.run("team", {"verb": "file", "job": "x"}) == "NOT DONE: no team server is named here (CRISSA_TEAM_URL)"


def test_a_job_is_filed_at_once_and_settles_with_its_result(world):
    t0 = time.time()
    said = team.run("team", {"verb": "file", "job": "One sentence about tides.", "title": "Tides"})
    assert time.time() - t0 < 0.5 and said.startswith("FILED") and "Tides" in said    # never holds her turn
    assert "running" in team.state()
    assert team.next_line() is None                                                    # nothing to say yet
    d = team._dirs()[0]
    assert _wait(lambda: team.settle(d).get("state") == "completed")
    assert (d / "result.txt").read_text().strip() == "Tides rise and fall twice a day."
    assert team.next_line() == (d.name, "The team finished Tides.")
    got = json.loads((d / "argv.json").read_text())
    a = got["argv"]
    assert got["url"] == "http://127.0.0.1:9" and a[:3] == ["run", "Lead", "--task"]
    assert a[a.index("--on-input") + 1] == "stop" and a[a.index("--export") + 1] == str(d / "export")
    assert a[a.index("--message-file") + 1] == str(d / "ask.txt")
    assert "One sentence about tides." in (d / "ask.txt").read_text()
    assert team.run("team", {"verb": "result"}).startswith("Result of Tides: Tides rise")
    assert team.next_line() is None                                                    # he has it: no extra line


def test_a_failed_job_says_so(world, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "fail")
    team.file_job("Something.", "Bad one")
    d = team._dirs()[0]
    assert _wait(lambda: team.settle(d).get("state") == "failed")
    assert "provider_error" in team.state() and team.next_line()[1] == "The team could not finish Bad one."
    assert team.result(d.name).startswith("Team jobs: Bad one")                        # no result: its state


def test_a_stopped_job_is_refused(world, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "stopped")
    team.file_job("Needs a sign-in.", "Stopped one")
    d = team._dirs()[0]
    assert _wait(lambda: team.settle(d).get("state") == "refused")
    assert team.next_line()[1].startswith("The team stopped Stopped one")


def test_at_most_two_at_once(world, monkeypatch):
    monkeypatch.setenv("FAKE_S", "3")
    assert team.file_job("a", "A").startswith("FILED")
    time.sleep(1.1)                                       # a new second, a new job id
    assert team.file_job("b", "B").startswith("FILED")
    assert team.file_job("c", "C").startswith("NOT DONE: 2 team jobs are already running")


def test_a_job_left_by_a_restart_settles_from_its_files(world):
    d = team.JOBS / "20261203-080000-left"
    d.mkdir(parents=True)
    team._write(d, {"id": d.name, "title": "Left", "state": "running", "pid": 999999999, "filed_at": time.time()})
    (d / "run.json").write_text(json.dumps({"state": "completed", "reply": {"text": "done after all"}}))
    assert team.settle(d)["state"] == "completed" and "Result of Left: done after all" in team.result(d.name)


def test_nothing_to_file_and_no_backend(world, monkeypatch):
    assert team.run("team", {"verb": "file", "job": ""}).startswith("NOT DONE")
    assert team.run("team", {"verb": "file", "job": "x" * 4001}).startswith("NOT DONE")
    assert team.run("team", {"verb": "dance"}).startswith("NOT DONE")
    monkeypatch.setenv("CRISSA_TEAM_CMD", str(world / "nothing-here"))
    assert team.run("team", {"verb": "file", "job": "x"}) == "NOT DONE: no team is installed here"


def test_the_line_is_said_once_and_only_when_idle(world):
    team.file_job("One sentence.", "Quiet one")
    d = team._dirs()[0]
    assert _wait(lambda: team.settle(d).get("state") == "completed")
    idle, spoken, stop = {"v": False}, [], threading.Event()
    th = threading.Thread(target=team.announcer, args=(lambda: idle["v"], spoken.append),
                          kwargs={"every_s": 0.05, "quiet_s": 0.3, "stop": stop}, daemon=True)
    th.start()
    time.sleep(0.6)
    assert spoken == []                                   # she is busy: kept
    idle["v"] = True
    assert _wait(lambda: spoken == ["The team finished Quiet one."], 3)
    time.sleep(0.5)
    stop.set()
    assert spoken == ["The team finished Quiet one."]     # once


def test_the_bridge_runs_team_calls_itself(monkeypatch):
    from crissa_bridge import display_call
    monkeypatch.setenv("CRISSA_TEAM", "1")
    monkeypatch.setattr(team, "run", lambda name, args: "FILED %s" % args.get("title"))
    c = display_call.Calls()
    c.fold([{"index": 0, "id": "t0", "function": {"name": "team", "arguments": json.dumps({"verb": "file", "job": "x",
                                                                                            "title": "T"})}}])
    ran = display_call.run(c, "http://127.0.0.1:9", post=lambda *a, **k: pytest.fail("not the conductor"))
    assert ran[0]["result"] == "FILED T"
    from crissa_bridge import own_tools
    assert "team (" in own_tools.tools_paragraph(["team"])
