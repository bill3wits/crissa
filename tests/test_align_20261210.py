"""B6 step 4: ONE TESTED SET. plan_alignment() / align() in lib/crissa_item_update.py with an injected world: a fake fetcher,
a fake builder (the item tests' Steps), tmp roots. No network, no card, no real install."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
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

NEW = T.NEW
OLD_V = "v0.46.2"
sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731
M1, M2 = b"model one, the right bytes", b"model two"
WF_NEW, WF_OLD = b'{"graph": {}}', b'{"graph": {"old": 1}}'


class Fetcher:
    def __init__(self, payload, after=None, fail=None):
        self.payload, self.calls, self.after, self.fail = payload, [], after, fail

    def __call__(self, row, f, part, tick):
        self.calls.append(f["name"])
        if self.fail:
            raise RuntimeError(self.fail)
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(self.payload[f["name"]])
        if self.after:
            self.after()


class FailClone(T.Steps):
    def __call__(self, argv, **kw):
        if "clone" in [str(a) for a in argv]:
            return subprocess.CompletedProcess(argv, 1, "", "fatal: no route")
        return super().__call__(argv, **kw)


class FailScript(T.Steps):
    """The build passes; only the smoke test's run-comfy.sh parse fails."""

    def __call__(self, argv, **kw):
        a = [str(x) for x in argv]
        if a[0] == "bash" and a[1:2] == ["-n"]:
            return subprocess.CompletedProcess(argv, 2, "run-comfy.sh: line 3: syntax error", "")
        return super().__call__(argv, **kw)


def _row_engine(models):
    return {"id": "eng", "engine": "eng", "label": "Test engine", "revision": "abcdef0123456789", "need_gb": 1,
            "files": [{"name": "m1.safetensors", "subfolder": "diffusion_models", "size": len(M1), "sha256": sha(M1)},
                      {"name": "m2.safetensors", "subfolder": "vae", "size": len(M2), "sha256": sha(M2)}]}


def _found(models, row):
    out = []
    for f in row["files"]:
        p = Path(models) / f["subfolder"] / f["name"]
        st = "missing"
        if p.is_file():
            b = p.read_bytes()
            st = "size" if len(b) != f["size"] else ("ok" if sha(b) == f["sha256"] else "sha")
        out.append({"name": f["name"], "state": st, "path": str(p)})
    return out


class Rig:
    def __init__(self, tmp, current=OLD_V, models="right", wf="old", engine=True, steps=None, fetch_kw=None, **world_kw):
        self.tmp = tmp
        self.home = tmp / "home"
        self.models = tmp / "models"
        self.wf_use, self.wf_src = tmp / "wf-use", tmp / "wf-src"
        for d in (self.models, self.wf_use, self.wf_src):
            d.mkdir(parents=True, exist_ok=True)
        self.item, self.w = T._item(tmp, steps=steps, rows=[T._row(NEW, need_gb=world_kw.pop("need_gb", 0))], **world_kw)
        T._install(self.home, OLD_V, current=current if current == OLD_V else OLD_V)
        if current == NEW:
            T._install(self.home, NEW, current=NEW, previous=OLD_V)
        self.eng = _row_engine(self.models)
        (self.wf_src / "a.json").write_bytes(WF_NEW)
        (self.wf_use / "a.json").write_bytes(WF_NEW if wf == "right" else WF_OLD)
        if engine:
            for f in self.eng["files"]:
                d = self.models / f["subfolder"]
                d.mkdir(parents=True, exist_ok=True)
                body = {"m1.safetensors": M1, "m2.safetensors": M2}[f["name"]]
                if models == "wrong1" and f["name"] == "m1.safetensors":
                    body = b"an older m1"
                (d / f["name"]).write_bytes(body)
        self.fetch = Fetcher({"m1.safetensors": M1, "m2.safetensors": M2}, **(fetch_kw or {}))
        want = NEW if current != NEW else NEW
        self.set = {"version": want, "workflows": {"a.json": sha(WF_NEW)}, "engines": ["eng"], "proven": True}
        self.aw = iu.AlignWorld(item=self.item, set=lambda: self.set, engine_row=lambda i: self.eng if i == "eng" else None,
                                models=lambda: self.models, found=lambda row: _found(self.models, row), fetch=self.fetch,
                                sha=lambda p: sha(Path(p).read_bytes()), workflow_dir=self.wf_use,
                                workflow_source=self.wf_src, margin=1000)

    def cur(self):
        return rr._state(self.home).get("current")

    def wf(self):
        return (self.wf_use / "a.json").read_bytes()

    def m1(self):
        return (self.models / "diffusion_models" / "m1.safetensors").read_bytes()


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


