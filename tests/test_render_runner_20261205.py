"""The Render key pulls its RUNNER when absent (build 26, item 2 of share PLAN-20261205-render-included-in-26.md;
lib/crissa_render_runner.py; switch CRISSA_RENDER_RUNNER_PULL, default off).

NO NETWORK, NO CARD: every git / uv / python step goes to a stand-in runner that makes the files the real step would; the
runner script's refusals run the real bash script with RUNNER_DRY=1 (every check, then it prints instead of starting)."""
from __future__ import annotations

import fcntl
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_render_comfy as rc  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_runner as rr  # noqa: E402

PIN = rr.pin(version="v0.46.2")   # these tests pull and update a runner with fakes; they model the kit's first tested pin
rr._real_pull = rr.pull          # the page test stands a fake pull in front of the real one
LOCKED = rr.lock_versions((ROOT / PIN["lock"]).read_text())


def _pin(**kv):
    p = dict(PIN, need_gb=0)
    p.update(kv)
    return p


class Steps:
    """A stand-in for subprocess.run: records every argv and makes what the real step would make."""

    def __init__(self, commit=None, check=None):
        self.calls, self.commit, self.check = [], commit, check

    def __call__(self, argv, **_kw):
        argv = [str(a) for a in argv]
        self.calls.append(argv)
        out, rc_ = "", 0
        if "clone" in argv:
            code = Path(argv[-1])
            code.mkdir(parents=True)
            (code / "main.py").write_text("# stand-in ComfyUI %s\n" % argv[argv.index("--branch") + 1])
        elif "rev-parse" in argv:
            out = (self.commit or PIN["commit"]) + "\n"
        elif argv[1:2] == ["venv"]:
            py = Path(argv[-1]) / "bin" / "python"
            py.parent.mkdir(parents=True)
            py.write_text("#!/bin/sh\n")
            py.chmod(0o755)
        elif argv[0].endswith("/python") and argv[1] == "-c":
            out = json.dumps(self.check or {"torch": LOCKED["torch"], "torchvision": LOCKED["torchvision"]}) + "\n"
        return subprocess.CompletedProcess(argv, rc_, out, "")


def _env(tmp_path, **kv):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "uv").write_text("#!/bin/sh\n")
    (b / "uv").chmod(0o755)
    e = {"PATH": "%s:/usr/bin:/bin" % b, "CRISSA_HOME": str(tmp_path / "home"),
         "CRISSA_RENDER_COMFY_LOCK": str(tmp_path / "card.lock")}
    e.update(kv)
    return e


def _home(tmp_path):
    h = tmp_path / "home"
    h.mkdir(exist_ok=True)
    return h


# ---- the pin ---------------------------------------------------------------------------------------------------------------
def test_the_pin_is_the_proven_comfyui_and_its_lock():
    assert PIN["version"] == PIN["tag"] == "v0.46.2"
    assert PIN["commit"] == "10cdd12609eb17e8a90f2a2dd811b1c82f6107e7"
    assert PIN["license"] == "GPL-3.0"
    assert LOCKED["torch"] == "2.12.0+cu130" and len(LOCKED) == 103
    assert set(PIN["ports"]) == set(range(8460, 8466))


def test_a_pull_with_no_pin_given_fetches_the_newest_proven_pin_and_its_own_lock(tmp_path):
    """b28, 12-10: both sets are proven, so a fresh pull is v0.48.1 at its own commit and its own hashed lock."""
    newest = rr.pin()
    assert newest["version"] == "v0.48.1"
    lock = rr.lock_versions((ROOT / newest["lock"]).read_text())

    class Newest(Steps):
        def __call__(self, argv, **kw):
            argv = [str(a) for a in argv]
            if argv[0].endswith("/python") and argv[1:2] == ["-c"]:
                self.calls.append(argv)
                return subprocess.CompletedProcess(argv, 0, json.dumps({"torch": lock["torch"], "torchvision": lock["torchvision"]}) + "\n", "")
            return super().__call__(argv, **kw)
    h, steps = _home(tmp_path), Newest(commit=newest["commit"])
    got = rr.pull(h, runner=steps, env=_env(tmp_path))
    assert got["ok"] and got["version"] == "v0.48.1", got
    clone = next(c for c in steps.calls if "clone" in c)
    assert clone[clone.index("--branch") + 1] == "v0.48.1"
    inst = next(c for c in steps.calls if c[1:3] == ["pip", "install"])
    assert inst[inst.index("-r") + 1] == str(ROOT / newest["lock"]) and "--require-hashes" in inst
    assert rr.status(h)["version"] == "v0.48.1"


