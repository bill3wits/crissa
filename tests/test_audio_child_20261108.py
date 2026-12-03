"""G16b (the User 2026-11-08 via 1c): a sound-server client the kit starts dies with the process that started it, and a launcher sweep ends the ones
whose reader is gone. The house's 09-19 lesson: 31 orphaned `pactl subscribe` held 31 of PipeWire's 64 client slots."""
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
import audio_orphans as AO  # noqa: E402
import crissa_audio_child as C  # noqa: E402
import crissa_watch as W  # noqa: E402

needs_setpriv = pytest.mark.skipif(not os.path.exists("/usr/bin/setpriv"), reason="no setpriv here: the plain call is all there is")


def alive(pid: int) -> bool:
    try:
        st = (Path("/proc/%d/stat" % pid).read_text().rsplit(")", 1)[1].split()[0])
    except OSError:
        return False
    return st != "Z"                                    # a zombie is dead; init reaps it


@needs_setpriv
def test_a_bound_client_dies_when_its_parent_is_killed():
    code = ("import sys; sys.path.insert(0, %r); import crissa_audio_child as C, subprocess, time; "
            "p = C.popen(['sleep', '60'], stdout=subprocess.PIPE); print(p.pid, flush=True); time.sleep(60)" % str(ROOT / "lib"))
    parent = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    child = int(parent.stdout.readline())
    try:
        assert alive(child)
        # setpriv arms pdeathsig and then execs the client: kill the parent before that and nothing is armed (the 1.0.23 public CI red,
        # a loaded runner). Wait until the child IS the client, i.e. setpriv has already set the signal.
        for _ in range(100):
            try:
                if Path("/proc/%d/comm" % child).read_text().strip() == "sleep":
                    break
            except OSError:
                break
            time.sleep(0.05)
        parent.send_signal(signal.SIGKILL)               # the parent cannot clean up: only the kernel's pdeathsig can end the child
        parent.wait(5)
        for _ in range(40):
            if not alive(child):
                break
            time.sleep(0.1)
        assert not alive(child)
    finally:
        parent.kill()
        try:
            os.kill(child, signal.SIGKILL)
        except OSError:
            pass


@needs_setpriv
def test_an_unbound_client_would_have_been_orphaned_the_control():
    code = ("import subprocess, time; p = subprocess.Popen(['sleep', '60']); print(p.pid, flush=True); time.sleep(60)")
    parent = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    child = int(parent.stdout.readline())
    try:
        parent.send_signal(signal.SIGKILL)
        parent.wait(5)
        time.sleep(0.5)
        assert alive(child)                              # a plain Popen child outlives its killed parent: the leak
    finally:
        os.kill(child, signal.SIGKILL)


def test_the_kill_switch_and_the_argv(monkeypatch):
    assert C.bound_argv(["pactl", "subscribe"])[-2:] == ["pactl", "subscribe"] or not C.bound()
    if C.bound():
        assert C.bound_argv(["pactl", "subscribe"])[1:3] == ["--pdeathsig", "TERM"]
        assert C.bound_argv(["/usr/bin/setpriv", "--pdeathsig", "TERM", "x"])[0] == "/usr/bin/setpriv"       # never wrapped twice
    monkeypatch.setenv("CRISSA_AUDIO_CHILD_BOUND", "0")
    assert C.bound_argv(["pactl", "subscribe"]) == ["pactl", "subscribe"]


