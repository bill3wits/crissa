"""THE PRE-FILL'S PICK WAIT ENDS WHEN ITS OWNER IS GONE (build 31, 2026-12-24).

lib/wall_ascii_disk.py wait_for_pick held a first Setup's build for ever when the process that started the pre-fill had
ended (a restarted player). It now takes the same `_owner_gone` check the calm start and the pump already use: the wait
ends, the child logs one line and ends. A living owner changes nothing; the kill is the one that already governs the
owner check (HOUSE_WALL_FILM_STEADY_START=0).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    try:
        return Path("/proc/%d/stat" % pid).read_text().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


def test_wait_ends_when_stop_says_owner_gone(monkeypatch):
    import wall_ascii_disk as D
    import crissa_build
    monkeypatch.setattr(crissa_build, "density_wait", lambda home=None, **k: "card")
    calls = {"n": 0}

    def stop():
        calls["n"] += 1
        return calls["n"] >= 3
    lines = []
    out = D.wait_for_pick("/nowhere", "x", lines.append, sleep=lambda s: None, stop=stop)
    assert out == "owner gone"
    assert any("is gone" in l for l in lines)


def test_wait_without_stop_or_with_living_owner_is_as_before(monkeypatch):
    import wall_ascii_disk as D
    import crissa_build
    seq = iter(["card", "card", ""])
    monkeypatch.setattr(crissa_build, "density_wait", lambda home=None, **k: next(seq))
    assert D.wait_for_pick("/nowhere", "x", lambda *_: None, sleep=lambda s: None, stop=lambda: False) == "answered"


def test_a_real_child_whose_owner_ends_ends_within_seconds(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / "init-run.json").write_text(json.dumps({"status": "running"}))   # a Setup running, no card answer: waits
    spec = {"player": "http://127.0.0.1:9", "root": str(tmp_path / "root"), "dir": str(tmp_path / "root" / "look"),
            "home": str(home), "pack": str(ROOT)}
    # the owner: a process that starts the child, prints its pid, then waits to be ended by the test
    owner_src = (
        "import subprocess,sys,time,json\n"
        "p=subprocess.Popen([sys.executable,%r,'--prefill',json.dumps(dict(%r,owner_pid=__import__('os').getpid()))],"
        "stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
        "print(p.pid,flush=True)\n"
        "time.sleep(120)\n" % (str(ROOT / "lib" / "wall_ascii_disk.py"), spec))
    env = dict(os.environ, CRISSA_HOME=str(home), HOME=str(tmp_path), HOUSE_WALL_ASCII_PREFILL_CALM_START="0")
    owner = subprocess.Popen([sys.executable, "-c", owner_src], stdout=subprocess.PIPE, text=True, env=env)
    child = 0
    try:
        child = int(owner.stdout.readline())
        time.sleep(3)
        assert _alive(child), "the child should be waiting for the card"
        owner.kill()
        owner.wait(timeout=10)
        deadline = time.monotonic() + 8
        while _alive(child) and time.monotonic() < deadline:
            time.sleep(0.2)
        assert not _alive(child), "the child outlived its owner"
    finally:
        if owner.poll() is None:
            owner.kill()
            owner.wait(timeout=10)
        if child and _alive(child):
            try:
                os.kill(child, 9)       # a pid this test started
            except OSError:
                pass