# ---- the pull: lock + pinned tag ---------------------------------------------------------------------------------------------
def test_pull_uses_the_pinned_tag_the_commit_check_and_the_lock(tmp_path):
    h, steps = _home(tmp_path), Steps()
    got = rr.pull(h, runner=steps, p=_pin(), env=_env(tmp_path))
    assert got["ok"], got
    clone = next(c for c in steps.calls if "clone" in c)
    assert clone[clone.index("--branch") + 1] == "v0.46.2" and PIN["repo"] in clone and "--depth" in clone
    assert any("rev-parse" in c for c in steps.calls)
    inst = next(c for c in steps.calls if c[1:3] == ["pip", "install"])
    assert inst[inst.index("-r") + 1] == str(ROOT / PIN["lock"])
    assert PIN["torch_index"] in inst and "unsafe-best-match" in inst
    pp = rr.paths(h, "v0.46.2")
    assert (pp["code"] / "main.py").is_file() and pp["script"].is_file() and pp["extra"].is_file()
    facts = json.loads(pp["facts"].read_text())
    assert facts["commit"] == PIN["commit"] and facts["license"] == "GPL-3.0"
    assert rr.script(h) == str(pp["script"])
    assert rr.card_lock(h) == str(tmp_path / "card.lock")


def test_pull_refuses_code_that_is_not_the_pinned_commit(tmp_path):
    h = _home(tmp_path)
    got = rr.pull(h, runner=Steps(commit="0" * 40), p=_pin(), env=_env(tmp_path))
    assert not got["ok"] and "pinned commit" in got["why"]
    assert not rr.paths(h, "v0.46.2")["ver"].exists() and rr.script(h) == ""
    assert rr.status(h)["state"] == "failed"


def test_pull_refuses_packages_not_as_locked(tmp_path):
    h = _home(tmp_path)
    got = rr.pull(h, runner=Steps(check={"torch": "2.11.0", "torchvision": LOCKED["torchvision"]}), p=_pin(),
                  env=_env(tmp_path))
    assert not got["ok"] and "torch" in got["why"]
    assert rr.script(h) == ""


def test_pull_refuses_short_disk(tmp_path):
    got = rr.pull(_home(tmp_path), runner=Steps(), p=_pin(need_gb=10 ** 9), env=_env(tmp_path))
    assert not got["ok"] and "GB free" in got["why"]


