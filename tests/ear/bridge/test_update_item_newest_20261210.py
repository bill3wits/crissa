"""b28 B7 (R4 c): her tool `update_item` takes the newest ComfyUI release the same way the Update key does, and says plainly
that it is not tested by the kit. Fakes only: a temp home, a prefilled finder cache, no network, no card."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import test_item_update_20261210 as T  # noqa: E402
import test_newest_runner_20261210 as N  # noqa: E402
from test_newest_runner_20261210 import tested_is_v0462  # noqa: E402,F401  (the stand-in pin file: tested = v0.46.2)
import crissa_item_update as iu  # noqa: E402
import crissa_render_newest as nw  # noqa: E402
import crissa_render_runner as rr  # noqa: E402
from crissa_bridge import update_item_call as U  # noqa: E402


@pytest.fixture
def rig(tmp_path, monkeypatch, tested_is_v0462):
    h = tmp_path / "home"
    h.mkdir()
    T._install(h, "v0.46.2", current="v0.46.2")
    N._cache(h)
    monkeypatch.setattr(U, "HOME", h)
    monkeypatch.setenv("CRISSA_RENDER_UPDATES", "0")
    steps = N.Both()
    w = T._world(tmp_path, steps)
    orig = nw.runner_item

    def patched(hh, env=None, world=None):
        it = orig(hh, env, world)
        it.world.run, it.world.disk, it.world.now, it.world.alive = steps, w.disk, w.now, w.alive
        it.world.env = dict(w.env)
        it.busy = lambda: ""
        return it
    monkeypatch.setattr(nw, "runner_item", patched)
    U.note_asker("bau", True)
    return h, steps


def test_status_names_the_release_and_says_it_is_not_tested(rig):
    out = U.run("update_item", {"action": "status"})
    assert "A newer version is v0.49.0" in out and "not tested by the kit" in out


def test_update_builds_beside_tests_switches_and_never_says_it_worked(rig):
    h, steps = rig
    out = U.run("update_item", {"action": "update"}, spawn=lambda fn: fn())
    assert "not tested by the kit" in out or "ON TRIAL" in out
    assert rr._state(h)["current"] == "v0.49.0" and rr._state(h)["previous"] == "v0.46.2"
    assert "ON TRIAL" in out and "do not say it worked yet" in out.lower()


def test_update_with_nothing_newer_says_why_in_the_finders_words(rig):
    h, steps = rig
    N._cache(h, "v0.46.2")
    out = U.run("update_item", {"action": "update"}, spawn=lambda fn: pytest.fail("ran"))
    assert out == "No ComfyUI release newer than the tested v0.46.2 is out." and not steps.calls


def test_with_the_choice_off_it_is_the_old_answer(rig):
    h, steps = rig
    nw.set_chosen(h, False)
    out = U.run("update_item", {"action": "update"}, spawn=lambda fn: pytest.fail("ran"))
    assert out == "There is no newer tested version, so nothing is updated."
    assert "A newer version" not in U.run("update_item", {"action": "status"})
