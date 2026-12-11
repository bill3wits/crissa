"""B6 step 5, the Render page and the kit's update: ONE key brings everything in line; the kit's update only asks."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_align_20261210 as A  # noqa: E402
import crissa_item_update as iu  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_runner as rr  # noqa: E402
import crissa_update as ku  # noqa: E402

ON = {"CRISSA_RENDER_RUNNER_PULL": "1"}
HTML = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")


@pytest.fixture
def wired(tmp_path, monkeypatch):
    r = A.Rig(tmp_path, models="wrong1")
    monkeypatch.setattr(rp, "_runner_item", lambda h=None, env=None: r.item)
    monkeypatch.setattr(rp, "_align_world", lambda h=None, env=None, item=None: r.aw)
    ran = []
    monkeypatch.setattr(rp, "SPAWN", lambda fn: ran.append(fn()))
    return r, ran


def test_the_update_key_brings_everything_in_line_when_anything_is_behind(wired):
    r, ran = wired
    got = rp.act("update", {"id": "comfyui"}, r.home, env=ON)
    assert got["ok"] and got["updating"]
    assert got["note"] == ("Bringing everything in line. Runner 0.46.2 to 0.46.3 (6 GB). Test engine: 1 file to replace (0 GB). "
                           "Workflows: 1 to replace.")
    assert len(ran) == 1 and ran[0]["ok"], ran
    assert r.cur() == A.NEW and r.wf() == A.WF_NEW and r.m1() == A.M1


def test_the_page_view_carries_the_plan_line(wired):
    r, _ = wired
    v = rp.view(r.home, env=ON, free=100.0, updates=[], engine_updates=[])
    al = v["runner_item"]["align"]
    assert al["behind"] and al["line"].startswith("Runner 0.46.2 to 0.46.3 (6 GB).") and al["bytes"] > 6_000_000_000
    iu.align(r.aw)
    v = rp.view(r.home, env=ON, free=100.0, updates=[], engine_updates=[])
    assert v["runner_item"]["align"] == {"behind": False, "line": "", "bytes": 0} and v["runner_item"]["set_trial"] is True


def test_the_view_says_nothing_is_behind_when_the_runner_pull_is_off(wired):
    r, _ = wired
    assert rp.view(r.home, env={}, free=100.0, updates=[], engine_updates=[])["runner_item"]["align"]["behind"] is False


def test_the_key_refuses_while_busy_offline_or_running(tmp_path, monkeypatch):
    r = A.Rig(tmp_path, busy="A render job is running.")
    monkeypatch.setattr(rp, "_runner_item", lambda h=None, env=None: r.item)
    monkeypatch.setattr(rp, "_align_world", lambda h=None, env=None, item=None: r.aw)
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("started while busy"))
    assert rp.act("update", {"id": "comfyui"}, r.home, env=ON)["error"] == "A render job is running. Update waits until it is done."
    r.w.busy_now = ""
    r.w.env["CRISSA_OFFLINE"] = "1"
    assert rp.act("update", {"id": "comfyui"}, r.home, env=ON)["error"].startswith("Offline mode is on")


def test_nothing_behind_keeps_the_old_refusal_words(tmp_path, monkeypatch):
    r = A.Rig(tmp_path, current=A.NEW, models="right", wf="right")
    monkeypatch.setattr(rp, "_runner_item", lambda h=None, env=None: r.item)
    monkeypatch.setattr(rp, "_align_world", lambda h=None, env=None, item=None: r.aw)
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("started with nothing behind"))
    got = rp.act("update", {"id": "comfyui"}, r.home, env=dict(ON, CRISSA_RENDER_UPDATES="0", CRISSA_RENDER_NEWEST_RUNNER="0"))
    assert got["ok"] is False and "was not read" in got["error"]


def test_the_page_draws_one_key_and_the_plan_line():
    body = HTML[HTML.index("function paintUpdates"):HTML.index("async function pressUpdate")]
    assert 'b.textContent = "Bring everything in line"' in body and 'id = "upalign-"' in body
    assert "ri.align && ri.align.behind" in body


# ---- the kit's own update asks, never aligns --------------------------------------------------------------------------------
def test_the_kit_update_leaves_one_line_and_does_not_align(tmp_path, monkeypatch):
    r = A.Rig(tmp_path)
    monkeypatch.setattr(iu, "render_runner", lambda home=None, **kw: r.item)
    monkeypatch.setattr(iu, "render_world", lambda home=None, item=None, env=None: r.aw)
    monkeypatch.setattr(iu, "align", lambda *a, **k: pytest.fail("the kit's update must not align by itself"))
    monkeypatch.setattr(iu, "update", lambda *a, **k: pytest.fail("nor update the runner"))
    assert ku.render_set_line(r.home, ON) == "This version tests a newer Render set. Bring everything in line?"
    assert ku.render_set_line(r.home, {}) == ""                      # the runner pull is off: no line
    assert r.cur() == A.OLD_V and r.fetch.calls == []


def test_the_kit_update_view_and_both_panels_carry_the_line(tmp_path, monkeypatch):
    monkeypatch.setattr(ku, "render_set_line", lambda home=None, env=None: ku.SET_LINE)
    monkeypatch.setattr(ku, "on", lambda env=None: True)        # the house tree is not a kit: the switch is read as on
    v = ku.view(tmp_path, env={})
    assert v["render_set_line"] == "This version tests a newer Render set. Bring everything in line?"
    for page in ("crissa-panel.html", "voiceonly-panel.html"):
        assert "v.render_set_line" in (ROOT / "display" / page).read_text(encoding="utf-8"), page


def test_the_kit_update_line_is_empty_when_nothing_is_behind(tmp_path, monkeypatch):
    r = A.Rig(tmp_path, current=A.NEW, models="right", wf="right")
    monkeypatch.setattr(iu, "render_runner", lambda home=None, **kw: r.item)
    monkeypatch.setattr(iu, "render_world", lambda home=None, item=None, env=None: r.aw)
    assert ku.render_set_line(r.home, ON) == ""