def test_one_pull_at_a_time(tmp_path):
    h = _home(tmp_path)
    pp = rr.paths(h, "v0.46.2")
    pp["base"].mkdir(parents=True)
    with open(pp["lock"], "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        got = rr.pull(h, runner=Steps(), p=_pin(), env=_env(tmp_path))
    assert not got["ok"] and "already running" in got["why"]


# ---- build beside ------------------------------------------------------------------------------------------------------------
def _tree(p: Path) -> dict:
    return {str(f.relative_to(p)): (f.read_bytes(), f.stat().st_mtime_ns) for f in sorted(p.rglob("*")) if f.is_file()}


def test_a_second_version_is_built_beside_and_never_touches_the_first(tmp_path):
    h = _home(tmp_path)
    assert rr.pull(h, runner=Steps(), p=_pin(), env=_env(tmp_path))["ok"]
    first = rr.paths(h, "v0.46.2")["ver"]
    before = _tree(first)
    p2 = _pin(version="v0.47.0", tag="v0.47.0", commit="1" * 40)
    assert rr.pull(h, runner=Steps(commit="1" * 40), p=p2, env=_env(tmp_path))["ok"]
    assert _tree(first) == before
    st = json.loads(rr.paths(h, "x")["state"].read_text())
    assert st["current"] == "v0.47.0" and st["previous"] == "v0.46.2"
    assert rr.script(h).endswith("v0.47.0/run-comfy.sh")
    back = rr.go_back(h)
    assert back["ok"] and back["current"] == "v0.46.2"
    assert rr.script(h).endswith("v0.46.2/run-comfy.sh")


def test_a_failed_update_leaves_the_current_runner_in_use(tmp_path):
    h = _home(tmp_path)
    assert rr.pull(h, runner=Steps(), p=_pin(), env=_env(tmp_path))["ok"]
    p2 = _pin(version="v0.47.0", tag="v0.47.0", commit="1" * 40)
    assert not rr.pull(h, runner=Steps(commit="2" * 40), p=p2, env=_env(tmp_path))["ok"]
    assert rr.script(h).endswith("v0.46.2/run-comfy.sh")
    assert not rr.paths(h, "v0.47.0")["ver"].exists()


# ---- the runner script ---------------------------------------------------------------------------------------------------------
def _script(tmp_path):
    h = _home(tmp_path)
    assert rr.pull(h, runner=Steps(), p=_pin(), env=_env(tmp_path))["ok"]
    return h, rr.script(h)


def _free_port():
    for p in PIN["ports"]:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    pytest.skip("every render port is busy on this machine")


def _sh(argv, **env):
    e = dict(os.environ, RUNNER_DRY="1", RENDER_MEM_AVAIL_MIN="0")
    e.update(env)
    return subprocess.run(argv, capture_output=True, text=True, timeout=30, env=e)


def test_the_runner_script_refuses_a_port_outside_the_range(tmp_path):
    h, s = _script(tmp_path)
    for port in ("8188", "8459", "8466", "8000"):
        r = _sh(["flock", str(tmp_path / "card.lock"), "bash", s, port, str(h / "render" / "comfy")])
        assert r.returncode == 2 and "not allowed" in r.stdout, (port, r.stdout)
    assert _sh(["bash", s, "stop", "8188"]).returncode == 2


def test_the_runner_script_refuses_without_the_card_lock(tmp_path):
    h, s = _script(tmp_path)
    port = str(_free_port())
    r = _sh(["bash", s, port, str(h / "render" / "comfy")])
    assert r.returncode == 3 and "card lock" in r.stdout, r.stdout
    gone = _sh(["bash", s, port, str(h / "render" / "comfy")], RENDER_CARD_LOCK=str(tmp_path / "nope.lock"))
    assert gone.returncode == 3 and "no card lock" in gone.stdout


def test_the_runner_script_refuses_a_workdir_outside_the_render_folder(tmp_path):
    h, s = _script(tmp_path)
    r = _sh(["flock", str(tmp_path / "card.lock"), "bash", s, str(_free_port()), str(tmp_path / "elsewhere")])
    assert r.returncode == 2 and "WORKDIR" in r.stdout


def test_the_runner_script_with_the_lock_held_keeps_the_rules(tmp_path):
    h, s = _script(tmp_path)
    port = str(_free_port())
    r = _sh(["flock", str(tmp_path / "card.lock"), "bash", s, port, str(h / "render" / "comfy")])
    assert r.returncode == 0, r.stdout
    cmd = r.stdout
    for rule in ("--listen 127.0.0.1", "--disable-all-custom-nodes", "--disable-api-nodes", "--cache-none",
                 "--reserve-vram 6", "--extra-model-paths-config", "MemoryMax=30G", "--port " + port):
        assert rule in cmd, rule
    assert str(rr.paths(h, "v0.46.2")["py"]) in cmd


# ---- the page --------------------------------------------------------------------------------------------------------------------
def _penv(tmp_path, **kv):
    e = _env(tmp_path, CRISSA_RENDER_PAGE="1", CRISSA_RENDER_COMFY="1", CRISSA_RENDER_RUNNER_PULL="1")
    e.update(kv)
    return e


def _qwen(tmp_path, env):
    return next(r for r in rp.engines(60.0, env, h=_home(tmp_path))["engines"] if r["id"] == "qwen-image-2512")


def test_runner_missing_offers_the_pull_with_the_licence_tick(tmp_path):
    row = _qwen(tmp_path, _penv(tmp_path))
    assert row["wired"] is False
    ru = row["runner"]
    assert ru["state"] == "missing" and ru["words"] == "Runner missing"
    assert "GPL-3.0" in ru["tick"] and "not shipped" in ru["tick"] and "own project" in ru["tick"]
    assert "github.com/comfyanonymous/ComfyUI" in ru["licence"] and "not part of this kit" in ru["licence"]
    for text in (ru["words"], ru["tick"], ru["hover"], ru["licence"], row["why"]):
        assert " her " not in " %s " % text.lower() and " she " not in " %s " % text.lower(), text


def test_the_pull_key_needs_the_tick_then_runs_on_its_own_thread(tmp_path, monkeypatch):
    h, env = _home(tmp_path), _penv(tmp_path)
    no = rp.act("runner", {}, h=h, env=env)
    assert not no["ok"] and no.get("tick") and "GPL-3.0" in no["error"]
    ran = []
    monkeypatch.setattr(rp, "SPAWN", lambda fn: ran.append(fn()))
    monkeypatch.setattr(rr, "pull", lambda hh, env=None, **kw: rr.__dict__["_real_pull"](hh, runner=Steps(), p=_pin(),
                                                                                         env=env))
    yes = rp.act("runner", {"tick": True}, h=h, env=env)
    assert yes["ok"] and yes["pulling"] and ran and ran[0]["ok"]
    row = _qwen(tmp_path, env)
    assert row["runner"]["state"] == "ready" and row["runner"]["words"] == "Runner ready" and row["wired"] is True
    assert rc.runner(env) == rr.script(h) and rc.card_lock(env) == str(tmp_path / "card.lock")



def test_the_row_shows_pulling_and_failed_in_few_words(tmp_path):
    h, env = _home(tmp_path), _penv(tmp_path)
    rr._save(h, {"pull": {"state": "pulling", "step": "packages", "version": "v0.46.2", "pid": os.getppid()}})
    ru = _qwen(tmp_path, env)["runner"]
    assert ru["state"] == "pulling" and ru["words"].startswith("Pulling 2/3 · about 6 GB · ")   # 13:1x: with motion
    assert len(ru["words"].split()) <= 9
    # a pull cut off by a player stop (its process is gone) says so, and the key comes back
    rr._save(h, {"pull": {"state": "pulling", "step": "code", "version": "v0.46.2", "pid": 2 ** 22 + 7}})
    ru = _qwen(tmp_path, env)["runner"]
    assert ru["state"] == "failed" and ru["words"] == "Pull failed" and "cut off" in ru["hover"]
    rr._save(h, {"pull": {"state": "failed", "why": "the code could not be fetched: no network"}})
    ru = _qwen(tmp_path, env)["runner"]
    assert ru["state"] == "failed" and "no network" in ru["hover"]


def test_a_pull_already_running_is_not_started_twice(tmp_path, monkeypatch):
    h, env = _home(tmp_path), _penv(tmp_path)
    rr._save(h, {"pull": {"state": "pulling", "step": "code", "version": "v0.46.2", "pid": os.getppid()}})
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("a second pull started"))
    got = rp.act("runner", {"tick": True}, h=h, env=env)
    assert not got["ok"] and "already" in got["error"]


