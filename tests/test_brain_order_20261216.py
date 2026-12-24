"""b30 M4: the brain starts after the drawn head is READY (lib/crissa_brain_order). The kit ships no engine: a start command the User
names runs once, after the face's /health says ready, only when the brain does not answer; none named = report only; a brain on
another machine is never started. Kill CRISSA_BRAIN_AFTER_FACE=0."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import crissa_brain_order as B  # noqa: E402

FACE = "http://127.0.0.1:8392"


class World:
    """The drawn head becomes ready at its `ready_at`-th look; the brain answers once `brain_up`."""
    def __init__(self, ready_at=3, brain_up=False):
        self.looks, self.ready_at, self.brain_up, self.events = 0, ready_at, brain_up, []
        self.t = 0.0

    def get(self, url, timeout=3.0):
        if url.endswith("/health"):
            self.looks += 1
            self.events.append("face?")
            return {"ready": self.looks >= self.ready_at}
        if url.endswith("/models"):
            if self.brain_up:
                return {"data": []}
            raise OSError("refused")
        raise AssertionError(url)

    def run(self, argv, timeout):
        self.events.append("RUN " + " ".join(argv))
        self.brain_up = True
        return 0, "my-brain"

    def sleep(self, s):
        self.t += s

    def clock(self):
        return self.t


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.delenv(B.COMMAND_ENV, raising=False)
    monkeypatch.delenv(B.SWITCH_ENV, raising=False)
    (tmp_path / "agent.json").write_text(json.dumps({"url": "http://127.0.0.1:8000/v1", "model": "ops"}))
    return tmp_path


def _go(home, w, face=FACE, **kw):
    return B.order(home, face, env={}, get=w.get, run=w.run, sleep=w.sleep, clock=w.clock, **kw)


def test_the_named_command_runs_only_after_the_face_is_ready(home):
    (home / B.CONFIG_FILE).write_text(json.dumps({"command": ["docker", "start", "my-brain"]}))
    w = World(ready_at=3)
    rec = _go(home, w)
    assert rec["action"] == "started" and w.events == ["face?", "face?", "face?", "RUN docker start my-brain"]


def test_a_brain_already_answering_is_not_started_again(home):
    (home / B.CONFIG_FILE).write_text(json.dumps({"command": "docker start my-brain"}))
    w = World(ready_at=1, brain_up=True)
    rec = _go(home, w)
    assert rec["action"] == "already up" and not any(e.startswith("RUN") for e in w.events)


def test_no_drawn_head_starts_the_brain_at_once(home, monkeypatch):
    monkeypatch.setenv(B.COMMAND_ENV, "docker start my-brain")
    w = World()
    rec = B.order(home, "", get=w.get, run=w.run, sleep=w.sleep, clock=w.clock)
    assert rec["action"] == "started" and w.events == ["RUN docker start my-brain"]


def test_none_named_reports_a_brain_that_was_up_first(home):
    w = World(ready_at=2, brain_up=True)
    rec = _go(home, w)
    assert rec["action"] == "report" and "start the brain after Crissa's face" in rec["words"]
    assert not any(e.startswith("RUN") for e in w.events)
    rec = _go(home, World(ready_at=2, brain_up=False))
    assert rec["action"] == "none"
    rec = _go(home, World(ready_at=1, brain_up=True))                   # both already up (a launcher restart): nothing to say
    assert rec["action"] == "none"


def test_a_brain_on_another_machine_is_never_started(home):
    (home / "agent.json").write_text(json.dumps({"url": "https://api.example.com/v1"}))
    (home / B.CONFIG_FILE).write_text(json.dumps({"command": ["docker", "start", "x"]}))
    w = World(ready_at=1)
    rec = _go(home, w)
    assert rec["action"] == "skipped" and not any(e.startswith("RUN") for e in w.events)


def test_a_face_that_never_gets_ready_still_ends_and_starts_the_brain(home):
    (home / B.CONFIG_FILE).write_text(json.dumps({"command": ["docker", "start", "my-brain"], "wait_face_s": 30}))
    w = World(ready_at=10_000)
    rec = _go(home, w)
    assert rec["face_note"] == "the drawn head was not ready in 30 s" and rec["action"] == "started"
    w = World(ready_at=10_000)
    rec = _go(home, w, face_alive=lambda: False)
    assert rec["face_note"] == "the drawn head stopped before it was ready"


def test_a_failing_or_missing_command_is_said(home):
    (home / B.CONFIG_FILE).write_text(json.dumps({"command": ["no-such-brain-cmd-xyz"]}))
    rec = B.order(home, "", env={}, get=World().get, sleep=lambda s: None)
    assert rec["action"] == "failed" and "not found" in rec["words"]
    rec = B.order(home, "", env={}, get=World().get, run=lambda a, t: (1, "no such container"))
    assert rec["action"] == "failed" and "ended with 1: no such container" in rec["words"]


def test_the_switch_off_does_nothing(home):
    (home / B.CONFIG_FILE).write_text(json.dumps({"command": ["docker", "start", "my-brain"]}))
    w = World(ready_at=1)
    rec = B.order(home, FACE, env={B.SWITCH_ENV: "0"}, get=w.get, run=w.run)
    assert rec["action"] == "off" and w.events == []
    assert B.start_thread(home, FACE, env={B.SWITCH_ENV: "0"}) is None


def test_the_thread_writes_its_record_and_logs(home):
    (home / B.CONFIG_FILE).write_text(json.dumps({"command": ["docker", "start", "my-brain"]}))
    w, said = World(ready_at=1), []
    t = B.start_thread(home, FACE, said.append, env={}, get=w.get, run=w.run, sleep=w.sleep, clock=w.clock)
    t.join(5)
    rec = json.loads((home / "logs" / B.RECORD).read_text())
    assert rec["action"] == "started" and said == ["brain   the brain was started after Crissa's face (docker start my-brain)"]


def test_the_launcher_starts_it_after_ready_and_the_guide_says_how():
    src = (ROOT / "scripts" / "crissa.py").read_text(encoding="utf-8")
    i, j = src.index('_log("ready: the Wall is the screen'), src.index("crissa_brain_order.start_thread(")
    assert i < j < i + 900 and 'face_alive=lambda: g.alive("flashhead")' in src
    guide = (ROOT / "config" / "crissa-public-templates" / "crissa" / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    assert "start it AFTER Crissa's face is ready" in guide and "brain-start.json" in guide