def test_every_long_lived_client_of_the_kit_goes_through_the_helper():
    for rel, needle in (("lib/crissa_window.py", "crissa_audio_child.popen(["), ("lib/crissa_init.py", "crissa_audio_child.popen(["),
                        ("modules/id/crissa_id/house_enroll/mouth_prints.py", "_bound_popen(["),
                        ("modules/presence/crissa_presence/enroll_panel/mouth_prints.py", "_bound_popen(["),
                        ("modules/presence/crissa_presence/enroll_panel/voice_session.py", "cmd = _bound_argv(cmd)"),
                        ("modules/id/crissa_id/house_enroll/voice_session.py", "cmd = _bound_argv(cmd)")):
        t = (ROOT / rel).read_text()
        assert needle in t, rel
    w = (ROOT / "lib" / "crissa_window.py").read_text()
    assert "finally:\n                if proc is not None:\n                    crissa_audio_child.stop(proc)" in w     # and it is ended on every path out of a pass
    assert 'Popen(["pactl", "subscribe"]' not in w


def test_sweep_ends_orphans_names_a_filling_server_once_and_a_dark_one():
    out = []
    rows = [{"pid": 11, "comm": "pactl"}, {"pid": 12, "comm": "pactl"}]
    reaped = []
    AO._NOTE.update(bucket=None, dark=False)
    r = AO.sweep(out.append, scan_fn=lambda: {"orphans": rows}, count_fn=lambda: (50, {"pactl": 31, "parec": 2}),
                 reap_fn=lambda rr: reaped.extend(x["pid"] for x in rr) or [x["pid"] for x in rr], cap=64)
    assert r["ok"] and r["reaped"] == [11, 12] and reaped == [11, 12] and r["orphans"] == [11, 12]
    assert any("ended 2 orphaned audio client" in x for x in out) and any("50 of 64" in x and "pactl x31" in x for x in out)
    n = len(out)
    AO.sweep(out.append, scan_fn=lambda: {"orphans": []}, count_fn=lambda: (50, {}), cap=64)
    assert len(out) == n                                                            # the same bucket is not said again
    AO.sweep(out.append, scan_fn=lambda: {"orphans": []}, count_fn=lambda: (60, {"pactl": 5}), cap=64)
    assert "60 of 64" in out[-1]                                                    # 90 % is said
    out.clear()
    d = AO.sweep(out.append, scan_fn=lambda: {"orphans": []}, count_fn=lambda: (None, {}), cap=64)
    assert d["ok"] is False and "did not answer" in out[0] and "64-client cap" in out[0]
    AO.sweep(out.append, scan_fn=lambda: {"orphans": []}, count_fn=lambda: (None, {}), cap=64)
    assert len(out) == 1                                                            # a dark server is said once, not every pass


def test_reap_off_names_the_orphans_but_ends_none():
    called = []
    AO._NOTE.update(bucket=None, dark=False)
    r = AO.sweep(lambda m: None, reap_on=False, scan_fn=lambda: {"orphans": [{"pid": 5, "comm": "pactl"}]}, count_fn=lambda: (3, {}),
                 reap_fn=lambda rr: called.append(1) or [], cap=64)
    assert called == [] and r["orphans"] == [5] and r["reaped"] == []


def test_the_launchers_tick_sweeps_on_its_interval_and_honours_the_kill_switch(tmp_path, monkeypatch):
    calls, lines = [], []
    monkeypatch.setattr(AO, "sweep", lambda log=print, **kw: calls.append(1))
    monkeypatch.setenv("CRISSA_AUDIO_SWEEP_TEST", "1")
    w = W.Watch({}, None, cfg={"restart": []}, home=tmp_path, log=lines.append, now=lambda: 1000.0)
    w._audio_sweep(1000.0)
    w._audio_sweep(1100.0)                                  # inside the interval: no second sweep
    assert calls == [1]
    w._audio_sweep(1400.0)
    assert calls == [1, 1]
    monkeypatch.setenv("CRISSA_AUDIO_REAP", "0")
    w._audio_sweep(9999.0)
    assert calls == [1, 1]
    monkeypatch.delenv("CRISSA_AUDIO_REAP")
    monkeypatch.delenv("CRISSA_AUDIO_SWEEP_TEST")
    w._audio_sweep(99999.0)                                 # under pytest and not asked for: never a real sweep from a test
    assert calls == [1, 1]