# ---- switch off = today ------------------------------------------------------------------------------------------------------------
def test_switch_off_is_today(tmp_path, monkeypatch):
    h = _home(tmp_path)
    assert rr.pull(h, runner=Steps(), p=_pin(), env=_env(tmp_path))["ok"]      # even with a runner pulled here
    env = _penv(tmp_path, CRISSA_RENDER_RUNNER_PULL="0")
    row = _qwen(tmp_path, env)
    assert "runner" not in row and row["wired"] is False
    assert row["why"] == "No ComfyUI runner set on this machine (CRISSA_RENDER_COMFY_RUNNER)."
    assert rc.runner(env) == "" and rc.card_lock(env) == str(tmp_path / "card.lock")
    assert rc.card_lock({k: v for k, v in env.items() if k != "CRISSA_RENDER_COMFY_LOCK"}) == ""
    monkeypatch.setattr(rp, "SPAWN", lambda fn: pytest.fail("a pull started with the switch off"))
    got = rp.act("runner", {"tick": True}, h=h, env=env)
    assert not got["ok"] and "off" in got["error"]


def test_a_runner_set_by_hand_wins_over_the_pull(tmp_path):
    env = _penv(tmp_path, CRISSA_RENDER_COMFY_RUNNER="/some/runner.sh")
    row = _qwen(tmp_path, env)
    assert "runner" not in row and rc.runner(env) == "/some/runner.sh"


