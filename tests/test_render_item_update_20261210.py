"""The Render page's Update and Go back keys, server side (build 28, part B2; lib/crissa_render_page.py over
lib/crissa_item_update.py). Follows tests/test_render_updates_20261208.py: temp home, fakes, no network, no card. The
update runs on a thread in the player; here SPAWN runs it at once."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_item_update_20261210 as T  # noqa: E402
import crissa_item_update as iu  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_runner as rr  # noqa: E402

HTML = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
NEW = T.NEW
ON = {"CRISSA_RENDER_RUNNER_PULL": "1"}


@pytest.fixture
def wired(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    T._install(h, "v0.46.2", current="v0.46.2")
    made = {}

    def factory(home=None, env=None):
        if "it" not in made:
            made["it"], made["w"] = T._item(tmp_path, **made.get("kw", {}))
        return made["it"]
    monkeypatch.setattr(rp, "_runner_item", factory)
    ran = []
    monkeypatch.setattr(rp, "SPAWN", lambda fn: ran.append(fn()))
    return h, made, ran


def test_update_with_a_newer_tested_version_starts_the_governed_path(wired):
    h, made, ran = wired
    got = rp.act("update", {"id": "comfyui"}, h, env=ON)
    assert got["ok"] and got["updating"] and "Render runner" in got["note"]
    assert len(ran) == 1 and ran[0]["ok"], ran                              # the thread's own result
    assert rr._state(h)["current"] == NEW and rr._state(h)["previous"] == "v0.46.2"
    v = rp.view(h, env={}, free=100.0, updates=[], engine_updates=[])
    assert v["runner_item"]["previous"] == "v0.46.2" and v["runner_item"]["last"]["ok"] is True


def test_update_with_nothing_newer_says_so_in_the_old_plain_words(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    T._install(h, "v0.46.2", current="v0.46.2")
    monkeypatch.setattr(rp, "_runner_item", lambda home=None, env=None: T._item(tmp_path, rows=[T._row("v0.46.2")])[0])
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("an update started with nothing newer"))
    got = rp.act("update", {"id": "comfyui"}, h, env=dict(ON, CRISSA_RENDER_NEWEST_RUNNER="0"))
    assert not got["ok"] and "tested install is still %s" % rr.pin()["version"] in got["error"]


def test_update_with_no_installed_runner_keeps_the_old_refusal(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setattr(rp, "_runner_item", lambda home=None, env=None: T._item(tmp_path)[0])
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("an update started with no runner"))
    got = rp.act("update", {"id": "comfyui"}, h, env=ON)
    assert not got["ok"] and "Update does not fetch it" in got["error"]


def test_update_refuses_while_a_job_runs_and_starts_nothing(wired, monkeypatch):
    h, made, ran = wired
    made["kw"] = {"busy": "A render job is running."}
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("an update started while busy"))
    got = rp.act("update", {"id": "comfyui"}, h, env=ON)
    assert not got["ok"] and "render job is running" in got["error"]
    assert rr._state(h)["current"] == "v0.46.2"


def test_update_refuses_in_offline_mode(wired, monkeypatch):
    h, made, ran = wired
    made["kw"] = {"CRISSA_OFFLINE": "1"}
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("an update started offline"))
    got = rp.act("update", {"id": "comfyui"}, h, env=ON)
    assert not got["ok"] and "ffline" in got["error"]


def test_a_second_press_while_an_update_runs_is_refused(wired, monkeypatch):
    h, made, ran = wired
    it = rp._runner_item(h)
    it.base.mkdir(parents=True, exist_ok=True)
    iu._progress(it, running=True, pid=os.getpid(), step="build", line="Building")
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("a second update started"))
    got = rp.act("update", {"id": "comfyui"}, h, env=ON)
    assert not got["ok"] and "already running" in got["error"]
    v = rp.view(h, env={}, free=100.0, updates=[], engine_updates=[])
    assert v["runner_item"]["running"] is True and v["runner_item"]["line"] == "Building"


def test_go_back_with_no_previous_refuses(wired):
    h, made, ran = wired
    got = rp.act("go_back", {}, h, env=ON)
    assert not got["ok"] and "no earlier version" in got["error"]


def test_go_back_returns_to_the_previous_version(wired):
    h, made, ran = wired
    assert rp.act("update", {"id": "comfyui"}, h, env=ON)["ok"]
    got = rp.act("go_back", {}, h, env=ON)
    assert got["ok"] and "v0.46.2" in got["note"]
    assert rr._state(h)["current"] == "v0.46.2"


def test_go_back_refuses_while_busy(wired):
    h, made, ran = wired
    assert rp.act("update", {"id": "comfyui"}, h, env=ON)["ok"]
    made["w"].busy_now = "A render job is running."
    got = rp.act("go_back", {}, h, env=ON)
    assert not got["ok"] and "render job is running" in got["error"]
    assert rr._state(h)["current"] == NEW


def test_go_back_is_a_known_action():
    assert "go_back" in rp.ACTIONS


# ---- the page (read as text: the page is not driven here) ---------------------------------------------------------------
def test_the_page_has_a_go_back_key_only_when_the_view_names_a_previous_version():
    assert '"go_back"' in HTML and "ri.previous" in HTML
    i = HTML.index("if (mine && ri.previous)")
    assert "Go back" in HTML[i:i + 600]                # drawn only then


def test_both_keys_are_disabled_while_a_build_runs_and_the_line_shows_the_progress():
    assert "ri.running" in HTML and "b.disabled = run" in HTML and "gb.disabled = run" in HTML
    assert "ri.line" in HTML and "ri.last" in HTML
    assert "v.runner_item && v.runner_item.running" in HTML        # the view is read every 2 s while it runs


def test_the_update_key_hands_the_progress_to_the_view_not_to_the_note():
    i = HTML.index("async function pressUpdate")
    assert "got.updating" in HTML[i:i + 900]
