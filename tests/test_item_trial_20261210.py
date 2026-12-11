"""An update tests itself and rolls back by itself (build 28, part B1b; lib/crissa_item_update.py + the Render page).

A version switched on after a smoke test alone is ON TRIAL until the item's first real success (for the Render runner: the
first job that ends with a picture). A start failure or a first job that ends in an error rolls back by itself. After the
trial is confirmed nothing rolls back by itself. Also: a stale build lock is cleared only when both of its conditions
hold. Temp home, fakes, no network, no card, no real runner."""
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

NEW, NOW = T.NEW, T.NOW
ON = {"CRISSA_RENDER_RUNNER_PULL": "1"}


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    T._install(h, "v0.46.2", current="v0.46.2")
    return h


def _on_trial(tmp_path):
    it, w = T._item(tmp_path)
    assert iu.update(it)["ok"]
    return it, w


def test_activate_puts_the_new_version_on_trial(tmp_path, home):
    it, _ = _on_trial(tmp_path)
    s = iu.status(it)
    assert s["current"] == NEW and s["trial"]["version"] == NEW and s["trial"]["from"] == "v0.46.2"
    assert "on trial" in s["trial_line"] and NEW in s["trial_line"]


def test_the_first_success_confirms_and_clears_the_mark(tmp_path, home):
    it, _ = _on_trial(tmp_path)
    assert iu.confirm_trial(it)["ok"]
    s = iu.status(it)
    assert s["trial"] == {} and s["trial_line"] == "" and s["current"] == NEW
    assert iu.confirm_trial(it)["ok"] is True          # a second success changes nothing and says nothing wrong


def test_a_start_failure_rolls_back_by_itself_and_the_view_carries_the_line(tmp_path, home):
    it, _ = _on_trial(tmp_path)
    got = iu.trial_failed(it, "the runner did not come up in 120 s")
    assert got["ok"], got
    assert rr._state(home)["current"] == "v0.46.2"
    s = iu.status(it)
    assert s["trial"] == {}
    assert s["rolled_back"]["from"] == NEW and s["rolled_back"]["to"] == "v0.46.2" and s["rolled_back"]["at"] == NOW
    assert s["rolled_back_line"] == ("The update to %s did not work (the runner did not come up in 120 s). "
                                     "v0.46.2 is back in use." % NEW)


def test_a_first_job_error_does_the_same(tmp_path, home):
    it, _ = _on_trial(tmp_path)
    assert iu.trial_failed(it, "the first job ended in an error")["ok"]
    assert rr._state(home)["current"] == "v0.46.2"
    assert "did not work (the first job ended in an error)" in iu.status(it)["rolled_back_line"]


def test_nothing_rolls_back_after_the_trial_is_confirmed(tmp_path, home):
    it, _ = _on_trial(tmp_path)
    iu.confirm_trial(it)
    got = iu.trial_failed(it, "an ordinary failure later")
    assert not got["ok"] and "No update is on trial" in got["why"]
    assert rr._state(home)["current"] == NEW and iu.status(it)["rolled_back"] == {}


def test_a_refused_rollback_is_recorded_and_said(tmp_path, home):
    it, w = _on_trial(tmp_path)
    w.busy_now = "A render job is running."
    got = iu.trial_failed(it, "the first job ended in an error")
    assert not got["ok"] and "render job" in got["why"]
    assert rr._state(home)["current"] == NEW
    s = iu.status(it)
    assert s["rolled_back"]["refused"] and s["rolled_back"]["to"] == "v0.46.2"
    assert "did not work" in s["rolled_back_line"] and "Going back to v0.46.2 did not happen. A render job is running. Try again when it is done." in s["rolled_back_line"]
    assert "render job" in s["rolled_back_line"]
    w.busy_now = ""
    assert iu.trial_failed(it, "again")["ok"] and rr._state(home)["current"] == "v0.46.2"   # the trial stayed open


def test_dismiss_clears_the_line_and_a_later_passing_update_clears_it_too(tmp_path, home):
    it, w = _on_trial(tmp_path)
    iu.trial_failed(it, "x")
    assert iu.status(it)["rolled_back_line"]
    iu.dismiss_rollback(it)
    assert iu.status(it)["rolled_back_line"] == "" and iu.status(it)["rolled_back"] == {}
    it2, _ = T._item(tmp_path, rows=[T._row(NEW), T._row("v0.46.4")])
    assert iu.update(it2, "v0.46.4")["ok"]
    assert iu.status(it2)["rolled_back"] == {}


