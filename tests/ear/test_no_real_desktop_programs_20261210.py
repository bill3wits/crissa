"""The ear fence (12-10): a house command must not start a real program during a test.

The starters are pointed at a scratch script that only writes a marker file, so this file itself never opens a
browser or touches the machine. real_spawn cases prove the fault exists without the fence."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from crissa_bridge import house_commands as hc
from crissa_ear import display_surface as ds

from . import conftest as fence


def _scratch(tmp_path: Path, name: str = "mark.sh") -> tuple[Path, Path]:
    marker = tmp_path / "marker.txt"
    script = tmp_path / name
    script.write_text('#!/bin/bash\necho "$@" >> "%s"\n' % marker)
    return script, marker


def _wait_marker(marker: Path, secs: float = 3.0) -> bool:
    end = time.time() + secs
    while time.time() < end:
        if marker.exists():
            return True
        time.sleep(0.05)
    return False


def _aim(monkeypatch, tmp_path):
    script, marker = _scratch(tmp_path)
    monkeypatch.setattr(hc, "pack_script", lambda name: script)
    monkeypatch.setattr(hc, "SYSTEM_SCRIPT", script)
    monkeypatch.setattr(hc, "HOME", tmp_path)
    (tmp_path / "logs").mkdir(exist_ok=True)
    return script, marker


@pytest.mark.real_spawn
def test_fault_exists_without_fence(tmp_path, monkeypatch):
    """Fence off: the two starters really run the scratch script (this is what opened Brave)."""
    _, marker = _aim(monkeypatch, tmp_path)
    hc._shell_cdp("hybrid")
    assert _wait_marker(marker)
    assert "hybrid" in marker.read_text()
    marker.unlink()
    hc._run_system("system-off")
    assert _wait_marker(marker)
    assert "system-off" in marker.read_text()


def test_shell_cdp_starts_nothing_under_fence(tmp_path, monkeypatch):
    _, marker = _aim(monkeypatch, tmp_path)
    hc._shell_cdp("hybrid")
    hc._shell_cdp("voice-only")
    time.sleep(0.4)
    assert not marker.exists()
    assert [c["args"][2] for c in fence.FENCED_SPAWNS] == ["hybrid", "voice-only"]


def test_run_system_starts_nothing_under_fence(tmp_path, monkeypatch):
    _, marker = _aim(monkeypatch, tmp_path)
    hc._run_system("system-reboot")
    time.sleep(0.4)
    assert not marker.exists()
    assert fence.FENCED_SPAWNS and fence.FENCED_SPAWNS[0]["args"][-1] == "system-reboot"


def test_display_surface_starts_nothing_under_fence(tmp_path, monkeypatch):
    script, marker = _scratch(tmp_path, "crissa-display")
    monkeypatch.setattr(ds, "CRISSA_DISPLAY", script)
    monkeypatch.setattr(ds, "cdp_up", lambda *a, **k: False)
    monkeypatch.setattr(ds.time, "sleep", lambda *_: None)
    try:
        ds.ensure_on()
    except Exception:
        pass
    time.sleep(0.4)
    assert not marker.exists()
    assert fence.FENCED_SPAWNS


def test_a_tests_own_popen_fake_still_wins(tmp_path, monkeypatch):
    _, marker = _aim(monkeypatch, tmp_path)
    seen = []
    monkeypatch.setattr(hc.subprocess, "Popen", lambda *a, **k: seen.append(a[0]))
    hc._shell_cdp("hybrid")
    assert seen and seen[0][-1] == "hybrid"
    assert not fence.FENCED_SPAWNS and not marker.exists()
