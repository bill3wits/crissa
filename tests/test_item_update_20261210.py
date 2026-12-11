"""An update can never break a working install (build 28, part B1; lib/crissa_item_update.py).

Five refusing steps over an item that keeps its versions beside each other (the first kind: the Render runner):
build_beside, smoke_test, activate, rollback, prune_old, and update() = the first three in a row. NO NETWORK, NO CARD,
NO REAL INSTALL: a temp home, a stand-in for git / uv / python (the runner test's), a fake disk reader and a fake busy
reader. Nothing here starts a unit or opens a port."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_item_update as iu  # noqa: E402
import crissa_render_runner as rr  # noqa: E402

PIN = rr.pin()
LOCKED = rr.lock_versions((ROOT / PIN["lock"]).read_text())
NEW = "v0.46.3"
NOW = 1_800_000_000.0


def _row(version=NEW, **kv):
    p = dict(PIN, version=version, tag=version, need_gb=0)
    p.update(kv)
    return p


class Steps:
    """A stand-in for subprocess.run: records every argv and makes what the real step would make."""

    def __init__(self, commit=None, check=None):
        self.calls, self.commit, self.check = [], commit, check

    def __call__(self, argv, **_kw):
        argv = [str(a) for a in argv]
        self.calls.append(argv)
        out, rc = "", 0
        if "clone" in argv:
            code = Path(argv[-1])
            code.mkdir(parents=True)
            (code / "main.py").write_text("# stand-in ComfyUI\n")
            # b28 B6: the smoke test reads the built source for the workflows' nodes, so the stand-in declares them
            used = sorted({n for w in rr.WORKFLOW_DIR.glob("*.json") for n in rr.workflow_nodes(w)})
            (code / "nodes.py").write_text("NODE_CLASS_MAPPINGS = {%s}\n" % ", ".join('"%s": 0' % n for n in used))
        elif "rev-parse" in argv:
            out = (self.commit or PIN["commit"]) + "\n"
        elif argv[1:2] == ["venv"]:
            py = Path(argv[-1]) / "bin" / "python"
            py.parent.mkdir(parents=True)
            py.write_text("#!/bin/sh\n")
            py.chmod(0o755)
        elif argv[0].endswith("/python") and argv[1] == "-c":
            out = json.dumps(self.check or {"torch": LOCKED["torch"], "torchvision": LOCKED["torchvision"]}) + "\n"
        elif argv[0] == "bash" and argv[1] == "-n":
            pass
        return subprocess.CompletedProcess(argv, rc, out, "")


def _world(tmp_path, steps=None, pct=40, free=500e9, busy="", **env):
    e = {"PATH": "%s:/usr/bin:/bin" % (tmp_path / "bin"), "CRISSA_HOME": str(tmp_path / "home"),
         "CRISSA_RENDER_COMFY_LOCK": str(tmp_path / "card.lock")}
    e.update(env)
    (tmp_path / "bin").mkdir(exist_ok=True)
    (tmp_path / "bin" / "uv").write_text("#!/bin/sh\n")
    (tmp_path / "bin" / "uv").chmod(0o755)
    w = iu.World(now=lambda: NOW, disk=lambda p: (pct, int(free)), run=steps or Steps(), env=e,
                 alive=lambda pid: pid == os.getpid())
    w.busy_now = busy
    return w


def _item(tmp_path, steps=None, rows=None, **kw):
    (tmp_path / "home").mkdir(exist_ok=True)
    w = _world(tmp_path, steps, **kw)
    it = iu.render_runner(tmp_path / "home", world=w, rows=rows if rows is not None else [_row()],
                          busy=lambda: w.busy_now)
    return it, w


def _install(h, version, current=None, previous=None):
    """A whole runner version made by hand, as the pull leaves it."""
    pp = rr.paths(h, version)
    pp["py"].parent.mkdir(parents=True)
    pp["py"].write_text("#!/bin/sh\n")
    pp["code"].mkdir(parents=True)
    (pp["code"] / "main.py").write_text("# old\n")
    pp["script"].write_text("#!/bin/bash\necho %s\n" % version)
    pp["facts"].write_text(json.dumps({"version": version, "commit": PIN["commit"]}))
    if current:
        d = rr._state(h)
        d.update(current=current, previous=previous or d.get("previous") or "")
        rr._save(h, d)


def _state(h):
    return rr._state(h)


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    _install(h, "v0.46.2", current="v0.46.2")
    return h


# ---- build_beside: every refusal ---------------------------------------------------------------------------------------
def test_build_refuses_a_target_not_on_the_tested_list(tmp_path, home):
    it, _ = _item(tmp_path)
    got = iu.build_beside(it, "v0.99.0")
    assert not got["ok"] and "tested list" in got["why"] and "v0.99.0" in got["why"]
    assert not rr.paths(home, "v0.99.0")["ver"].exists() and _state(home)["current"] == "v0.46.2"


def test_build_refuses_a_disk_at_the_kits_gate(tmp_path, home):
    it, _ = _item(tmp_path, pct=89)
    got = iu.build_beside(it, NEW)
    assert not got["ok"] and "89%" in got["why"] and "disk" in got["why"]
    assert not rr.paths(home, NEW)["ver"].exists()


def test_build_refuses_when_the_row_needs_more_room_than_there_is(tmp_path, home):
    it, _ = _item(tmp_path, rows=[_row(need_gb=12)], free=5e9)
    got = iu.build_beside(it, NEW)
    assert not got["ok"] and "12 GB" in got["why"] and "5 GB" in got["why"]


def test_build_refuses_in_offline_mode(tmp_path, home):
    steps = Steps()
    it, _ = _item(tmp_path, steps, CRISSA_OFFLINE="1")
    got = iu.build_beside(it, NEW)
    assert not got["ok"] and "offline" in got["why"].lower()
    assert steps.calls == []


def test_build_refuses_while_a_build_of_the_same_target_runs(tmp_path, home):
    it, w = _item(tmp_path)
    lock = it.base / (NEW + ".build.lock")
    lock.write_text(json.dumps({"pid": os.getpid(), "started": NOW - 60}))
    got = iu.build_beside(it, NEW)
    assert not got["ok"] and "already running" in got["why"]
    assert lock.is_file()


def test_a_stale_lock_is_reported_and_never_broken(tmp_path, home):
    it, w = _item(tmp_path)
    lock = it.base / (NEW + ".build.lock")
    lock.write_text(json.dumps({"pid": 999999, "started": NOW - 10 * 3600}))
    got = iu.build_beside(it, NEW)
    assert not got["ok"] and "left over" in got["why"] and str(lock) in got["why"]
    assert lock.is_file()


def test_build_beside_builds_in_its_own_folder_and_is_not_current(tmp_path, home):
    steps = Steps()
    it, _ = _item(tmp_path, steps)
    got = iu.build_beside(it, NEW)
    assert got["ok"], got
    assert rr.paths(home, NEW)["script"].is_file()
    assert _state(home)["current"] == "v0.46.2" and not _state(home).get("previous")
    assert iu.record(it)["versions"][NEW]["status"] == "built"
    assert not (it.base / (NEW + ".build.lock")).exists()
    assert not (home / "render" / "render.json").exists()


def test_a_failed_build_leaves_current_and_says_why(tmp_path, home):
    it, _ = _item(tmp_path, Steps(commit="0" * 40))
    got = iu.build_beside(it, NEW)
    assert not got["ok"] and "pinned commit" in got["why"]
    assert _state(home)["current"] == "v0.46.2"
    assert iu.record(it)["versions"][NEW]["status"] == "build failed"
    assert not (it.base / (NEW + ".build.lock")).exists()


# ---- smoke_test ---------------------------------------------------------------------------------------------------------
def test_smoke_passes_a_good_build_without_making_it_current(tmp_path, home):
    it, _ = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"]
    got = iu.smoke_test(it, NEW)
    assert got["ok"], got
    rec = iu.record(it)["versions"][NEW]
    assert rec["status"] == "passed" and rec["smoke"]["at"] == NOW
    assert [c["name"] for c in rec["smoke"]["checks"]] == [
        "the folder is whole", "the code is the pinned commit", "its packages import as locked", "the runner script reads",
        "the workflows' nodes exist in this runner"]                      # b28 B6: the fifth check
    assert _state(home)["current"] == "v0.46.2"


def test_a_failed_smoke_test_marks_it_and_keeps_current_and_the_folder(tmp_path, home):
    it, w = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"]
    w.run = Steps(check={"torch": "1.0.0", "torchvision": LOCKED["torchvision"]})
    got = iu.smoke_test(it, NEW)
    assert not got["ok"] and "its packages import as locked" in got["why"]
    rec = iu.record(it)["versions"][NEW]
    assert rec["status"] == "failed: its packages import as locked"
    assert rr.paths(home, NEW)["ver"].is_dir() and _state(home)["current"] == "v0.46.2"


def test_smoke_refuses_a_version_that_is_not_built(tmp_path, home):
    it, _ = _item(tmp_path)
    got = iu.smoke_test(it, NEW)
    assert not got["ok"] and "not built" in got["why"]


# ---- activate -----------------------------------------------------------------------------------------------------------
def test_activate_refuses_without_a_recorded_pass(tmp_path, home):
    it, _ = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"]
    got = iu.activate(it, NEW)
    assert not got["ok"] and "smoke test" in got["why"]
    assert _state(home)["current"] == "v0.46.2"


def test_a_pass_for_another_version_is_no_pass(tmp_path, home):
    it, _ = _item(tmp_path, rows=[_row(), _row("v0.46.4")])
    assert iu.build_beside(it, NEW)["ok"] and iu.smoke_test(it, NEW)["ok"]
    assert iu.build_beside(it, "v0.46.4")["ok"]
    got = iu.activate(it, "v0.46.4")
    assert not got["ok"] and "smoke test" in got["why"]


def test_activate_refuses_while_the_item_is_busy(tmp_path, home):
    it, w = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"] and iu.smoke_test(it, NEW)["ok"]
    w.busy_now = "A render job is running."
    got = iu.activate(it, NEW)
    assert not got["ok"] and "render job is running" in got["why"]
    assert _state(home)["current"] == "v0.46.2"


def test_activate_swaps_current_and_previous_through_the_runners_writer(tmp_path, home):
    it, _ = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"] and iu.smoke_test(it, NEW)["ok"]
    got = iu.activate(it, NEW)
    assert got["ok"], got
    d = _state(home)
    assert d["current"] == NEW and d["previous"] == "v0.46.2"
    assert json.loads((home / "render" / "render.json").read_text())["runner"] == str(rr.paths(home, NEW)["script"])
    assert iu.record(it)["versions"][NEW]["status"] == "current"
    assert not iu.record(it).get("restart_owed")           # the runner starts fresh at every job: no unit to restart


def test_a_kill_between_build_and_activate_leaves_current_untouched(tmp_path, home):
    it, _ = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"] and iu.smoke_test(it, NEW)["ok"]       # ... and the process ends here
    it2, _ = _item(tmp_path)                                                   # a new process reads the same files
    assert _state(home)["current"] == "v0.46.2" and rr.script(home) == str(rr.paths(home, "v0.46.2")["script"])
    assert iu.activate(it2, NEW)["ok"]                                         # the pass was kept on disk


# ---- rollback -----------------------------------------------------------------------------------------------------------
def test_rollback_with_no_previous_refuses_plainly(tmp_path, home):
    it, _ = _item(tmp_path)
    got = iu.rollback(it)
    assert not got["ok"] and "no earlier version" in got["why"]


def test_rollback_refuses_while_busy(tmp_path, home):
    it, w = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"] and iu.smoke_test(it, NEW)["ok"] and iu.activate(it, NEW)["ok"]
    w.busy_now = "A render job is running."
    got = iu.rollback(it)
    assert not got["ok"] and "render job" in got["why"] and _state(home)["current"] == NEW


def test_rollback_after_activate_restores_the_old_current_exactly(tmp_path, home):
    before = {str(f.relative_to(home)): f.read_bytes() for f in (home / "render" / "runner" / "v0.46.2").rglob("*") if f.is_file()}
    it, _ = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"] and iu.smoke_test(it, NEW)["ok"] and iu.activate(it, NEW)["ok"]
    got = iu.rollback(it)
    assert got["ok"], got
    assert _state(home)["current"] == "v0.46.2" and _state(home)["previous"] == NEW
    assert json.loads((home / "render" / "render.json").read_text())["runner"] == str(rr.paths(home, "v0.46.2")["script"])
    after = {str(f.relative_to(home)): f.read_bytes() for f in (home / "render" / "runner" / "v0.46.2").rglob("*") if f.is_file()}
    assert before == after


# ---- prune_old ----------------------------------------------------------------------------------------------------------
def _old(h, name, size=1000):
    d = h / "render" / "runner" / name
    d.mkdir(parents=True)
    (d / "blob").write_bytes(b"x" * size)
    return d


def test_prune_default_is_a_dry_list_and_never_names_current_or_previous(tmp_path, home):
    it, _ = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"] and iu.smoke_test(it, NEW)["ok"] and iu.activate(it, NEW)["ok"]
    old = _old(home, "v0.40.0", 5000)
    got = iu.prune_old(it)
    assert got["ok"] and got["dry"] and [x["name"] for x in got["would_remove"]] == ["v0.40.0"]
    assert old.is_dir() and got["freed"] == 0 and got["would_free"] == 5000
    names = {x["name"] for x in got["would_remove"]}
    assert NEW not in names and "v0.46.2" not in names


def test_prune_confirm_deletes_only_the_listed_and_counts_the_bytes(tmp_path, home):
    it, _ = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"] and iu.smoke_test(it, NEW)["ok"] and iu.activate(it, NEW)["ok"]
    old = _old(home, "v0.40.0", 5000)
    got = iu.prune_old(it, confirm=True)
    assert got["ok"] and not got["dry"] and got["freed"] == 5000 and not old.exists()
    assert rr.paths(home, NEW)["ver"].is_dir() and rr.paths(home, "v0.46.2")["ver"].is_dir()


def test_prune_refuses_a_version_with_a_build_lock(tmp_path, home):
    it, _ = _item(tmp_path)
    _old(home, "v0.40.0")
    (it.base / "v0.40.0.build.lock").write_text(json.dumps({"pid": os.getpid(), "started": NOW}))
    got = iu.prune_old(it, confirm=True)
    assert [x["name"] for x in got["refused"]] == ["v0.40.0"] and got["would_remove"] == []
    assert (it.base / "v0.40.0").is_dir()


def test_prune_refuses_a_path_that_resolves_outside_the_versions_folder(tmp_path, home):
    it, _ = _item(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious").write_text("keep me")
    (home / "render" / "runner" / "v0.41.0").symlink_to(outside, target_is_directory=True)
    got = iu.prune_old(it, confirm=True)
    assert [x["name"] for x in got["refused"]] == ["v0.41.0"] and "outside" in got["refused"][0]["why"]
    assert (outside / "precious").read_text() == "keep me"


def test_prune_keeps_the_newest_extra_when_asked(tmp_path, home):
    it, _ = _item(tmp_path)
    a, b = _old(home, "v0.40.0"), _old(home, "v0.41.0")
    os.utime(a, (NOW - 9000, NOW - 9000))
    os.utime(b, (NOW - 100, NOW - 100))
    got = iu.prune_old(it, keep=1)
    assert [x["name"] for x in got["would_remove"]] == ["v0.40.0"]


def test_prune_will_not_delete_while_busy(tmp_path, home):
    it, w = _item(tmp_path)
    _old(home, "v0.40.0")
    w.busy_now = "A render job is running."
    got = iu.prune_old(it, confirm=True)
    assert not got["ok"] and (it.base / "v0.40.0").is_dir()


# ---- update() -----------------------------------------------------------------------------------------------------------
def test_update_happy_path_new_is_current_and_old_is_previous(tmp_path, home):
    it, _ = _item(tmp_path)
    got = iu.update(it)
    assert got["ok"], got
    assert [s["step"] for s in got["steps"]] == ["build", "smoke test", "switch"] and all(s["ok"] for s in got["steps"])
    d = _state(home)
    assert d["current"] == NEW and d["previous"] == "v0.46.2"


def test_update_stops_at_a_failed_smoke_test_and_the_working_version_stays(tmp_path, home):
    it, w = _item(tmp_path)
    assert iu.build_beside(it, NEW)["ok"]                                       # built fine; its packages then read wrong
    w.run = Steps(check={"torch": "1.0.0", "torchvision": LOCKED["torchvision"]})
    got = iu.update(it)
    assert not got["ok"] and [s["step"] for s in got["steps"]] == ["build", "smoke test"] and not got["steps"][-1]["ok"]
    assert _state(home)["current"] == "v0.46.2"


def test_update_stops_at_the_first_refusal(tmp_path, home):
    it, _ = _item(tmp_path, CRISSA_OFFLINE="1")
    got = iu.update(it)
    assert not got["ok"] and [s["step"] for s in got["steps"]] == ["build"] and "offline" in got["why"].lower()


def test_update_with_nothing_newer_says_so(tmp_path, home):
    it, _ = _item(tmp_path, rows=[_row("v0.46.2")])
    got = iu.update(it)
    assert got["ok"] and got["steps"] == [] and "already" in got["why"]


def test_update_leaves_current_when_the_switch_is_refused(tmp_path, home):
    it, w = _item(tmp_path, busy="A render job is running.")
    got = iu.update(it)
    assert not got["ok"] and got["steps"][-1]["step"] == "switch" and "render job" in got["why"]
    assert _state(home)["current"] == "v0.46.2"
    assert iu.record(it)["versions"][NEW]["status"] == "passed"          # built and proven, waiting for a quiet moment


def test_status_tells_the_page_about_previous_and_a_running_build(tmp_path, home):
    it, _ = _item(tmp_path)
    s = iu.status(it)
    assert s["previous"] == "" and not s["running"] and s["current"] == "v0.46.2" and s["target"] == NEW
    assert iu.update(it)["ok"]
    s = iu.status(it)
    assert s["previous"] == "v0.46.2" and s["current"] == NEW and not s["running"] and s["target"] == ""


# ---- the page's view carries the item's status (the server side of the Update and Go back keys) -------------------------
def test_the_render_view_carries_the_runner_item_status(tmp_path, home):
    import crissa_render_page as rp
    v = rp.view(home, env={}, free=100.0, updates=[], engine_updates=[])
    assert v["runner_item"]["current"] == "v0.46.2" and v["runner_item"]["previous"] == "" and v["runner_item"]["running"] is False