# ---- the plan ------------------------------------------------------------------------------------------------------------
def test_nothing_behind_costs_nothing(tmp_path):
    r = Rig(tmp_path, current=NEW, models="right", wf="right")
    plan = iu.plan_alignment(r.aw)
    assert not plan["behind"] and plan["bytes"] == 0 and all(x["action"] == "nothing" for x in plan["rows"])
    got = iu.align(r.aw)
    assert got["ok"] and got["why"] == "Everything is already in line."
    assert r.fetch.calls == [] and r.w.run.calls == []


def test_the_plan_names_each_row_in_plain_words(rig):
    plan = iu.plan_alignment(rig.aw)
    assert [x["id"] for x in plan["rows"]] == ["runner", "engine:eng", "workflows"]
    assert plan["line"] == "Runner 0.46.2 to 0.46.3 (6 GB). Test engine files: already right. Workflows: 1 to replace."
    run = plan["rows"][0]
    assert (run["have"], run["want"], run["action"], run["bytes_to_fetch"]) == (OLD_V, NEW, "build", 6_000_000_000)
    assert plan["rows"][1]["action"] == "nothing" and plan["rows"][2]["action"] == "replace"
    assert plan["behind"] and plan["bytes"] == 6_000_000_000


def test_only_the_runner_behind(tmp_path):
    r = Rig(tmp_path, wf="right")
    got = iu.align(r.aw)
    assert got["ok"], got
    assert r.cur() == NEW and r.fetch.calls == [] and r.wf() == WF_NEW
    assert iu.record(r.item)["trial"]["version"] == NEW and iu.record(r.item)["set_trial"]["runner_to"] == NEW


def test_runner_and_workflows_behind_switch_together(rig):
    got = iu.align(rig.aw)
    assert got["ok"], got
    assert rig.cur() == NEW and rig.wf() == WF_NEW
    assert (rig.item.base / iu.EARLIER_DIR / "a.json").read_bytes() == WF_OLD        # the earlier file is kept in the item's folder
    assert not (rig.wf_use / ("a.json" + iu.NEW_SUFFIX)).exists()
    assert rig.fetch.calls == []                                                      # the model files already matched
    assert "on trial" in got["why"]


def test_a_file_that_differs_is_fetched_alone_and_the_right_one_is_never_fetched_again(tmp_path):
    r = Rig(tmp_path, models="wrong1", wf="right")
    plan = iu.plan_alignment(r.aw)
    e = plan["rows"][1]
    assert e["action"] == "replace" and e["bytes_to_fetch"] == len(M1)
    assert e["words"] == "Test engine: 1 file to replace (0 GB)."
    got = iu.align(r.aw)
    assert got["ok"], got
    assert r.fetch.calls == ["m1.safetensors"]
    assert r.m1() == M1
    assert (r.models / "diffusion_models" / ("m1.safetensors" + iu.OLD_SUFFIX)).read_bytes() == b"an older m1"


def test_an_engine_never_installed_is_not_pulled(tmp_path):
    r = Rig(tmp_path, engine=False, wf="right")
    plan = iu.plan_alignment(r.aw)
    assert plan["rows"][1]["words"] == "Test engine: not installed, nothing to do." and plan["rows"][1]["action"] == "nothing"
    assert iu.align(r.aw)["ok"]
    assert r.fetch.calls == [] and not list(r.models.rglob("*.safetensors"))


def test_no_kit_runner_means_the_runner_row_says_so(tmp_path):
    r = Rig(tmp_path, wf="right")
    rr._save(r.home, {})                                   # no current runner
    row = iu.plan_alignment(r.aw)["rows"][0]
    assert row["action"] == "nothing" and row["words"] == "Runner: not installed, nothing to do."


# ---- a failure before the switch leaves everything as it was ----------------------------------------------------------------
def _as_it_was(r, m1=M1):
    assert r.cur() == OLD_V and r.wf() == WF_OLD and r.m1() == m1
    assert not list(r.models.rglob("*" + iu.OLD_SUFFIX)) and not list(r.wf_use.glob("*" + iu.OLD_SUFFIX))
    assert not list(r.wf_use.glob("*" + iu.NEW_SUFFIX)), "a staged workflow file was left in the kit's folder"
    d = iu.record(r.item)
    assert "trial" not in d and "set_trial" not in d


def test_a_build_that_fails_switches_nothing_and_names_the_row(tmp_path):
    r = Rig(tmp_path, steps=FailClone())
    got = iu.align(r.aw)
    assert not got["ok"] and got["failed"] == "Runner 0.46.3"
    assert got["why"].startswith("Runner 0.46.3 failed: ") and got["why"].endswith("Nothing was switched.")
    _as_it_was(r)