def test_the_page_draws_the_tick_and_the_pull_key():
    html = (ROOT / "display" / "crissa-render.html").read_text()
    assert 'act("runner"' in html and 'type = "checkbox"' in html and "ru.tick" in html and "ru.words" in html


# ==== 12-05 13:1x round 2 (the foreman): hashes in the lock, progress that moves, the join with item 4 ====================
import hashlib  # noqa: E402
import shutil  # noqa: E402
import zipfile  # noqa: E402

UV = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")


def _wheel(folder: Path, value: int) -> Path:
    """A tiny pure-python wheel, tinypkg 1.0, whose module says V = value (another value = other bytes)."""
    folder.mkdir(parents=True, exist_ok=True)
    w = folder / "tinypkg-1.0-py3-none-any.whl"
    with zipfile.ZipFile(w, "w") as z:
        z.writestr("tinypkg/__init__.py", "V = %d\n" % value)
        z.writestr("tinypkg-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: tinypkg\nVersion: 1.0\n")
        z.writestr("tinypkg-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\n"
                                                  "Tag: py3-none-any\n")
        z.writestr("tinypkg-1.0.dist-info/RECORD", "tinypkg/__init__.py,,\ntinypkg-1.0.dist-info/METADATA,,\n"
                                                   "tinypkg-1.0.dist-info/WHEEL,,\ntinypkg-1.0.dist-info/RECORD,,\n")
    return w


class RealUv(Steps):
    """git is a stand-in; uv and the env's python run for real (a local --find-links folder, no network)."""

    def __call__(self, argv, **kw):
        a = [str(x) for x in argv]
        if a[0] == "git":
            return Steps.__call__(self, argv, **kw)
        self.calls.append(a)
        return subprocess.run(a, capture_output=True, text=True, timeout=kw.get("timeout", 300), env=kw.get("env"))


def _tiny(tmp_path, tamper: bool, hashed: bool = True):
    links = tmp_path / "links"
    w = _wheel(links, 1)
    lock = tmp_path / "tiny.lock"
    if hashed:
        lock.write_text("# a hashed lock\ntinypkg==1.0 \\\n    --hash=sha256:%s\n" % hashlib.sha256(w.read_bytes()).hexdigest())
    else:
        lock.write_text("# a lock of versions only (the 12-05 first lock's form)\ntinypkg==1.0\n")
    if tamper:
        _wheel(links, 2)                                              # same name and version, other bytes
    p = _pin(version="vtiny", tag="vtiny", lock=str(lock), python=sys.executable, find_links=str(links),
             check=["tinypkg"], versions=["tinypkg"], size_gb=0)
    env = _env(tmp_path, UV_CACHE_DIR=str(tmp_path / "uvc"), UV_OFFLINE="1")
    env["PATH"] = "%s:%s" % (Path(UV).parent, env["PATH"])
    return p, env


@pytest.mark.skipif(not Path(UV).is_file(), reason="uv is not on this machine")
def test_a_tampered_wheel_is_refused_by_its_hash(tmp_path):
    h = _home(tmp_path)
    p, env = _tiny(tmp_path, tamper=True)
    got = rr.pull(h, runner=RealUv(), p=p, env=env)
    assert not got["ok"], "the tampered wheel was installed"
    assert "hash" in got["why"].lower(), got["why"]
    assert rr.script(h) == ""
    st = rr.status(h, p=p)
    assert st["state"] == "failed" and "hash" in st["hover"].lower()
    assert "hash" in rr.paths(h, "vtiny")["log"].read_text().lower()


