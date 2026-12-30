"""The launcher's unit watch asks systemd ONCE per pass for every unit (build 31, J3 poll-storm, 2026-12-24).

Before: UnitProc.poll() ran `systemctl is-active <unit>` and then `show -p MainPID` for each unit, twice a second:
75-100 programs a second on the Wall at idle. After: one `show -p ... u1 u2 ...` for all, kept ~2 s. A stand-in runner
counts the programs started; no real systemctl runs."""
from __future__ import annotations

import ast
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_service as S  # noqa: E402

UNITS = ["crissa-%s.service" % n for n in ("stt", "tts", "pocket", "head", "ear", "player")]


class Sd:
    """A systemd stand-in: answers is-active, show -p MainPID --value, show -p Result --value and the batch show."""

    def __init__(self, states=None, results=None):
        self.states = dict(states or {u: "active" for u in UNITS})
        self.results = dict(results or {})
        self.calls = []

    def __call__(self, argv, timeout=30.0):
        self.calls.append(list(argv))
        if argv[:3] == ["systemctl", "--user", "is-active"]:
            st = self.states.get(argv[3], "inactive")
            return (0 if st == "active" else 3), st + "\n", ""
        if argv[:3] == ["systemctl", "--user", "show"] and "--value" in argv:
            u = argv[3]
            if "MainPID" in argv:
                return 0, "4242\n", ""
            return 0, self.results.get(u, "success") + "\n", ""
        if argv[:3] == ["systemctl", "--user", "show"]:
            names = [a for a in argv[3:] if a.endswith(".service")]
            blocks = []
            for u in names:
                blocks.append("Id=%s\nActiveState=%s\nSubState=x\nMainPID=4242\nResult=%s\nExecMainStatus=0\n"
                              % (u, self.states.get(u, "inactive"), self.results.get(u, "success")))
            return 0, "\n".join(blocks), ""
        return 0, "", ""


def _procs(run):
    return [S.UnitProc(u, run, 0) for u in UNITS]


def test_one_program_per_pass_not_two_per_unit(monkeypatch):
    monkeypatch.delenv("CRISSA_UNIT_BATCH_POLL", raising=False)
    run = Sd()
    ps = _procs(run)
    run.calls.clear()
    assert [p.poll() for p in ps] == [None] * len(UNITS)
    assert len(run.calls) == 1, run.calls
    assert run.calls[0][:4] == ["systemctl", "--user", "show", "-p"]
    assert all(u in run.calls[0] for u in UNITS)
    assert all(p.pid == 4242 for p in ps)
    # a second pass inside the kept time asks nothing
    [p.poll() for p in ps]
    assert len(run.calls) == 1


def test_kill_switch_puts_the_per_unit_road_back(monkeypatch):
    monkeypatch.setenv("CRISSA_UNIT_BATCH_POLL", "0")
    run = Sd()
    ps = _procs(run)
    run.calls.clear()
    [p.poll() for p in ps]
    assert len(run.calls) == 2 * len(UNITS)          # is-active + show MainPID, per unit, as before
    assert not any("-p" in c and "Id,ActiveState" in " ".join(c) for c in run.calls)


def test_meaning_of_every_state_is_unchanged(monkeypatch):
    for sw in ("1", "0"):
        monkeypatch.setenv("CRISSA_UNIT_BATCH_POLL", sw)
        for state in ("active", "activating", "reloading", "deactivating"):
            assert S.UnitProc(UNITS[0], Sd({UNITS[0]: state})).poll() is None, (sw, state)
        assert S.UnitProc(UNITS[0], Sd({UNITS[0]: "failed"})).poll() == 1, sw
        clean = S.UnitProc(UNITS[0], Sd({UNITS[0]: "inactive"}, {UNITS[0]: "success"}))
        assert clean.poll() == 0 and clean.stopped_clean, sw
        dirty = S.UnitProc(UNITS[0], Sd({UNITS[0]: "inactive"}, {UNITS[0]: "exit-code"}))
        assert dirty.poll() == 1 and not dirty.stopped_clean, sw      # an inactive unit that did not end clean = a crash, both roads


