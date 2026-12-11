"""tests/ear: the ear module's two packages (modules/ear/crissa_ear, crissa_bridge), ported from the house's
rail-stt (22 files) and rail-voice (34 files) suites on 2026-10-09.

The packages are imported from modules/ear, and every test runs against a scratch state home (CRISSA_HOME): the
ear writes its logs, banks and flags there, never into the tree or the developer's own home. The house's
parked occupancy tests stay skipped under the same names.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MOD = ROOT / "modules" / "ear"
if str(MOD) not in sys.path:
    sys.path.insert(0, str(MOD))
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))
_HOME = Path(tempfile.mkdtemp(prefix="crissa-ear-tests-"))
os.environ["CRISSA_HOME"] = str(_HOME)
os.environ.setdefault("RAIL_STT_TURN_JSONL", "0")

_OCCUPANCY_PARKED = {
    "test_visitor_today_can_name_turn",
    "test_sole_present",
    "test_sole_present_stale_but_certain",
    "test_sole_present_stale_uncertain_provisional",
    "test_sole_present_beats_off_roster_mention",
    "test_in_room_name_when_multi",
    "test_ambiguous_two_names",
    "test_voice_emb_fills_unknown_slot",
    "test_vocative_fills_unknown_slot",
    "test_voice_off_named_room_still_allows_sole",
    "test_short_clip_skips_voice_stamp",
    "test_voice_emb_vs_sole_among_present",
    "test_empty_room_no_world_voice_stamp",
    "test_asnorm_shadow_fields_present_when_enabled",
    "test_asnorm_does_not_affect_live_gating",
    "test_asnorm_would_stamp_uses_threshold",
    "test_face_speaker_skipped_on_scenery_lock",
}


def pytest_collection_modifyitems(items):
    skip = pytest.mark.skip(reason="occupancy roster parked; stamp is bank+visor")
    for item in items:
        if item.name in _OCCUPANCY_PARKED:
            item.add_marker(skip)


# ---------------------------------------------------------------------------------------------------------------
# THE FENCE (build 28, 2026-12-10): no ear test may start a real program detached.
# Found 12-10: tests/ear/bridge/test_no_inject.py reached house_commands._shell_cdp, which runs
# `bash scripts/crissa-display hybrid` with start_new_session=True: a real Brave window stayed open on the owner's
# screen for an hour. `_run_system` (lock / sleep / restart of the machine) and display_surface.ensure_on start
# programs the same way. During every ear test the `subprocess` name inside those two modules is a shim whose
# Popen records the call and starts nothing, UNLESS the test itself patched subprocess.Popen (then the test's fake
# is called, so tests that assert on a fake keep working). Everything else passes through to the real module.
# A test that truly needs a real spawn marks itself @pytest.mark.real_spawn.
# ---------------------------------------------------------------------------------------------------------------
import subprocess as _subprocess  # noqa: E402

_REAL_POPEN = _subprocess.Popen
FENCED_SPAWNS: list = []
_FENCED_MODULES = ("crissa_bridge.house_commands", "crissa_ear.display_surface")


class _FakeProc:
    pid = 0
    returncode = 0
    stdin = stdout = stderr = None

    def __init__(self, args=None, **kw):
        self.args = args

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0

    def communicate(self, *a, **k):
        return (b"", b"")

    def terminate(self):
        pass

    kill = terminate


class _SubprocessShim:
    """Looks like the subprocess module; Popen starts nothing unless the test patched it."""

    def __getattr__(self, name):
        return getattr(_subprocess, name)

    def Popen(self, *args, **kw):  # noqa: N802
        if _subprocess.Popen is not _REAL_POPEN:
            return _subprocess.Popen(*args, **kw)
        FENCED_SPAWNS.append({"args": args[0] if args else kw.get("args"), "kw": dict(kw)})
        return _FakeProc(*args, **kw)


def pytest_configure(config):
    config.addinivalue_line("markers", "real_spawn: this ear test needs the fence off (a real program is started)")


@pytest.fixture(autouse=True)
def _no_real_desktop_programs(request, monkeypatch):
    FENCED_SPAWNS.clear()
    if request.node.get_closest_marker("real_spawn"):
        yield FENCED_SPAWNS
        return
    import importlib

    shim = _SubprocessShim()
    for name in _FENCED_MODULES:
        try:
            mod = importlib.import_module(name)
        except Exception:
            continue
        monkeypatch.setattr(mod, "subprocess", shim, raising=False)
    yield FENCED_SPAWNS