@pytest.mark.skipif(not Path(UV).is_file(), reason="uv is not on this machine")
def test_a_lock_without_hashes_never_installs_a_tampered_wheel(tmp_path):
    h = _home(tmp_path)
    p, env = _tiny(tmp_path, tamper=True, hashed=False)
    got = rr.pull(h, runner=RealUv(), p=p, env=env)
    assert not got["ok"], "a tampered wheel was installed from a lock without hashes"
    assert "hash" in got["why"].lower(), got["why"]
    assert rr.script(h) == ""


@pytest.mark.skipif(not Path(UV).is_file(), reason="uv is not on this machine")
def test_the_true_wheel_installs_with_hashes_required(tmp_path):
    h = _home(tmp_path)
    p, env = _tiny(tmp_path, tamper=False)
    steps = RealUv()
    got = rr.pull(h, runner=steps, p=p, env=env)
    assert got["ok"], got
    inst = next(c for c in steps.calls if c[1:3] == ["pip", "install"])
    assert "--require-hashes" in inst


def test_the_kit_lock_carries_a_sha256_for_every_package():
    text = (ROOT / PIN["lock"]).read_text()
    blocks = [b for b in text.split("\n") if "==" in b and not b.lstrip().startswith("#")]
    assert len(blocks) == 103
    for i, line in enumerate(text.splitlines()):
        if "==" in line and not line.lstrip().startswith("#"):
            nxt = text.splitlines()[i + 1] if i + 1 < len(text.splitlines()) else ""
            assert line.endswith("\\") and "--hash=sha256:" in nxt, line
    assert LOCKED["torch"] == "2.12.0+cu130"


def test_the_packages_progress_moves_while_the_download_grows(tmp_path, monkeypatch):
    h = _home(tmp_path)
    pp = rr.paths(h, "v0.46.2")
    cache = pp["base"] / "uv-cache"
    cache.mkdir(parents=True)
    rr._save(h, {"pull": {"state": "pulling", "step": "packages", "version": "v0.46.2", "pid": os.getppid(),
                          "started": 1000.0, "step_at": 1000.0}})
    monkeypatch.setattr(rr, "DU_EVERY_S", 0.0)
    clock = [1003.0]
    monkeypatch.setattr(rr.time, "time", lambda: clock[0])
    a = rr.status(h)
    assert a["words"].startswith("Pulling 2/3 · about 6 GB · "), a["words"]
    (cache / "part1").write_bytes(b"x" * 5_000_000)                   # a stand-in download writing
    clock[0] = 1005.0
    b = rr.status(h)
    (cache / "part2").write_bytes(b"x" * 20_000_000)
    clock[0] = 1007.0
    c = rr.status(h)
    assert a["words"] != b["words"] != c["words"], (a["words"], b["words"], c["words"])
    assert "MB" in c["words"] and "25" in c["words"]
    assert len(c["words"].split()) <= 10
    assert "so far" in c["hover"] and "started" in c["hover"]


def test_the_runner_reads_the_models_folder_from_the_env_when_set(tmp_path):
    h, s = _script(tmp_path)
    port = str(_free_port())
    work = h / "render" / "comfy"
    r = _sh(["flock", str(tmp_path / "card.lock"), "bash", s, port, str(work)],
            CRISSA_RENDER_MODELS=str(tmp_path / "models-elsewhere"))
    assert r.returncode == 0, r.stdout
    y = work / "extra_model_paths.yaml"
    assert "--extra-model-paths-config %s" % y in r.stdout
    assert "base_path: %s" % (tmp_path / "models-elsewhere") in y.read_text()
    r2 = _sh(["flock", str(tmp_path / "card.lock"), "bash", s, port, str(work)], CRISSA_RENDER_MODELS="")
    assert "--extra-model-paths-config %s" % rr.paths(h, "v0.46.2")["extra"] in r2.stdout