def test_a_smoke_test_that_fails_switches_nothing(tmp_path):
    r = Rig(tmp_path, steps=FailScript())
    got = iu.align(r.aw)
    assert not got["ok"] and "smoke test" in got["why"] and "Nothing was switched." in got["why"]
    _as_it_was(r)


def test_a_fetch_that_fails_after_the_runner_built_switches_nothing(tmp_path):
    r = Rig(tmp_path, models="wrong1", fetch_kw={"fail": "connection reset"})
    got = iu.align(r.aw)
    assert not got["ok"] and got["failed"] == "Test engine" and "connection reset" in got["why"]
    _as_it_was(r, m1=b"an older m1")                         # the runner is built beside, not switched
    assert iu.record(r.item)["versions"][NEW]["status"] == "passed"


def test_a_file_with_the_wrong_sha_is_never_placed(tmp_path):
    r = Rig(tmp_path, models="wrong1")
    r.fetch.payload["m1.safetensors"] = b"x" * len(M1)
    got = iu.align(r.aw)
    assert not got["ok"] and "did not match its listed sha256" in got["why"]
    _as_it_was(r, m1=b"an older m1")


def test_the_switch_is_refused_while_busy_and_nothing_moves(tmp_path):
    r = Rig(tmp_path, models="wrong1")
    r.fetch.after = lambda: setattr(r.w, "busy_now", "A render job is running.")       # a job starts during the build
    got = iu.align(r.aw)
    assert not got["ok"] and got["why"] == ("A render job is running. It is all built and tested; nothing is switched. "
                                            "Try again when it is done.")
    _as_it_was(r, m1=b"an older m1")


def test_busy_before_anything_starts_refuses_up_front(tmp_path):
    r = Rig(tmp_path, busy="A render job is running.")
    got = iu.align(r.aw)
    assert not got["ok"] and got["why"] == "A render job is running. Bringing everything in line waits until it is done."
    assert r.w.run.calls == [] and r.fetch.calls == []


# ---- the gates ------------------------------------------------------------------------------------------------------------
def test_the_disk_gate_counts_the_whole_plan_before_anything_starts(tmp_path):
    r = Rig(tmp_path, models="wrong1", need_gb=12, free=11e9)         # the runner alone needs 12 GB
    got = iu.align(r.aw)
    assert not got["ok"] and got["why"] == "Bringing everything in line needs 12 GB free; 11 GB are free."
    assert r.w.run.calls == [] and r.fetch.calls == []
    _as_it_was(r, m1=b"an older m1")


def test_the_gate_adds_the_runner_and_the_model_files_on_one_drive(tmp_path):
    r = Rig(tmp_path, models="wrong1", need_gb=12, free=12e9 + 500)   # 12 GB + the file (26 bytes) + 1000 margin > free
    got = iu.align(r.aw)
    assert not got["ok"] and got["why"].startswith("Bringing everything in line needs ")
    assert r.w.run.calls == []


def test_a_disk_at_the_kits_gate_refuses(tmp_path):
    r = Rig(tmp_path, pct=95)
    got = iu.align(r.aw)
    assert not got["ok"] and got["why"] == "The disk is at 95%; bringing everything in line waits until it is under 89%."
    assert r.w.run.calls == []


def test_offline_mode_refuses_with_its_sentence(tmp_path):
    r = Rig(tmp_path, CRISSA_OFFLINE="1")
    got = iu.align(r.aw)
    assert not got["ok"] and got["why"] == "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched or built."
    assert r.w.run.calls == [] and r.fetch.calls == []


def test_a_second_alignment_is_refused_while_one_runs(rig):
    rig.item.base.mkdir(parents=True, exist_ok=True)
    held = open(rig.item.base / iu.ALIGN_LOCK, "a+")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        got = iu.align(rig.aw)
        assert not got["ok"] and got["why"] == "Bringing everything in line is already running."
        assert rig.w.run.calls == []
    finally:
        held.close()


def test_an_update_running_refuses_an_alignment(rig):
    rig.item.base.mkdir(parents=True, exist_ok=True)
    held = open(rig.item.base / "update.lock", "a+")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        assert iu.align(rig.aw)["why"] == "An update is already running."
    finally:
        held.close()


# ---- the trial of the whole set -------------------------------------------------------------------------------------------
def test_a_confirmed_trial_keeps_the_whole_set(tmp_path):
    r = Rig(tmp_path, models="wrong1")
    assert iu.align(r.aw)["ok"]
    assert iu.status(r.item)["trial_line"].startswith("v0.46.3 is on trial")
    assert iu.confirm_trial(r.item)["ok"]
    d = iu.record(r.item)
    assert "trial" not in d and "set_trial" not in d and d["alignment"]["moves"]
    assert r.cur() == NEW and r.wf() == WF_NEW and r.m1() == M1


