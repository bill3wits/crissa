"""His Wall 2026-11-28 07:41:55-07:42:01: Face only closed the Wall (its unit stopped clean); six seconds later his Open the
Wall cleared the close and asked for a start; the watch's tick fell between the cleared close and the unit's start, read
the old clean stop as a new close on purpose, and wrote "closed: its unit was stopped (systemctl stop)" again - the Wall
ran while every reader took it for closed (her --window path opened her browser Wall at 07:42:31; the next start would
hold the Wall). lib/crissa_watch: the person's open is stamped; for OPEN_GRACE_S a lane found down is a start on its way;
a close the watch wrote itself on a lane that runs is cleared. Kill CRISSA_WATCH_OPEN_GRACE=0."""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_home  # noqa: E402
import crissa_watch as WT  # noqa: E402


class _Unit:
    """A user unit stopped on purpose (systemd Result=success), as lib/crissa_service.UnitProc reads it."""

    def __init__(self, alive=True):
        self.alive = alive
        self.stopped_clean = not alive
        self.returncode = None if alive else 0

    def poll(self):
        return None if self.alive else self.returncode


class Group:
    def __init__(self):
        self.procs = {"wall": _Unit(alive=False)}
        self.spawned = []
        self.table = types.SimpleNamespace(exited=lambda *a, **k: None)

    def alive(self, name):
        return self.procs[name].alive

    def spawn(self, name, argv, env, port=None):
        self.spawned.append(name)
        self.procs[name] = _Unit(alive=True)


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    monkeypatch.delenv("CRISSA_WATCH_OPEN_GRACE", raising=False)
    return tmp_path


def _watch(home, g):
    cfg = dict(WT.FALLBACK, restart=["wall"], closable=["wall"], backoff_s=[0], health={})
    return WT.Watch({"wall": {"argv": ["x"], "env": {}, "port": None}}, g, cfg=cfg, home=home, log=lambda m: None)


def _his_morning(home, g, w):
    WT.set_closed("wall", True, by="Face only", home=home)    # 07:41:55 Face only: recorded, then its unit stops
    w.tick()                                                   # 07:41:59 the watch: closed by you (Face only)
    assert w.st["wall"]["state"] == "closed"
    WT.set_closed("wall", False, home=home)                    # 07:42:01 Open the Wall: the close cleared ...
    w.tick()                                                   # ... the watch's tick BEFORE the unit is up


def test_his_open_is_not_undone_by_the_old_stop(home):
    g = Group()
    w = _watch(home, g)
    _his_morning(home, g, w)
    assert WT.closed(home, "wall") == {}, "the Wall he just opened is not written closed again"
    g.procs["wall"] = _Unit(alive=True)                        # the launcher's start lands
    w.tick()
    assert WT.closed(home, "wall") == {} and w.st["wall"]["state"] == "up"
    assert g.spawned == [], "the watch did not start a second copy over the launcher's start"


def test_todays_behaviour_with_the_kill(home, monkeypatch):
    monkeypatch.setenv("CRISSA_WATCH_OPEN_GRACE", "0")
    g = Group()
    w = _watch(home, g)
    _his_morning(home, g, w)
    assert WT.closed(home, "wall").get("by") == "its unit was stopped (systemctl stop)", "the fault, with the kill"


def test_a_close_the_watch_wrote_on_a_running_wall_is_cleared(home):
    g = Group()
    g.procs["wall"] = _Unit(alive=True)
    w = _watch(home, g)
    WT.set_closed("wall", True, by="its unit was stopped (systemctl stop)", home=home)   # his file right now
    w.tick()
    assert WT.closed(home, "wall") == {}


def test_his_own_close_is_never_cleared_by_the_watch(home):
    g = Group()
    g.procs["wall"] = _Unit(alive=True)
    w = _watch(home, g)
    WT.set_closed("wall", True, by="Face only", home=home)
    w.tick()
    assert WT.closed(home, "wall").get("by") == "Face only"


def test_a_stop_by_hand_long_after_an_open_still_holds(home, monkeypatch):
    g = Group()
    w = _watch(home, g)
    WT.set_closed("wall", False, home=home)
    t0 = WT.time.time()
    monkeypatch.setattr(WT.time, "time", lambda: t0 + WT.OPEN_GRACE_S + 5)
    w.now = lambda: t0 + WT.OPEN_GRACE_S + 5
    w.tick()
    assert WT.closed(home, "wall").get("by") == "its unit was stopped (systemctl stop)", \
        "the 10-10 rule: a Wall stopped on purpose stays closed"


def test_the_stamp_keeps_the_files_other_keys(home):
    WT.set_closed(WT.AGENT, False, home=home)
    WT.set_closed("wall", True, by="Ctrl+Q", home=home)
    d = WT._read(WT.closed_path(home))
    assert d["lanes"]["wall"]["by"] == "Ctrl+Q" and d.get(WT.AGENT_OPENED) and "agent" in d.get(WT.OPENED, {})
    assert WT.opened_recently(home, "agent") and not WT.opened_recently(home, "wall")
