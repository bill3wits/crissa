"""Fault 3 seen live 12-05: he closed the kit's Wall at 06:34:14 (his desk is the house's Qt glass), ran Setup from the
panel, and at its end (06:42:37) the launcher's setup_end_pass cleared his close and started the Tk Wall beside his
glass. A close older than the Setup run is the owner's and stays (scripts/crissa.py, CRISSA_SETUP_KEEPS_OWNER_CLOSE)."""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_home  # noqa: E402
import crissa_watch as WT  # noqa: E402


@pytest.fixture
def L(monkeypatch, tmp_path):
    monkeypatch.setattr(crissa_home, "is_house", lambda manifest=None: False)
    spec = importlib.util.spec_from_file_location("crissa_launcher_f3", ROOT / "scripts" / "crissa.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "_log", lambda *a, **k: None)
    mod.LATE_LANES.clear()
    mod.LATE_LANES["wall"] = {"argv": ["wall"], "env": {}, "port": None}
    return mod


class G:
    def __init__(self):
        self.procs, self.specs, self.spawned = {}, {}, []

    def alive(self, name):
        return name in self.procs

    def spawn(self, name, argv, env, port=None):
        self.spawned.append((name, argv))
        self.procs[name] = object()


def _close_at(home, t):
    WT.set_closed("wall", True, by="its unit was stopped (systemctl stop)", home=home)
    p = WT.closed_path(home)
    d = json.loads(p.read_text())
    d["lanes"]["wall"]["at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(t))
    p.write_text(json.dumps(d))


def test_his_close_before_setup_stays_closed_at_its_end(L, tmp_path):
    g, st, t0 = G(), {}, 1_000_000.0
    _close_at(tmp_path, t0 - 8 * 60)                                  # 06:34: he closed the kit's Wall
    assert L.setup_end_pass(g, tmp_path, st, env={}, due=True, now=t0) == ""    # Setup runs (from the panel)
    assert L.setup_end_pass(g, tmp_path, st, env={}, due=True, now=t0 + 60) == ""
    assert L.setup_end_pass(g, tmp_path, st, env={}, due=False, now=t0 + 120) == ""   # 06:42: Setup ends
    assert g.spawned == [] and WT.closed(tmp_path, "wall")


def test_a_close_made_during_setup_still_comes_back(L, tmp_path):
    g, st, t0 = G(), {}, time.time()
    assert L.setup_end_pass(g, tmp_path, st, env={}, due=True, now=t0 - 30) == ""
    WT.set_closed("wall", True, by="Ctrl+Q", home=tmp_path)            # the way out of a Wall Setup had taken
    assert L.setup_end_pass(g, tmp_path, st, env={}, due=True, now=t0) == ""
    assert L.setup_end_pass(g, tmp_path, st, env={}, due=False, now=t0 + 5) == "started"


def test_the_kill_gives_back_the_old_reopen(L, tmp_path):
    g, st, t0 = G(), {}, 1_000_000.0
    _close_at(tmp_path, t0 - 480)
    env = {"CRISSA_SETUP_KEEPS_OWNER_CLOSE": "0"}
    L.setup_end_pass(g, tmp_path, st, env=env, due=True, now=t0)
    assert L.setup_end_pass(g, tmp_path, st, env=env, due=False, now=t0 + 120) == "started"