def test_a_later_update_clears_an_undismissed_line(tmp_path, home):
    it, _ = _on_trial(tmp_path)
    iu.trial_failed(it, "x")
    assert iu.status(it)["rolled_back"]
    it2, _ = T._item(tmp_path, rows=[T._row(NEW), T._row("v0.46.4")])
    assert iu.update(it2, "v0.46.4")["ok"]
    assert iu.status(it2)["rolled_back"] == {} and iu.status(it2)["trial"]["version"] == "v0.46.4"


# ---- the stale build lock -----------------------------------------------------------------------------------------------
def _lock(it, pid, age_s, version=NEW):
    p = it.base / (version + ".build.lock")
    it.base.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"pid": pid, "started": NOW - age_s}))
    return p


def test_a_dead_old_lock_is_cleared(tmp_path, home):
    it, _ = T._item(tmp_path)
    p = _lock(it, 999999, 10 * 3600)
    assert iu.status(it)["stale_lock"]["version"] == NEW
    got = iu.clear_stale_lock(it)
    assert got["ok"] and not p.exists() and iu.status(it)["stale_lock"] == {}


def test_a_live_pid_lock_is_never_cleared_even_when_old(tmp_path, home):
    it, _ = T._item(tmp_path)
    p = _lock(it, os.getpid(), 10 * 3600)
    got = iu.clear_stale_lock(it)
    assert not got["ok"] and "running" in got["why"] and p.exists()


def test_a_dead_but_young_lock_is_not_cleared(tmp_path, home):
    it, _ = T._item(tmp_path)
    p = _lock(it, 999999, 60)
    got = iu.clear_stale_lock(it)
    assert not got["ok"] and "hours" in got["why"] and p.exists()


def test_no_lock_means_nothing_to_clear(tmp_path, home):
    it, _ = T._item(tmp_path)
    got = iu.clear_stale_lock(it)
    assert not got["ok"] and "no lock" in got["why"].lower()
    assert iu.status(it)["stale_lock"] == {}


def test_a_lock_name_outside_the_versions_folder_cannot_be_asked_for(tmp_path, home):
    it, _ = T._item(tmp_path)
    outside = tmp_path / "x.build.lock"
    outside.write_text(json.dumps({"pid": 999999, "started": 1}))
    got = iu.clear_stale_lock(it, "../../x")
    assert not got["ok"] and outside.exists()


# ---- the server side: the first job decides ----------------------------------------------------------------------------
@pytest.fixture
def wired(tmp_path, monkeypatch, home):
    it, w = _on_trial(tmp_path)
    monkeypatch.setattr(rp, "_runner_item", lambda h=None, env=None: it)
    return it, w, home


ROW = {"id": "fake", "label": "Fake", "kind": "comfy"}


def test_a_picture_from_the_first_job_confirms_the_trial(wired, monkeypatch):
    it, w, h = wired
    monkeypatch.setattr(rp.crissa_render_comfy, "run_job", lambda *a, **k: [rp.stub_png(1)])
    rp._comfy_draw(ROW, "a cat", 1, "user", None, 1, h, {"CRISSA_RENDER_COMFY_WORK": str(h / "w")})
    assert iu.status(it)["trial"] == {} and rr._state(h)["current"] == NEW


def test_a_job_that_raises_rolls_the_runner_back(wired, monkeypatch):
    it, w, h = wired

    def boom(*a, **k):
        raise RuntimeError("ComfyUI did not answer on its port in 120 s")
    monkeypatch.setattr(rp.crissa_render_comfy, "run_job", boom)
    rp._comfy_draw(ROW, "a cat", 1, "user", None, 1, h, {"CRISSA_RENDER_COMFY_WORK": str(h / "w")})
    assert rr._state(h)["current"] == "v0.46.2"
    v = rp.view(h, env={}, free=100.0, updates=[], engine_updates=[])
    assert "did not work (ComfyUI did not answer" in v["runner_item"]["rolled_back_line"]
    assert rp.load(h)["job"] is None


def test_a_failure_after_a_confirmed_trial_is_an_ordinary_failure(wired, monkeypatch):
    it, w, h = wired
    iu.confirm_trial(it)

    def boom(*a, **k):
        raise RuntimeError("out of memory")
    monkeypatch.setattr(rp.crissa_render_comfy, "run_job", boom)
    rp._comfy_draw(ROW, "a cat", 1, "user", None, 1, h, {"CRISSA_RENDER_COMFY_WORK": str(h / "w")})
    assert rr._state(h)["current"] == NEW and "out of memory" in rp.load(h)["error"]


def test_the_page_actions_clear_a_lock_and_dismiss_the_line(wired):
    it, w, h = wired
    p = _lock(it, 999999, 10 * 3600, "v0.46.9")
    got = rp.act("clear_lock", {}, h, env=ON)
    assert got["ok"] and not p.exists()
    iu.trial_failed(it, "x")
    assert rp.act("dismiss_rollback", {}, h, env=ON)["ok"]
    assert rp.view(h, env={}, free=100.0, updates=[], engine_updates=[])["runner_item"]["rolled_back"] == {}


