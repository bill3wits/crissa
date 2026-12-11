"""The choice "Use the newest ComfyUI (not tested by the kit)" (build 28, B7; lib/crissa_render_newest.py).

Step 1: the choice is stored in the Render page's own settings file, its shipped default comes from the switch
CRISSA_RENDER_NEWEST_RUNNER (default off), and with it off every view the page and the tool read is what it was before.
NO NETWORK, NO CARD, NO REAL INSTALL: a temp home and fakes."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_item_update_20261210 as T  # noqa: E402
import crissa_item_update as iu  # noqa: E402
import crissa_render_newest as nw  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_runner as rr  # noqa: E402

ON = {"CRISSA_RENDER_RUNNER_PULL": "1"}
SHIPPED_PINS = rr.PIN_FILE                   # the kit's own pin file (the fixture below swaps in a stand-in)


def stand_in_pin_file(folder) -> Path:
    """The shipped pin file with the second pin's set unproven again. These tests model the mechanism of "a release newer than
    the TESTED version": with the shipped file the tested version is now v0.48.1, which is the newest release today, so they
    run against a stand-in where the tested version is v0.46.2 and v0.48.1 is built in but not proven. What the shipped file
    says is tested by the tests at the end of this file and in test_runner_pins_20261210.py."""
    d = json.loads(rr.PIN_FILE.read_text())
    d["pins"][1]["works_with"]["proven"] = False
    f = Path(folder) / "pins.json"
    f.write_text(json.dumps(d))
    return f


@pytest.fixture(autouse=True)
def tested_is_v0462(tmp_path_factory, monkeypatch):
    monkeypatch.setattr(rr, "PIN_FILE", stand_in_pin_file(tmp_path_factory.mktemp("pins")))


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    return h


# ---- step 1: the setting, the switch, the off views ------------------------------------------------------------------------
def test_the_choice_ships_on_when_nothing_is_said(home):
    # the owner's ruling 12-10: "i want newest Comfy button to pull newest if it works here"
    assert nw.chosen(home, env={}) is True


def test_the_switch_sets_the_shipped_default(home):
    assert nw.chosen(home, env={"CRISSA_RENDER_NEWEST_RUNNER": "1"}) is True
    assert nw.chosen(home, env={"CRISSA_RENDER_NEWEST_RUNNER": "0"}) is False


def test_unticked_or_switched_off_is_the_tested_version_behaviour_exactly(home):
    assert nw.set_chosen(home, False)["ok"]
    assert nw.chosen(home, env={}) is False and nw.offered(home, {}) == {"ok": False, "off": True, "why": "", "cause": ""}
    assert nw.offered_rows(home, {}) == [] and nw.view_part(home, {}) == {"on": False}


def test_the_persons_tick_wins_over_the_switch_both_ways(home):
    assert nw.set_chosen(home, True)["ok"]
    assert nw.chosen(home, env={"CRISSA_RENDER_NEWEST_RUNNER": "0"}) is True
    assert nw.set_chosen(home, False)["ok"]
    assert nw.chosen(home, env={"CRISSA_RENDER_NEWEST_RUNNER": "1"}) is False


def test_the_tick_lives_in_the_render_pages_own_settings_file_and_keeps_its_other_keys(home):
    f = home / "render" / "page.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"brief": "a red door", "engine": "sdxl"}))
    nw.set_chosen(home, True)
    d = json.loads(f.read_text())
    assert d["newest_runner"] is True and d["brief"] == "a red door" and d["engine"] == "sdxl"
    assert rp.load(home)["newest_runner"] is True and rp.load(home)["brief"] == "a red door"


def test_a_broken_settings_file_means_the_default(home):
    f = home / "render" / "page.json"
    f.parent.mkdir(parents=True)
    f.write_text("{not json")
    assert nw.chosen(home, env={}) is True


def test_the_page_action_stores_the_tick_and_refuses_a_non_answer(home):
    got = rp.act("newest_runner", {"on": False}, home, env=ON)
    assert got["ok"] and nw.chosen(home, env={}) is False
    got = rp.act("newest_runner", {"on": True}, home, env=ON)
    assert got["ok"] and nw.chosen(home, env={}) is True
    assert not rp.act("newest_runner", {}, home, env=ON)["ok"]
    assert not rp.act("newest_runner", {"on": "maybe"}, home, env=ON)["ok"]


def _off_view(home, env):
    return rp.view(home, env=env, free=100.0, updates=[], engine_updates=[])


def test_with_the_choice_off_the_views_are_what_they_were(home, tmp_path):
    T._install(home, "v0.46.2", current="v0.46.2")
    env = dict(ON, CRISSA_RENDER_NEWEST_RUNNER="0", CRISSA_RENDER_UPDATES="0")
    v = _off_view(home, env)
    assert v["newest_runner"] == {"on": False}
    # the runner item and the rows are exactly what the kit's tested list gives, nothing more
    ri = dict(v["runner_item"])
    assert ri == dict(iu.status(rp._runner_item(home, env)), align=rp._align_view(home, env))
    assert [r["version"] for r in rp._runner_item(home, env).rows()] == [p["version"] for p in rr.pins() if rr.is_proven(p)]
    assert not any("newest" in k or "untested" in k for k in ri)
    # and the only new key of the whole view is the one that draws the tick
    base = {k for k in v if k != "newest_runner"}
    assert "runner_item" in base and "newest_runner" not in ri


def test_the_page_draws_one_tick_and_one_line_for_it():
    html = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
    assert "Use the newest ComfyUI (not tested by the kit)" in html and 'action: "newest_runner"' in html


def test_the_action_is_known_to_the_page():
    assert "newest_runner" in rp.ACTIONS


# ---- step 2: which release, and the build the kit has no lock for ------------------------------------------------------------
import subprocess  # noqa: E402

import crissa_render_updates as ru  # noqa: E402

PROVEN = rr.pins()[0]                       # v0.46.2: the tested pin of the stand-in file
TAGS = [{"name": "v0.49.0"}, {"name": "v0.48.3"}, {"name": "v0.46.2"}, {"name": "nightly"}]
HEAD = "ab" * 20


def _fetcher(tags=None, seen=None, boom=False):
    def fetch(url):
        if seen is not None:
            seen.append(url)
        if boom:
            raise OSError("offline")
        return TAGS if tags is None else tags
    return fetch


def test_the_newest_tag_comes_from_the_tested_pins_own_repository_through_the_update_finder(home):
    seen = []
    got = nw.row_for(home, env={}, fetch=_fetcher(seen=seen), now=1000.0, failed={})
    assert got["ok"] and got["tag"] == "v0.49.0"
    assert seen == ["https://api.github.com/repos/comfyanonymous/ComfyUI/tags?per_page=20"]
    assert PROVEN["repo"].endswith("comfyanonymous/ComfyUI")
    # a second ask inside the cadence reads the finder's cache: no second call
    nw.row_for(home, env={}, fetch=_fetcher(seen=seen), now=1060.0, failed={})
    assert len(seen) == 1


def test_the_row_is_the_tested_pin_without_its_commit_and_hashes(home):
    row = nw.row_for(home, env={}, fetch=_fetcher(), now=1000.0, failed={})["row"]
    assert row["version"] == row["tag"] == "v0.49.0" and row["untested"] is True and row["unlocked"] is True
    assert row["commit"] == "" and row["repo"] == PROVEN["repo"] and row["lock"] == PROVEN["lock"]
    for k in ("python", "index", "torch_index", "check", "ports", "need_gb", "size_gb", "versions", "works_with"):
        assert row.get(k) == PROVEN.get(k), k


def test_a_release_the_kit_already_lists_keeps_its_own_lock(home):
    listed = [p for p in rr.pins() if not rr.is_proven(p)]
    if not listed:
        pytest.skip("no unproven pin is listed")
    row = nw.row_for(home, env={}, fetch=_fetcher(tags=[{"name": listed[0]["version"]}]), now=1000.0, failed={})["row"]
    assert row["untested"] is True and not row.get("unlocked") and row["commit"] == listed[0]["commit"]


def test_every_refusal_is_one_plain_sentence(home):
    off = nw.row_for(home, env={}, fetch=_fetcher(boom=True), now=1000.0, failed={})
    home2, home3 = home.parent / "h2", home.parent / "h3"
    assert not off["ok"] and "could not be read" in off["why"] and "nothing was changed" in off["why"]
    none = nw.row_for(home2, env={}, fetch=_fetcher(tags=[{"name": "v0.46.2"}, {"name": "v0.45.0"}]), now=5000.0, failed={})
    assert not none["ok"] and none["why"] == "No ComfyUI release newer than the tested %s is out." % PROVEN["version"]
    failed = {"v0.49.0": {"why": "the first job ended in an error", "at": 1_800_000_000.0}}
    tried = nw.row_for(home3, env={}, fetch=_fetcher(), now=9000.0, failed=failed)
    assert not tried["ok"] and "v0.49.0 was tried here" in tried["why"] and "did not work" in tried["why"] \
        and "the first job ended in an error" in tried["why"] and "not taken again by itself" in tried["why"]
    for w in (off["why"], none["why"], tried["why"]):
        assert w.endswith(".") and "\n" not in w


def test_the_finder_stays_off_in_the_suite_so_no_connection_is_made(home):
    got = nw.row_for(home, env={"CRISSA_RENDER_UPDATES": "0"}, fetch=None, now=1000.0, failed={})
    assert not got["ok"] and "could not be read" in got["why"]


class Build(T.Steps):
    """T.Steps plus what a real clone and install of an unlisted release makes."""

    def __init__(self, fail_pip="", requirements=True, **kw):
        super().__init__(commit=HEAD, **kw)
        self.fail_pip, self.requirements = fail_pip, requirements

    def __call__(self, argv, **kw):
        got = super().__call__(argv, **kw)
        a = [str(x) for x in argv]
        if "clone" in a and self.requirements:
            (Path(a[-1]) / "requirements.txt").write_text("torch\ntorchvision\naiohttp\n")
        if a[1:3] == ["pip", "install"] and self.fail_pip:
            return subprocess.CompletedProcess(a, 1, "", self.fail_pip)
        return got


def _row(home):
    return nw.row_for(home, env={}, fetch=_fetcher(), now=1000.0, failed={})["row"]


def test_the_install_command_reads_the_releases_own_requirements_with_the_tested_family_held_and_no_hashes(home, tmp_path):
    cmd = [str(x) for x in rr.commands(tmp_path / "b", _row(home))["packages"]]
    assert "--require-hashes" not in cmd
    assert str(tmp_path / "b" / "code" / "requirements.txt") == cmd[cmd.index("-r") + 1]
    assert str(tmp_path / "b" / "constraints.txt") == cmd[cmd.index("-c") + 1]
    assert "--index-url" in cmd and "--extra-index-url" in cmd


def test_the_tested_one_still_installs_by_hash(home, tmp_path):
    cmd = [str(x) for x in rr.commands(tmp_path / "b", PROVEN)["packages"]]
    assert "--require-hashes" in cmd and "-c" not in cmd


def test_the_constraints_hold_the_torch_family_and_nothing_else(home):
    # CHANGED ON PURPOSE (12-10, the real pull of v0.48.0): the constraints also held the tested pin's whole check list
    # (aiohttp, safetensors, pyyaml, sqlalchemy, comfy-aimdo), and a release that pins any of those exactly at a newer
    # version (v0.48.0: comfy-aimdo==0.6.2 against the held 0.6.0) could never be built. Only the torch family is held.
    c = rr.constraints_text(PROVEN)
    lines = dict(x.split("==") for x in c.splitlines() if "==" in x)
    locked = rr.lock_versions((ROOT / PROVEN["lock"]).read_text())
    assert set(lines) <= {"torch", "torchvision", "torchaudio"} and {"torch", "torchvision"} <= set(lines), lines
    for k in lines:
        assert lines[k] == locked[k], k


def _build(tmp_path, home, steps, row=None):
    T._install(home, "v0.46.2", current="v0.46.2")
    it, w = T._item(tmp_path, steps, rows=[PROVEN, row or _row(home)])
    return it, w


def test_a_release_builds_beside_and_the_record_says_it_is_not_tested(tmp_path, home):
    it, _ = _build(tmp_path, home, Build())
    got = iu.build_beside(it, "v0.49.0")
    assert got["ok"] and "not tested by the kit" in got["why"], got
    pp = rr.paths(home, "v0.49.0")
    facts = json.loads(pp["facts"].read_text())
    assert facts["commit"] == HEAD and facts["untested"] is True and facts["tag"] == "v0.49.0"
    cons = (pp["ver"] / "constraints.txt").read_text() if (pp["ver"] / "constraints.txt").exists() else ""
    assert "torch==2.12.0+cu130" in cons
    assert rr._state(home)["current"] == "v0.46.2"                                 # nothing was made current
    assert iu.record(it)["versions"]["v0.49.0"]["untested"] is True
    install = [c for c in it.world.run.calls if c[1:3] == ["pip", "install"]][0]
    assert "--require-hashes" not in install and install[install.index("-c") + 1].endswith("constraints.txt")


def test_the_smoke_test_is_the_same_five_checks_and_says_it_is_not_tested(tmp_path, home):
    it, _ = _build(tmp_path, home, Build())
    assert iu.build_beside(it, "v0.49.0")["ok"]
    got = iu.smoke_test(it, "v0.49.0")
    assert got["ok"], got
    assert [c["name"] for c in got["smoke"]["checks"]] == [
        "the folder is whole", "the code is the pinned commit", "its packages import as locked", "the runner script reads",
        "the workflows' nodes exist in this runner"]
    assert "commit %s" % HEAD[:12] in got["smoke"]["checks"][1]["detail"] and "not tested by the kit" in got["smoke"]["checks"][1]["detail"]


def test_the_smoke_test_fails_when_a_node_of_the_shipped_workflows_is_gone(tmp_path, home):
    it, _ = _build(tmp_path, home, Build())
    assert iu.build_beside(it, "v0.49.0")["ok"]
    (rr.paths(home, "v0.49.0")["code"] / "nodes.py").write_text("NODE_CLASS_MAPPINGS = {'Other': 0}\n")
    got = iu.smoke_test(it, "v0.49.0")
    assert not got["ok"] and "node" in got["why"]


def test_a_build_with_no_requirements_file_says_so_and_leaves_the_working_version(tmp_path, home):
    it, _ = _build(tmp_path, home, Build(requirements=False))
    got = iu.build_beside(it, "v0.49.0")
    assert not got["ok"] and "requirements" in got["why"] and "v0.49.0" in got["why"]
    assert rr._state(home)["current"] == "v0.46.2" and not rr.paths(home, "v0.49.0")["ver"].exists()


def test_constraints_that_cannot_be_met_say_so_and_leave_the_working_version(tmp_path, home):
    it, _ = _build(tmp_path, home, Build(fail_pip="No solution found: torch==2.12.0+cu130 conflicts"))
    got = iu.build_beside(it, "v0.49.0")
    assert not got["ok"] and "tested torch" in got["why"] and "held" in got["why"]
    assert rr._state(home)["current"] == "v0.46.2" and not rr.paths(home, "v0.49.0")["ver"].exists()


def test_a_torch_that_is_not_the_held_one_fails_the_check(tmp_path, home):
    it, _ = _build(tmp_path, home, Build(check={"torch": "9.9.9", "torchvision": "0.27.0+cu130"}))
    got = iu.build_beside(it, "v0.49.0")
    assert not got["ok"] and "torch" in got["why"]


def test_a_tag_that_is_not_a_release_tag_never_reaches_the_command_line():
    for bad in ("v0.49.0; rm -rf ~", "--upload-pack=x", "../x", "v1"):
        assert nw.row_from_tag(PROVEN, bad) is None


def test_only_plain_package_lines_are_installed():
    ok = "torch\ntorchvision\n# a comment\n\ncomfyui-frontend-package==1.59.6\nSQLAlchemy>=2.0\nav>=14.2.0\nnumpy>=1.25.0 ; python_version >= '3.10'\n"
    assert rr.requirements_refusal(ok) == ""
    for bad in ("git+https://example.org/x.git", "https://example.org/x.whl", "-r other.txt", "--index-url https://x/simple",
                "./local", "pkg @ https://example.org/pkg.whl"):
        assert rr.requirements_refusal("torch\n" + bad + "\n") == bad, bad


def test_a_requirements_file_with_a_url_is_refused_before_anything_is_installed(tmp_path, home):
    class Odd(Build):
        def __call__(self, argv, **kw):
            got = super().__call__(argv, **kw)
            if "clone" in [str(x) for x in argv]:
                (Path(str(argv[-1])) / "requirements.txt").write_text("torch\ngit+https://example.org/x.git\n")
            return got
    steps = Odd()
    it, _ = _build(tmp_path, home, steps)
    got = iu.build_beside(it, "v0.49.0")
    assert not got["ok"] and "not a plain package name" in got["why"] and "git+https" in got["why"]
    assert not [c for c in steps.calls if c[1:3] == ["pip", "install"]]


# ---- step 3: the Update key and the Pull key take the newest release, only at a press --------------------------------------
import time  # noqa: E402


class Both(Build):
    """Build, and a rev-parse that names the commit of whatever tag was cloned last (the tested one, or the release)."""

    def __call__(self, argv, **kw):
        a = [str(x) for x in argv]
        if "clone" in a:
            self.tag = a[a.index("--branch") + 1]
        got = super().__call__(argv, **kw)
        if "rev-parse" in a:
            tested = rr.pin()                     # the tested pin of whichever pin file is in force
            return subprocess.CompletedProcess(a, 0, (tested["commit"] if getattr(self, "tag", "") == tested["tag"] else HEAD) + "\n", "")
        return got


def _cache(h, tag="v0.49.0"):
    f = h / "render" / "updates-cache.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"comfyui": {"tag": tag, "at": time.time()}}))


@pytest.fixture
def wired(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    steps = Both()
    w = T._world(tmp_path, steps)
    orig = rp._runner_item

    def patched(home=None, env=None):
        it = orig(home, env)
        it.world.run, it.world.disk, it.world.now, it.world.alive = steps, w.disk, w.now, w.alive
        it.world.env = dict(w.env, **(env or {}))
        it.busy = lambda: ""
        return it
    monkeypatch.setattr(rp, "_runner_item", patched)
    ran = []
    monkeypatch.setattr(rp, "SPAWN", lambda fn: ran.append(fn()))
    env = dict(ON, **{"CRISSA_RENDER_UPDATES": "0", "CRISSA_HOME": str(h), "PATH": w.env["PATH"], "CRISSA_RENDER_COMFY_LOCK": str(tmp_path / "card.lock")})
    return h, env, steps, ran


def test_with_the_choice_off_the_release_is_never_a_row_even_when_it_is_known(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    _cache(h)
    nw.set_chosen(h, False)
    assert [r["version"] for r in rp._runner_item(h, env).rows()] == ["v0.46.2"]
    got = rp.act("update", {"id": "comfyui"}, h, env=env)
    assert not got["ok"] and "tested install is still" in got["error"] and not ran and not steps.calls


def test_with_the_choice_on_the_release_is_the_updates_target_and_the_page_says_so(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    _cache(h)
    nw.set_chosen(h, True)
    assert [r["version"] for r in rp._runner_item(h, env).rows()] == ["v0.46.2", "v0.49.0"]
    v = rp.view(h, env=env, free=100.0, updates=[], engine_updates=[])
    assert v["newest_runner"]["on"] is True and v["newest_runner"]["tag"] == "v0.49.0" and v["newest_runner"]["update"] is True
    assert v["newest_runner"]["line"] == "ComfyUI v0.49.0 is out. Update takes it; the kit has not tested it."
    assert v["runner_item"]["target"] == "v0.49.0"
    assert not steps.calls                                         # a view builds and fetches nothing


def test_the_press_builds_beside_tests_switches_and_puts_it_on_trial(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    _cache(h)
    nw.set_chosen(h, True)
    got = rp.act("update", {"id": "comfyui"}, h, env=env)
    assert got["ok"] and got["updating"] and "not tested by the kit" in got["note"], got
    assert ran and ran[0]["ok"], ran
    assert rr._state(h)["current"] == "v0.49.0" and rr._state(h)["previous"] == "v0.46.2"
    assert rp.view(h, env=env, free=100.0, updates=[], engine_updates=[])["runner_item"]["trial"]["version"] == "v0.49.0"
    assert (h / "render" / "runner" / "v0.46.2").is_dir()          # the working version is untouched


def test_a_failed_build_leaves_the_working_version_current(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    _cache(h)
    nw.set_chosen(h, True)
    steps.fail_pip = "No solution found"
    rp.act("update", {"id": "comfyui"}, h, env=env)
    assert ran[0]["ok"] is False and "tested torch" in ran[0]["why"]
    assert rr._state(h)["current"] == "v0.46.2" and not rr.paths(h, "v0.49.0")["ver"].exists()


def test_with_the_choice_on_and_nothing_newer_the_press_says_why(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    _cache(h, "v0.46.2")
    nw.set_chosen(h, True)
    got = rp.act("update", {"id": "comfyui"}, h, env=env)
    assert not got["ok"] and got["error"] == "No ComfyUI release newer than the tested v0.46.2 is out." and not ran


def test_a_release_that_failed_on_trial_is_not_offered_again(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    _cache(h)
    nw.set_chosen(h, True)
    rec = h / "render" / "runner" / "item-update.json"
    rec.write_text(json.dumps({"versions": {}, "failed_on_trial": {"v0.49.0": {"why": "the first job ended in an error", "at": 1_800_000_000.0}}}))
    assert [r["version"] for r in rp._runner_item(h, env).rows()] == ["v0.46.2"]
    got = rp.act("update", {"id": "comfyui"}, h, env=env)
    assert not got["ok"] and "not taken again by itself" in got["error"] and not ran


def test_pull_with_no_runner_builds_the_newest_first(wired):
    h, env, steps, ran = wired
    _cache(h)
    nw.set_chosen(h, True)
    got = rp.act("runner", {"tick": True}, h, env=env)
    assert got["ok"] and got["pulling"], got
    assert rr._state(h)["current"] == "v0.49.0"
    r = ran[0]
    assert r["ok"] and "v0.49.0" in r["why"] and "not tested by the kit" in r["why"], r
    assert json.loads(rr.paths(h, "v0.49.0")["facts"].read_text())["untested"] is True


def test_pull_falls_back_to_the_tested_version_and_says_so_in_one_sentence(wired, monkeypatch):
    h, env, steps, ran = wired
    _cache(h)
    nw.set_chosen(h, True)

    class OnlyTheRelease(Both):
        def __call__(self, argv, **kw):
            a = [str(x) for x in argv]
            if a[1:3] == ["pip", "install"] and "--require-hashes" not in a:
                return subprocess.CompletedProcess(a, 1, "", "No solution found")
            return super().__call__(argv, **kw)
    steps2 = OnlyTheRelease()
    before = rp._runner_item

    def again(home=None, env2=None):
        it = before(home, env2)
        it.world.run = steps2
        return it
    monkeypatch.setattr(rp, "_runner_item", again)
    rp.act("runner", {"tick": True}, h, env=env)
    assert rr._state(h)["current"] == "v0.46.2"
    r = ran[-1]
    assert r["ok"], r
    assert r["why"].startswith("ComfyUI v0.49.0 did not pass the kit's checks (") and r["why"].endswith(
        "so the tested version v0.46.2 was installed."), r["why"]
    assert "\n" not in r["why"]
    assert iu.record(rp._runner_item(h, env))["last_update"]["why"] == r["why"]      # the page shows it under the row


def test_pull_with_the_release_unreadable_installs_the_tested_one_and_says_so(wired):
    h, env, steps, ran = wired
    nw.set_chosen(h, True)                                          # no cache, the finder is off in the suite
    rp.act("runner", {"tick": True}, h, env=env)
    assert rr._state(h)["current"] == "v0.46.2"
    assert ran[0]["why"] == "The newest ComfyUI release could not be read, so the tested version v0.46.2 was installed."


def test_pull_with_the_choice_off_is_what_it_was(wired, monkeypatch):
    h, env, steps, ran = wired
    _cache(h)
    nw.set_chosen(h, False)
    calls = []
    monkeypatch.setattr(rr, "pull", lambda hh, **kw: calls.append(kw) or {"ok": True, "why": "", "version": "v0.46.2"})
    got = rp.act("runner", {"tick": True}, h, env=env)
    assert got["ok"] and got["note"] == "Pulling the runner." and len(calls) == 1 and "p" not in calls[0]
    assert not steps.calls and "last_update" not in iu.record(rp._runner_item(h, env))


def test_the_page_draws_the_line_and_the_key_for_the_release():
    html = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
    section = html[html.index("function paintUpdates"):html.index("async function pressUpdate")]
    assert "newest_runner" in section and "upnewest-" in section and "tick" not in section
    assert "upbacktested-" in section and "upcurrent-" in section


# ---- the choice ships ON (the owner's ruling): what a default-on world does ------------------------------------------------
def test_by_default_the_page_shows_the_tick_ticked_and_nothing_runs_by_itself(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    _cache(h)
    v = rp.view(h, env=env, free=100.0, updates=[], engine_updates=[])
    assert v["newest_runner"]["on"] is True and v["newest_runner"]["tag"] == "v0.49.0"
    assert not steps.calls and not ran and rr._state(h)["current"] == "v0.46.2"      # a view, a poll or a kit update builds nothing


def test_a_first_pull_with_no_network_goes_straight_to_the_tested_version(wired, monkeypatch):
    h, env, steps, ran = wired
    env = dict(env, CRISSA_RENDER_UPDATES="1")                 # the finder is allowed to look: and the network is down
    calls = []

    def down(url):
        calls.append(url)
        raise OSError("no network")
    monkeypatch.setattr(ru, "http_fetch", down)
    got = rp.act("runner", {"tick": True}, h, env=env)
    assert got["ok"] and got["pulling"]
    assert rr._state(h)["current"] == "v0.46.2"
    assert ran[0]["ok"] and ran[0]["why"] == "The newest ComfyUI release could not be read, so the tested version v0.46.2 was installed."
    assert len(calls) == 1 and not [c for c in steps.calls if "v0.4" in " ".join(c) and "v0.46.2" not in " ".join(c)]
    assert steps.calls and all("v0.49" not in " ".join(c) for c in steps.calls)


def test_the_update_key_with_no_network_changes_nothing(wired, monkeypatch):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    monkeypatch.setattr(ru, "http_fetch", lambda url: (_ for _ in ()).throw(OSError("no network")))
    got = rp.act("update", {"id": "comfyui"}, dict(env, CRISSA_RENDER_UPDATES="1") and h, env=dict(env, CRISSA_RENDER_UPDATES="1"))
    assert not got["ok"] and not ran and not steps.calls and rr._state(h)["current"] == "v0.46.2"


# ---- step 4: R5 (an untested runner current), R6 (Clean House), the hover words ---------------------------------------------
def _untested_current(h, version="v0.49.0", previous="v0.46.2"):
    T._install(h, "v0.46.2", current="v0.46.2")
    T._install(h, version, current=version, previous=previous)
    rr.paths(h, version)["facts"].write_text(json.dumps({"version": version, "commit": HEAD, "untested": True}))


def test_an_untested_runner_current_is_never_called_behind_and_never_pulled_back(wired):
    h, env, steps, ran = wired
    _untested_current(h)
    _cache(h, "v0.49.0")
    v = rp.view(h, env=env, free=100.0, updates=[], engine_updates=[])
    assert v["runner_item"]["align"]["behind"] is False
    plan = iu.plan_alignment(rp._align_world(h, env))
    assert plan["behind"] is False and "newer than this kit's tested set, left as it is" in plan["line"]
    assert rp.act("update", {"id": "comfyui"}, h, env=env)["ok"] is False and not ran and not steps.calls
    assert rr._state(h)["current"] == "v0.49.0"


def test_the_untested_runner_is_named_as_such_wherever_it_is_named(wired):
    h, env, steps, ran = wired
    _untested_current(h)
    _cache(h, "v0.49.0")
    n = rp.view(h, env=env, free=100.0, updates=[], engine_updates=[])["newest_runner"]
    assert n["untested_current"] == "v0.49.0" and "not tested by the kit" in n["current_line"] and "v0.49.0" in n["current_line"]
    assert "not tested by the kit" in rr.status(h)["hover"] and "v0.49.0" in rr.status(h)["hover"]


def test_with_the_choice_turned_off_the_page_offers_the_way_back_to_the_tested_version(wired):
    h, env, steps, ran = wired
    _untested_current(h)
    nw.set_chosen(h, False)
    n = rp.view(h, env=env, free=100.0, updates=[], engine_updates=[])["newest_runner"]
    assert n["on"] is False and n["untested_current"] == "v0.49.0" and n["tested"] == "v0.46.2"
    assert n["back_line"] == "Go back to the tested version v0.46.2." and n["back"] == "go_back"
    assert not steps.calls and rr._state(h)["current"] == "v0.49.0"               # offered, never done by itself
    got = rp.act("go_back", {}, h, env=env)
    assert got["ok"] and rr._state(h)["current"] == "v0.46.2"


def test_the_way_back_with_no_kept_tested_version_is_the_update_road(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.49.0", current="v0.49.0")
    rr.paths(h, "v0.49.0")["facts"].write_text(json.dumps({"version": "v0.49.0", "commit": HEAD, "untested": True}))
    nw.set_chosen(h, False)
    n = rp.view(h, env=env, free=100.0, updates=[], engine_updates=[])["newest_runner"]
    assert n["back"] == "update" and n["back_line"] == "Go back to the tested version v0.46.2."
    got = rp.act("update", {"id": "comfyui"}, h, env=env)
    assert got["ok"] and "tested v0.46.2" in got["note"], got
    assert ran[0]["ok"] and rr._state(h)["current"] == "v0.46.2" and rr._state(h)["previous"] == "v0.49.0"


def test_a_tested_runner_current_adds_nothing_to_the_off_view(wired):
    h, env, steps, ran = wired
    T._install(h, "v0.46.2", current="v0.46.2")
    nw.set_chosen(h, False)
    assert rp.view(h, env=env, free=100.0, updates=[], engine_updates=[])["newest_runner"] == {"on": False}


def test_clean_house_lists_an_untested_version_like_any_other_and_never_the_two_in_use(tmp_path):
    import crissa_clean_house as ch
    h = tmp_path / "home"
    h.mkdir()
    _untested_current(h, "v0.49.0", previous="v0.46.2")
    T._install(h, "v0.48.7", current=None)
    rr.paths(h, "v0.48.7")["facts"].write_text(json.dumps({"version": "v0.48.7", "commit": HEAD, "untested": True}))
    it, _ = T._item(tmp_path, rows=[PROVEN])
    rows = {r["id"]: r for r in ch.survey(ch.Roots(home=h, items=[it]))["rows"]}
    cur, prev, old = rows["version:render-runner:v0.49.0"], rows["version:render-runner:v0.46.2"], rows["version:render-runner:v0.48.7"]
    assert cur["removable"] is False and cur["in_use"] and "not tested by the kit" in cur["title"]
    assert prev["removable"] is False
    assert old["removable"] is True and "not tested by the kit" in old["title"]
    got = ch.remove(ch.Roots(home=h, items=[it]), ["version:render-runner:v0.49.0", "version:render-runner:v0.46.2"], confirm=True)
    assert rr.paths(h, "v0.49.0")["ver"].is_dir() and rr.paths(h, "v0.46.2")["ver"].is_dir(), got


def test_the_disk_gate_counts_the_build_as_it_always_did(tmp_path, home):
    T._install(home, "v0.46.2", current="v0.46.2")
    it, _ = T._item(tmp_path, Build(), rows=[PROVEN, _row(home)], pct=89)
    got = iu.build_beside(it, "v0.49.0")
    assert not got["ok"] and "89%" in got["why"]
    it2, _ = T._item(tmp_path, Build(), rows=[PROVEN, _row(home)], free=5e9)
    got = iu.build_beside(it2, "v0.49.0")
    assert not got["ok"] and "needs 12 GB free" in got["why"]


# ---- B7 fix: a first pull of the newest release whose first job fails (no version to go back to) ------------------------------
FAILED_LINE = "ComfyUI v0.49.0 did not draw on this computer. The Pull key now installs the tested version."


def _first_pull_then_failed_job(wired):
    h, env, steps, ran = wired
    _cache(h)
    nw.set_chosen(h, True)
    assert rp.act("runner", {"tick": True}, h, env=env)["ok"]
    assert rr._state(h)["current"] == "v0.49.0" and not rr._state(h).get("previous")
    rp._trial_after_job(h, False, "the first job ended in an error")
    return h, env, steps, ran


def test_a_first_job_that_fails_with_nothing_to_go_back_to_marks_the_release_and_says_what_the_key_does(wired):
    h, env, steps, ran = _first_pull_then_failed_job(wired)
    it = rp._runner_item(h, env)
    assert "v0.49.0" in iu.failed_on_trial(it)
    assert iu.status(it)["rolled_back_line"] == FAILED_LINE
    assert iu.status(it)["trial"] == {}
    assert rr._state(h)["current"] == "v0.49.0"                     # nothing is switched without a press


def test_the_page_shows_the_pull_key_with_the_sentence_and_the_press_installs_the_tested_version(wired):
    h, env, steps, ran = _first_pull_then_failed_job(wired)
    st = rr.status(h)
    assert st["state"] == "failed" and st["hover"] == FAILED_LINE, st
    n = len(ran)
    got = rp.act("runner", {"tick": True}, h, env=env)
    assert got["ok"] and got["pulling"], got
    assert rr._state(h)["current"] == "v0.46.2", rr._state(h)
    assert ran[n]["ok"], ran[n]
    assert rr.status(h)["state"] == "ready"


def test_the_failed_release_is_never_taken_again_by_itself_and_clean_house_lists_it_as_removable(wired):
    import crissa_clean_house as ch
    h, env, steps, ran = _first_pull_then_failed_job(wired)
    rp.act("runner", {"tick": True}, h, env=env)
    it = rp._runner_item(h, env)
    assert "v0.49.0" not in [r["version"] for r in it.rows()]
    rows = {r["id"]: r for r in ch.survey(ch.Roots(home=h, items=[it]))["rows"]}
    row = rows["version:render-runner:v0.49.0"]
    assert row["removable"] is True and not row["in_use"], row
    assert rows["version:render-runner:v0.46.2"]["removable"] is False


def test_offline_stops_the_pull_and_its_tested_version_fall_back(wired):
    h, env, steps, ran = wired
    _cache(h)
    nw.set_chosen(h, True)
    off = dict(env, CRISSA_OFFLINE="1")
    got = rp.act("runner", {"tick": True}, h, env=off)
    assert not got["ok"] and got["error"] == "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched or built.", got
    assert not ran and not steps.calls and not rr._state(h).get("current")
    it = rp._runner_item(h, off)
    got = nw.pull_newest(it, h, off)                                # even when called past the page
    assert not got["ok"] and "Offline mode is on" in got["why"] and not steps.calls


# ---- the SHIPPED pins: both sets are proven, the tested version is v0.48.1 (b28, 12-10) --------------------------------------
def test_with_the_shipped_pins_only_a_release_newer_than_v0_48_1_is_offered_and_it_is_not_tested(home, monkeypatch):
    monkeypatch.setattr(rr, "PIN_FILE", SHIPPED_PINS)
    tested = rr.pin()
    assert tested["version"] == "v0.48.1" and not rr.newer_unproven()
    same = nw.row_for(home, env={}, fetch=_fetcher(tags=[{"name": "v0.48.1"}, {"name": "v0.46.2"}]), now=1000.0, failed={})
    assert not same["ok"] and same["why"] == "No ComfyUI release newer than the tested v0.48.1 is out."
    newer = nw.row_for(home.parent / "h2", env={}, fetch=_fetcher(), now=1000.0, failed={})     # a home of its own: the finder caches
    assert newer["ok"] and newer["row"]["version"] == "v0.49.0" and newer["row"]["untested"] is True
    assert newer["row"]["lock"] == tested["lock"] and newer["row"]["commit"] == ""


def test_with_the_shipped_pins_the_tested_runner_is_never_called_not_tested(home, monkeypatch):
    monkeypatch.setattr(rr, "PIN_FILE", SHIPPED_PINS)
    T._install(home, "v0.48.1", current="v0.48.1")
    got = nw.view_part(home, {})
    assert "untested_current" not in got and "current_line" not in got
    assert not rr.untested_version(home, "v0.48.1")


def test_a_first_pull_when_the_newest_release_is_the_tested_one_installs_it_and_says_so_plainly(wired, monkeypatch):
    monkeypatch.setattr(rr, "PIN_FILE", SHIPPED_PINS)
    h, env, steps, ran = wired
    _cache(h, "v0.48.1")
    nw.set_chosen(h, True)
    rp.act("runner", {"tick": True}, h, env=env)
    assert rr._state(h)["current"] == "v0.48.1"
    assert ran[0]["ok"] and ran[0]["why"] == "No ComfyUI release newer than the tested v0.48.1 is out, so the tested version v0.48.1 was installed."
    assert not [c for c in steps.calls if "clone" in c and "v0.46.2" in c]