def test_the_install_writes_the_runner_into_render_json_keeping_other_keys(tmp_path):
    h = _home(tmp_path)
    rj = h / "render" / "render.json"
    rj.parent.mkdir(parents=True)
    rj.write_text(json.dumps({"models": "/somewhere/models", "other": 1}))
    assert rr.pull(h, runner=Steps(), p=_pin(), env=_env(tmp_path))["ok"]
    d = json.loads(rj.read_text())
    assert d == {"models": "/somewhere/models", "other": 1, "runner": rr.script(h)}
    p2 = _pin(version="v0.47.0", tag="v0.47.0", commit="1" * 40)
    assert rr.pull(h, runner=Steps(commit="1" * 40), p=p2, env=_env(tmp_path))["ok"]
    assert json.loads(rj.read_text())["runner"].endswith("v0.47.0/run-comfy.sh")
    assert rr.go_back(h)["ok"]
    assert json.loads(rj.read_text())["runner"].endswith("v0.46.2/run-comfy.sh")


# ==== build 27 slice 1: the Render row names the ComfyUI already on this computer =========================================
def _fake_comfy(tmp_path, version="0.38.2"):
    """A stand-in ComfyUI parent (main.py + comfyui_version.py) with its models folder, named by render.json."""
    parent = tmp_path / "someone-elses-comfy"
    (parent / "models").mkdir(parents=True)
    (parent / "main.py").write_text("raise SystemExit('never run by the page')\n")
    (parent / "comfyui_version.py").write_text(
        "# automatically generated\nraise SystemExit('never imported by the page')\n__version__ = \"%s\"\n" % version)
    h = _home(tmp_path)
    (h / "render").mkdir(exist_ok=True)
    (h / "render" / "render.json").write_text(json.dumps({"models": str(parent / "models"), "models_read_only": True}))
    return parent


def test_a_comfyui_already_here_is_found_not_missing_and_not_ready(tmp_path):
    parent = _fake_comfy(tmp_path)
    row = _qwen(tmp_path, _penv(tmp_path))
    ru = row["runner"]
    assert ru["state"] == "found" and "0.38.2" in ru["words"]
    assert str(parent) in ru["hover"] and "0.38.2" in ru["hover"] and "already" in ru["hover"]
    for text in (ru["words"], ru["hover"]):
        assert "v0.46.2" not in text and "0.46.2" not in text, text
        assert "not on this computer" not in text and "Pull fetches" not in text and "Runner missing" not in text, text
    assert row["wired"] is False                                  # found is not ready: nothing starts it yet
    assert "does not start it yet" in row["why"] and "0.38.2" in row["why"]
    assert rr.status(_home(tmp_path))["state"] == "found"


def test_found_is_read_as_text_and_never_run(tmp_path):
    _fake_comfy(tmp_path)                                         # both files raise SystemExit if imported or run
    assert rr.found(_home(tmp_path))["version"] == "0.38.2"


def test_found_needs_main_py_and_a_version_string(tmp_path):
    parent = _fake_comfy(tmp_path)
    (parent / "main.py").unlink()
    assert rr.status(_home(tmp_path))["state"] == "missing"
    (parent / "main.py").write_text("")
    (parent / "comfyui_version.py").write_text("# no version here\n")
    assert rr.status(_home(tmp_path))["state"] == "missing"


def test_no_comfyui_here_is_still_runner_missing(tmp_path):
    h = _home(tmp_path)
    (h / "render").mkdir()
    (h / "render" / "render.json").write_text(json.dumps({"models": str(tmp_path / "nowhere" / "models")}))
    ru = _qwen(tmp_path, _penv(tmp_path))["runner"]
    assert ru["state"] == "missing" and ru["words"] == "Runner missing" and "Pull fetches it" in ru["hover"]


def test_the_kits_own_pulled_runner_beats_a_found_one(tmp_path):
    _fake_comfy(tmp_path)
    assert rr.pull(_home(tmp_path), runner=Steps(), p=_pin(), env=_env(tmp_path))["ok"]
    assert rr.status(_home(tmp_path))["state"] == "ready"


def test_the_page_draws_no_pull_key_for_a_found_runner():
    html = (ROOT / "display" / "crissa-render.html").read_text()
    assert '(ru.state === "missing" || ru.state === "failed")' in html and 'state "found"' in html
    # build 27: the Updates section's key is the only new control; it never brings back the old licence-tick Pull of v0.46.2
    assert 'ru.state === "found"' not in html and 'ru.state !== "ready" && ru.state !== "missing"' not in html
    assert html.count('act("runner"') == 1 and 'action: "update", id' in html
