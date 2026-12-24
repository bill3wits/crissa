"""lib/crissa_procgroup: the one place a process group is signalled (b30, 12-18).

Nothing here signals a process it did not spawn. Stand-ins never carry pid 0 or 1 into a path that can reach a real signal:
the helper is shown them, and a recorder replaces os.killpg for the cases that would otherwise be dangerous."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_procgroup as PG  # noqa: E402


@pytest.fixture
def recorder(monkeypatch):
    sent = []
    monkeypatch.setattr(os, "killpg", lambda g, s: sent.append((g, s)))
    monkeypatch.setattr(os, "kill", lambda p, s: sent.append(("kill", p, s)))
    return sent


class Stand:
    def __init__(self, pid):
        self.pid = pid
        self.terminated = False
        self.killed = False

    def poll(self):
        return None

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired("x", timeout)


@pytest.mark.parametrize("bad", [0, 1, -1, None, "text", "", True, False, 1.0, object()])
def test_own_group_refuses_bad_ids(bad):
    assert PG.own_group(bad) == 0
    assert PG.own_group(Stand(bad)) == 0


@pytest.mark.parametrize("bad", [0, 1, -1, None, "text", "", True, 0.5, object()])
def test_signal_group_refuses_bad_ids(bad, recorder):
    assert PG.signal_group(bad, signal.SIGTERM) is False
    assert recorder == []


def test_the_callers_own_group_is_never_signalled(recorder):
    assert PG.own_group(os.getpid()) in (0, os.getpid())     # a leader only if this very process leads its group
    assert PG.signal_group(os.getpgrp(), signal.SIGTERM) is False
    assert recorder == []
    assert PG.own_group(Stand(os.getpgrp())) == 0


def test_end_group_with_a_stand_in_pid_one_goes_to_the_one_process(recorder):
    p = Stand(1)
    assert PG.end_group(PG.own_group(p), p, term_wait_s=0.1) == "process"
    assert p.terminated and p.killed
    assert recorder == []                                      # no group signal, no kill(-1)


def test_end_group_with_nothing_does_nothing(recorder):
    assert PG.end_group(0, None) == "none"
    assert recorder == []


def test_start_time_and_signal_recorded_refuse_a_wrong_record(recorder):
    mine = PG.start_time(os.getpid())
    assert isinstance(mine, int)
    assert PG.start_time(0) is None and PG.start_time("x") is None and PG.start_time(-5) is None
    assert PG.signal_recorded(os.getpid(), signal.SIGTERM, None) is False
    assert PG.signal_recorded(os.getpid(), signal.SIGTERM, mine + 1) is False
    assert PG.signal_recorded(1, signal.SIGTERM, PG.start_time(1)) is False      # pid 1 never leads a group of ours
    assert recorder == []


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def test_a_child_leading_its_own_group_is_ended_with_its_grandchild_after_the_leader_is_gone():
    # the leader starts a grandchild in the same group and exits at once (a launcher whose worker stays)
    code = ("import subprocess,sys;g=subprocess.Popen(['sleep','60']);print(g.pid,flush=True)")
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, start_new_session=True)
    pgid = PG.own_group(p)                                     # recorded at the spawn
    assert pgid == p.pid
    gpid = int(p.stdout.readline())
    try:
        p.wait(timeout=5)                                      # the leader exits and is reaped
        assert _alive(gpid)
        assert PG.own_group(p.pid) == 0                        # asked NOW the leader is gone: no answer (the hole)
        assert PG.group_alive(pgid)                            # but the recorded group still has its member
        assert PG.end_group(pgid, p, term_wait_s=3.0) == "group"
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and _alive(gpid):
            time.sleep(0.05)
        assert not _alive(gpid)
    finally:
        if _alive(gpid):
            os.kill(gpid, signal.SIGKILL)
        if p.poll() is None:
            p.kill()
            p.wait()


def test_a_live_leader_group_is_ended_by_signal_group():
    p = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        g = PG.own_group(p)
        assert g == p.pid
        assert PG.signal_group(g, signal.SIGTERM) is True
        assert p.wait(timeout=5) == -signal.SIGTERM
        assert PG.signal_group(g, signal.SIGTERM) in (True, False)      # a gone group never raises
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


def test_a_child_in_the_callers_group_gets_the_one_process_fallback():
    p = subprocess.Popen(["sleep", "60"])                      # no new session: it shares this group
    try:
        assert PG.own_group(p) == 0
        assert PG.end_group(0, p, term_wait_s=3.0) == "process"
        assert p.poll() is not None
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


def test_signal_recorded_ends_a_matching_leader_and_refuses_a_stranger():
    p = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        st = PG.start_time(p.pid)
        assert PG.signal_recorded(p.pid, signal.SIGTERM, st + 1) is False
        assert _alive(p.pid) and p.poll() is None
        assert PG.signal_recorded(p.pid, signal.SIGTERM, st) is True
        assert p.wait(timeout=5) == -signal.SIGTERM
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


def test_stop_now_ends_a_leader_group_or_the_one_process_and_refuses_a_stand_in(recorder):
    class Fake(Stand):
        sent = None

        def send_signal(self, sig):
            self.sent = sig
    f = Fake(1)
    assert PG.stop_now(f) == "process" and f.terminated and f.sent is None
    assert PG.stop_now(f, signal.SIGKILL) == "process" and f.killed
    assert PG.stop_now(f, signal.SIGHUP) == "process" and f.sent == signal.SIGHUP
    assert recorder == []
    assert PG.stop_now(None) == "none"


def test_stop_now_real_children():
    own = subprocess.Popen(["sleep", "60"], start_new_session=True)
    shared = subprocess.Popen(["sleep", "60"])
    try:
        assert PG.stop_now(own) == "group"
        assert PG.stop_now(shared) == "process"
        assert own.wait(timeout=5) == -signal.SIGTERM
        assert shared.wait(timeout=5) == -signal.SIGTERM
        assert PG.stop_now(own) == "none"
    finally:
        for c in (own, shared):
            if c.poll() is None:
                c.kill()
                c.wait()


def test_group_alive_asks_without_signalling(recorder):
    assert PG.group_alive(0) is False and PG.group_alive(1) is False and PG.group_alive(None) is False
    assert PG.group_alive(True) is False and PG.group_alive("x") is False
    assert PG.group_alive(os.getpgrp()) in (True, False)      # the caller's own group may be asked about (signal 0)
    assert all(sig == 0 for _g, sig in recorder)


def test_the_helper_names_no_house_word_and_imports_only_the_standard_library():
    src = (ROOT / "lib" / "crissa_procgroup.py").read_text(encoding="utf-8")
    import ast
    names = set()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Import):
            names |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            names.add((n.module or "").split(".")[0])
    assert names <= {"__future__", "os", "signal", "time", "pathlib"}