def test_the_clear_lock_action_refuses_in_plain_words(wired):
    it, w, h = wired
    _lock(it, os.getpid(), 10 * 3600, "v0.46.9")
    got = rp.act("clear_lock", {}, h, env=ON)
    assert not got["ok"] and "running" in got["error"]


def test_the_page_draws_the_trial_line_the_rollback_line_and_the_lock_key():
    html = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
    assert "ri.rolled_back_line" in html and "ri.trial_line" in html and "ri.stale_lock" in html
    assert '"clear_lock"' in html and '"dismiss_rollback"' in html


# ---- 12-10 rulings: a failed version is never a way back; a job the person stopped decides nothing -------------------------
def _failed_once(tmp_path):
    it, w = _on_trial(tmp_path)
    assert iu.trial_failed(it, "the first job ended in an error")["ok"]
    return it, w


def test_a_version_that_failed_its_trial_is_not_offered_as_a_way_back(tmp_path, home):
    it, _ = _failed_once(tmp_path)
    assert rr._state(home)["previous"] == NEW                        # the folder pointer still names it ...
    s = iu.status(it)
    assert s["previous"] == "" and s["failed_previous"]["version"] == NEW   # ... the view does not offer it
    assert "did not work here on" in s["failed_previous"]["line"] and "is not offered as a way back." in s["failed_previous"]["line"]


def test_go_back_refuses_a_failed_version_in_one_plain_sentence(tmp_path, home):
    it, _ = _failed_once(tmp_path)
    got = iu.rollback(it)
    assert not got["ok"] and got["why"].startswith("%s did not work here on " % NEW)
    assert got["why"].endswith("so it is not offered as a way back.")
    assert rr._state(home)["current"] == "v0.46.2"


def test_a_failed_version_may_be_listed_as_removable_like_any_old_one(tmp_path, home):
    it, _ = _failed_once(tmp_path)
    names = [x["name"] for x in iu.prune_old(it)["would_remove"]]
    assert NEW in names


def test_update_on_the_same_tested_version_is_allowed_and_says_it_was_tried_before(tmp_path, home):
    it, _ = _failed_once(tmp_path)
    s = iu.status(it)
    assert s["target"] == NEW and "was tried here on" in s["tried_before_line"] and "did not work" in s["tried_before_line"]
    got = iu.update(it)
    assert got["ok"], got
    s = iu.status(it)
    assert s["current"] == NEW and s["trial"]["version"] == NEW and s["previous"] == "v0.46.2"


def test_a_passed_second_trial_clears_the_failed_mark(tmp_path, home):
    it, _ = _failed_once(tmp_path)
    assert iu.update(it)["ok"] and iu.confirm_trial(it)["ok"]
    assert iu.failed_on_trial(it) == {}
    assert iu.status(it)["tried_before_line"] == ""


def test_a_good_previous_is_still_offered(tmp_path, home):
    it, _ = _on_trial(tmp_path)
    assert iu.status(it)["previous"] == "v0.46.2" and iu.status(it)["failed_previous"] == {}
    assert iu.rollback(it)["ok"]


def test_a_job_the_person_stopped_leaves_the_trial_open(wired, monkeypatch):
    it, w, h = wired

    def stopped(*a, **k):
        raise rp.crissa_render_comfy.JobStopped("The job was stopped.")
    monkeypatch.setattr(rp.crissa_render_comfy, "run_job", stopped)
    rp._comfy_draw(ROW, "a cat", 1, "user", None, 1, h, {"CRISSA_RENDER_COMFY_WORK": str(h / "w")})
    assert rr._state(h)["current"] == NEW and iu.status(it)["trial"]["version"] == NEW
    assert iu.status(it)["rolled_back"] == {} and rp.load(h)["job"] is None
    monkeypatch.setattr(rp.crissa_render_comfy, "run_job", lambda *a, **k: [rp.stub_png(1)])   # the next job confirms
    rp._comfy_draw(ROW, "a cat", 1, "user", None, 1, h, {"CRISSA_RENDER_COMFY_WORK": str(h / "w")})
    assert iu.status(it)["trial"] == {}


def test_the_engines_own_interrupt_is_read_as_stopped_not_as_an_error():
    c = rp.crissa_render_comfy
    entry = {"status": {"status_str": "error", "completed": False, "messages": [["execution_interrupted", {}]]}}
    assert c._interrupted(entry) and c._error_of(entry) == "The job was stopped."
    assert not c._interrupted({"status": {"status_str": "error", "messages": [["execution_error", {"exception_message": "x"}]]}})
    assert issubclass(c.JobStopped, c.JobError)
