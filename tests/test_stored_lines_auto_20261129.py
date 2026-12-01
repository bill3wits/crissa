"""Her stored lines drawn on any install (integrator for foreman ff, 2026-11-29): without a caller, "Hang on for me." and
"Okay, thanks." never exist, so the launcher's periodic loop runs scripts/flashhead-stored-lines.py itself.

CRISSA_STORED_LINES_AUTO=1 (default 0 = today: nothing runs): once the drawing service's /health answers ready, with
nothing in hand and idle_s of 60 or more, the launcher runs the tool's `check`, then `make` while a line is missing or stale;
at most one attempt every 5 minutes, never two tool runs at once; a make that exits 3 (busy) is tried at the next attempt;
one log line per attempt. The launcher has no signal of its own that someone is talking with her: the service's idle_s
(no chunk drawn for 60 s) stands for it. Fake service, fake tool, fake clock: no process starts."""
from __future__ import annotations

import argparse  # noqa: F401
import importlib.util
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def z():
    keep = dict(os.environ)
    try:
        spec = importlib.util.spec_from_file_location("crissa_launcher_stored_auto", ROOT / "scripts" / "crissa.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    finally:
        os.environ.clear()
        os.environ.update(keep)
    return m


class G:
    def __init__(self, alive=True):
        self._alive = alive

    def alive(self, name):
        return self._alive and name == "flashhead"

    def going_down(self):
        return False


class Proc:
    def __init__(self, rc):
        self.rc, self.done = rc, False

    def poll(self):
        return self.rc if self.done else None


class World:
    def __init__(self, health=None, rcs=None):
        self.health = dict({"ready": True, "in_hand": [], "idle_s": 120.0}, **(health or {}))
        self.rcs = list(rcs or [])
        self.runs, self.logs, self.procs, self.envs = [], [], [], []

    def http(self, url, timeout=2.0):
        if self.health is None:
            raise OSError("refused")
        return dict(self.health)

    def popen(self, argv, **kw):
        self.runs.append([a for a in argv if a in ("check", "make")][0])
        self.envs.append(kw.get("env"))
        p = Proc(self.rcs.pop(0) if self.rcs else 0)
        self.procs.append(p)
        return p

    def finish(self):
        for p in self.procs:
            p.done = True


def _pass(z, w, state, now, g=None, tmp=None):
    return z.stored_lines_pass(g or G(), tmp, state, now=now, http=w.http, popen=w.popen, log=w.logs.append)


def test_off_runs_nothing(z, tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_STORED_LINES_AUTO", raising=False)
    w = World()
    assert _pass(z, w, {}, 1000.0, tmp=tmp_path) == "" and w.runs == []


def test_check_then_make_when_a_line_is_missing_and_one_log_line_per_attempt(z, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_STORED_LINES_AUTO", "1")
    w, st = World(rcs=[1, 0]), {}
    _pass(z, w, st, 1000.0, tmp=tmp_path)
    assert w.runs == ["check"]
    _pass(z, w, st, 1001.0, tmp=tmp_path)            # the check still runs: never two at once
    assert w.runs == ["check"]
    w.finish()
    _pass(z, w, st, 1002.0, tmp=tmp_path)            # a line missing: make, at once, in the same attempt
    assert w.runs == ["check", "make"]
    w.finish()
    _pass(z, w, st, 1003.0, tmp=tmp_path)
    assert len([m for m in w.logs if m.startswith("stored lines:")]) == 1 and "made" in w.logs[-1]


def test_all_valid_is_checked_and_nothing_made(z, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_STORED_LINES_AUTO", "1")
    w, st = World(rcs=[0]), {}
    _pass(z, w, st, 1000.0, tmp=tmp_path)
    w.finish()
    _pass(z, w, st, 1001.0, tmp=tmp_path)
    assert w.runs == ["check"] and "valid" in w.logs[-1]


def test_at_most_one_attempt_every_five_minutes_and_a_busy_make_is_tried_later(z, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_STORED_LINES_AUTO", "1")
    w, st = World(rcs=[1, 3, 1, 0]), {}
    for t in (1000.0, 1001.0, 1002.0):
        _pass(z, w, st, t, tmp=tmp_path)
        w.finish()
    assert w.runs == ["check", "make"] and "busy" in w.logs[-1]
    _pass(z, w, st, 1000.0 + 299.0, tmp=tmp_path)    # inside the 5 minutes: nothing
    assert w.runs == ["check", "make"]
    _pass(z, w, st, 1000.0 + 301.0, tmp=tmp_path)    # the next attempt
    assert w.runs == ["check", "make", "check"]


@pytest.mark.parametrize("health", [{"idle_s": 30.0}, {"in_hand": ["r1-p2"]}, {"ready": False}, None])
def test_never_while_the_drawing_service_is_busy_or_down(z, tmp_path, monkeypatch, health):
    monkeypatch.setenv("CRISSA_STORED_LINES_AUTO", "1")
    w = World(health=health or {})
    if health is None:
        w.health = None
    _pass(z, w, {}, 1000.0, tmp=tmp_path)
    assert w.runs == []


def test_no_drawn_head_lane_runs_nothing(z, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_STORED_LINES_AUTO", "1")
    w = World()
    _pass(z, w, {}, 1000.0, g=G(alive=False), tmp=tmp_path)
    assert w.runs == []


def test_the_loop_calls_it():
    src = (ROOT / "scripts" / "crissa.py").read_text(encoding="utf-8")
    i = src.index("voice_demand_pass(g, crissa_home.HOME, demand_state)")
    assert "stored_lines_pass(g, crissa_home.HOME, stored_state)" in src[i:i + 600]


# ---- the gate's start (pre-check B, 11-29 09:42-09:50: the hook never ran on an idle scratch kit) -------------------------
class LiveG(G):
    """The launcher's Group in PROCESS mode (the gate starts scripts/crissa.py by hand): the lane is a Popen in procs."""

    def __init__(self):
        super().__init__(True)
        self.procs = {"flashhead": Proc(None)}

    def alive(self, name):
        p = self.procs.get(name)
        return p is not None and p.poll() is None


def test_a_service_that_has_drawn_nothing_since_its_start_is_idle(z, tmp_path, monkeypatch):
    """The scratch kit's service came up at 09:42:32 and drew nothing: its /health says idle_s None (no chunk yet), which
    the hook read as 'does not say' and skipped, silently, for 454 s."""
    monkeypatch.setenv("CRISSA_STORED_LINES_AUTO", "1")
    w = World(health={"idle_s": None})
    _pass(z, w, {}, 1000.0, g=LiveG(), tmp=tmp_path)
    assert w.runs == ["check"]


def test_the_tool_is_handed_this_kits_own_service_address(z, tmp_path, monkeypatch):
    """The tool read service.json's port (8392 = HIS live Wall's service) on a kit run with a port offset: the hook hands it
    the address the launcher itself uses (the port table with this kit's offset), as HOUSE_FLASHHEAD_URL."""
    monkeypatch.setenv("CRISSA_STORED_LINES_AUTO", "1")
    monkeypatch.setenv("CRISSA_PORT_OFFSET", "1300")
    monkeypatch.delenv("CRISSA_PORT_FLASHHEAD", raising=False)
    import crissa_ports
    want = "http://127.0.0.1:%d" % crissa_ports.port("flashhead")
    assert want.endswith(":9692")
    w, st = World(rcs=[1, 0]), {}
    _pass(z, w, st, 1000.0, g=LiveG(), tmp=tmp_path)
    w.finish()
    _pass(z, w, st, 1001.0, g=LiveG(), tmp=tmp_path)
    assert w.runs == ["check", "make"]
    assert all(e is not None and e.get("HOUSE_FLASHHEAD_URL") == want for e in w.envs), w.envs
    assert w.envs[0].get("CRISSA_PORT_OFFSET") == "1300"               # the rest of the launcher's env goes with it


def test_a_due_attempt_that_is_not_idle_says_why_once_every_five_minutes(z, tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_STORED_LINES_AUTO", "1")
    w, st = World(health={"in_hand": ["r1-p1"]}), {}
    for t in (1000.0, 1000.5, 1001.0, 1200.0):
        _pass(z, w, st, t, g=LiveG(), tmp=tmp_path)
    assert w.runs == [] and len([m for m in w.logs if "not now" in m]) == 1
    _pass(z, w, st, 1301.0, g=LiveG(), tmp=tmp_path)
    assert len([m for m in w.logs if "not now" in m]) == 2