def test_a_stop_by_the_launcher_is_seen_at_once_not_after_the_kept_time(monkeypatch):
    monkeypatch.delenv("CRISSA_UNIT_BATCH_POLL", raising=False)
    run = Sd()
    p = S.UnitProc(UNITS[0], run, 0)
    assert p.poll() is None

    def stop(argv, timeout=30.0, _o=run.__call__):
        if argv[:3] == ["systemctl", "--user", "stop"]:
            run.states[argv[3]] = "inactive"
        return _o(argv, timeout)
    stop.__dict__.update({})
    p._run = stop
    S._board_for(stop).units.update(S._board_for(run).units)
    p.stop_service()
    assert p.returncode == 0 and p.stopped_clean


def test_unreadable_batch_falls_back_to_the_per_unit_road(monkeypatch):
    monkeypatch.delenv("CRISSA_UNIT_BATCH_POLL", raising=False)
    calls = []

    def run(argv, timeout=30.0):
        calls.append(argv)
        if argv[3] == "-p":
            return 1, "", "boom"
        if argv[2] == "is-active":
            return 3, "failed\n", ""
        return 0, "", ""
    assert S.UnitProc(UNITS[0], run, 0).poll() == 1
    assert any(c[2] == "is-active" for c in calls)


def test_the_kept_answer_expires(monkeypatch):
    monkeypatch.delenv("CRISSA_UNIT_BATCH_POLL", raising=False)
    run = Sd()
    ps = _procs(run)
    b = S._board_for(run)
    run.calls.clear()
    t0 = time.time()
    b.read(UNITS[0], now=t0)
    b.read(UNITS[1], now=t0 + 1.0)
    assert len(run.calls) == 1
    b.read(UNITS[1], now=t0 + 2.5)
    assert len(run.calls) == 2


def _load(path, names, ns):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    keep = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in names)
            or (isinstance(n, ast.Assign) and any(getattr(t, "id", "") in names for t in n.targets))
            or (isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") in names)]
    exec(compile(ast.Module(body=keep, type_ignores=[]), path, "exec"), ns)
    return ns


def test_home_server_keeps_a_show_and_the_panel_keeps_a_row(monkeypatch):
    import os
    import subprocess
    ran = []

    class R:
        stdout = "ActiveState=active\n"
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: (ran.append(cmd), R())[1])
    ns = _load("scripts/voiceonly-home-server.py", {"_sysctl_cache", "_sysctl_ttl", "_systemctl", "_rows"},
               {"os": os, "time": time, "subprocess": subprocess, "_rows": None})
    ns["_rows"] = None
    for _ in range(5):
        ns["_systemctl"](["show", "x.service", "-p", "ActiveState"], "user")
    assert len(ran) == 1
    ns["_sysctl_cache"].clear()
    ns["_systemctl"](["show", "x.service", "-p", "ActiveState"], "user")
    assert len(ran) == 2
    ns["_systemctl"](["restart", "x.service"], "user")
    ns["_systemctl"](["restart", "x.service"], "user")
    assert len(ran) == 4                                   # an action is never kept
    monkeypatch.setenv("CRISSA_HOME_SYSTEMCTL_CACHE_S", "0")
    ns["_systemctl"](["show", "x.service", "-p", "ActiveState"], "user")
    ns["_systemctl"](["show", "x.service", "-p", "ActiveState"], "user")
    assert len(ran) == 6

    n = []
    pns = _load("scripts/crissa-panel-server.py", {"_unit_status_cache", "unit_status_ttl", "unit_status"},
                {"os": os, "time": time, "_unit_status_uncached": lambda name, hint="": (n.append(name), {"unit": name})[1]})
    monkeypatch.delenv("CRISSA_PANEL_UNIT_CACHE_S", raising=False)
    for _ in range(4):
        pns["unit_status"]("ops", "user")
    assert len(n) == 1
    monkeypatch.setenv("CRISSA_PANEL_UNIT_CACHE_S", "0")
    pns["unit_status"]("ops", "user")
    assert len(n) == 2