def test_a_failed_first_job_puts_the_whole_set_back(tmp_path):
    r = Rig(tmp_path, models="wrong1")
    assert iu.align(r.aw)["ok"]
    got = iu.trial_failed(r.item, "the first job ended in an error")
    assert got["ok"], got
    assert r.cur() == OLD_V and r.wf() == WF_OLD and r.m1() == b"an older m1"
    assert not list(r.models.rglob("*" + iu.OLD_SUFFIX)) and not list(r.wf_use.glob("*" + iu.OLD_SUFFIX))
    d = iu.record(r.item)
    assert d["rolled_back"]["set"] is True and "trial" not in d and "set_trial" not in d and "alignment" not in d
    assert got["why"] == ("Bringing everything in line did not work (the first job ended in an error). "
                          "Everything is back as it was.")
    assert iu.usable_previous(r.item) == ""                    # the failed runner is never offered as a way back
    assert iu.failed_line(r.item, NEW).startswith("v0.46.3 did not work here on")


def test_a_set_that_moved_only_files_is_also_put_back(tmp_path):
    r = Rig(tmp_path, current=NEW, models="wrong1", wf="old")
    assert iu.align(r.aw)["ok"] and r.cur() == NEW
    assert iu.record(r.item)["set_trial"] and "trial" not in iu.record(r.item)
    assert iu.status(r.item)["trial_line"] == ("The new Render set is on trial: it counts as working after its first "
                                               "finished job.")
    got = iu.trial_failed(r.item, "x")
    assert got["ok"] and r.cur() == NEW and r.wf() == WF_OLD and r.m1() == b"an older m1"


def test_a_job_the_person_stopped_is_neutral(tmp_path, monkeypatch):
    r = Rig(tmp_path, models="wrong1")
    assert iu.align(r.aw)["ok"]
    monkeypatch.setattr(rp, "_runner_item", lambda h=None, env=None: r.item)
    rp._trial_after_job(r.home, False, "stopped", stopped=True)
    d = iu.record(r.item)
    assert d["set_trial"] and d["trial"] and r.cur() == NEW and r.wf() == WF_NEW


def test_the_first_finished_picture_confirms_through_the_page_hook(tmp_path, monkeypatch):
    r = Rig(tmp_path)
    assert iu.align(r.aw)["ok"]
    monkeypatch.setattr(rp, "_runner_item", lambda h=None, env=None: r.item)
    rp._trial_after_job(r.home, True, "")
    assert "set_trial" not in iu.record(r.item) and "trial" not in iu.record(r.item)


def test_a_failed_job_rolls_the_set_back_through_the_page_hook(tmp_path, monkeypatch):
    r = Rig(tmp_path)
    assert iu.align(r.aw)["ok"]
    monkeypatch.setattr(rp, "_runner_item", lambda h=None, env=None: r.item)
    rp._trial_after_job(r.home, False, "no picture")
    assert r.cur() == OLD_V and r.wf() == WF_OLD


def test_go_back_returns_the_whole_set_after_the_trial_too(tmp_path):
    r = Rig(tmp_path, models="wrong1")
    assert iu.align(r.aw)["ok"] and iu.confirm_trial(r.item)["ok"]
    got = iu.rollback(r.item)
    assert got["ok"], got
    assert r.cur() == OLD_V and r.wf() == WF_OLD and r.m1() == b"an older m1"
    assert "alignment" not in iu.record(r.item)


def test_go_back_says_so_when_an_earlier_file_was_removed(tmp_path):
    r = Rig(tmp_path, models="wrong1")
    assert iu.align(r.aw)["ok"] and iu.confirm_trial(r.item)["ok"]
    (r.models / "diffusion_models" / ("m1.safetensors" + iu.OLD_SUFFIX)).unlink()
    got = iu.rollback(r.item)
    assert not got["ok"] and "was removed, so the set cannot go back as a whole" in got["why"]
    assert r.cur() == NEW and r.wf() == WF_NEW                  # nothing moved


def test_the_view_poll_never_reads_a_whole_model_file(tmp_path):
    r = Rig(tmp_path)
    called = []
    r.aw.found = lambda row: called.append("full") or _found(r.models, row)
    r.aw.found_quick = lambda row: [dict(x, state="unread") for x in _found(r.models, row)]
    plan = iu.plan_alignment(r.aw, quick=True)
    assert called == [] and plan["rows"][1]["action"] == "nothing"
