"""The runner pull and the engine-files pull JOINED on one Render row (build 26; CRISSA_RENDER_RUNNER_PULL with
CRISSA_RENDER_PULL). A comfy row is wired only when BOTH are there: the runner (a hand-set CRISSA_RENDER_COMFY_RUNNER
always wins; else render.json's "runner"; else the pulled one) and its files; "why" names the runner first, then the
files. NO NETWORK, NO CARD: the runner is built by a stand-in, the files are small stand-ins on a tested list."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))

import crissa_render_comfy as rc  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_runner as rr  # noqa: E402
from test_render_runner_20261205 import Steps, _pin  # noqa: E402

QWEN = "qwen-image-2512"


def _rig(tmp_path, *, files_ready: bool, **kv):
    """A home, a models folder (with the files placed or not), a tested list naming them, and the env with every
    switch on."""
    h = tmp_path / "home"
    (h / "render").mkdir(parents=True, exist_ok=True)
    models = tmp_path / "models"
    files = []
    for i, (sub, n) in enumerate((("diffusion_models", 4000), ("vae", 3000))):
        data = os.urandom(n)
        name = "part%d.safetensors" % i
        if files_ready:
            p = models / sub / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        files.append({"name": name, "path": "files/%s/%s" % (sub, name), "subfolder": sub, "size": n,
                      "sha256": hashlib.sha256(data).hexdigest()})
    lst = tmp_path / "tested-pulls.json"
    lst.write_text(json.dumps({"margin_gb": 0, "pulls": [{
        "id": QWEN, "engine": QWEN, "label": "Qwen image", "hub": "http://dead.invalid", "repo": "Org/Repo",
        "revision": "abc123", "license": "Apache-2.0", "need_gb": 30, "files": files}]}))
    (h / "render" / "render.json").write_text(json.dumps({"models": str(models)}))
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    (b / "uv").write_text("#!/bin/sh\n")
    (b / "uv").chmod(0o755)
    env = {"PATH": "%s:/usr/bin:/bin" % b, "CRISSA_HOME": str(h),
           "CRISSA_RENDER_PAGE": "1", "CRISSA_RENDER_COMFY": "1", "CRISSA_RENDER_RUNNER_PULL": "1",
           "CRISSA_RENDER_PULL": "1", "CRISSA_RENDER_PULL_LIST": str(lst)}
    env.update(kv)
    return h, env


def _pull_runner(tmp_path, h, env):
    lock_env = dict(env, CRISSA_RENDER_COMFY_LOCK=str(tmp_path / "card.lock"))
    assert rr.pull(h, runner=Steps(), p=_pin(), env=lock_env)["ok"]


def _row(h, env):
    return next(r for r in rp.engines(60.0, env, h=h)["engines"] if r["id"] == QWEN)


def test_runner_and_files_joined_on_one_row(tmp_path):
    # 1. runner missing + files ready -> not wired, why = the runner
    h, env = _rig(tmp_path / "a", files_ready=True)
    row = _row(h, env)
    assert row["runner"]["state"] == "missing" and row["pull"]["state"] == "ready"
    assert row["wired"] is False and row["why"] == row["runner"]["hover"] and "Pull fetches it" in row["why"]

    # 2. runner ready (pulled) + files not pulled -> not wired, why = the files
    h, env = _rig(tmp_path / "b", files_ready=False)
    _pull_runner(tmp_path / "b", h, env)
    row = _row(h, env)
    assert row["runner"]["state"] == "ready" and row["pull"]["state"] == "not pulled"
    assert row["wired"] is False and row["why"] == "Its files are not pulled yet."

    # 3. both -> wired; the job env carries the pulled runner, its card lock and the models folder
    h, env = _rig(tmp_path / "c", files_ready=True)
    _pull_runner(tmp_path / "c", h, env)
    row = _row(h, env)
    assert row["runner"]["state"] == "ready" and row["pull"]["state"] == "ready"
    assert row["wired"] is True and row["why"] == ""
    assert json.loads((h / "render" / "render.json").read_text())["runner"] == rr.script(h)   # the install merged it
    assert json.loads((h / "render" / "render.json").read_text())["models"] == str(tmp_path / "c" / "models")
    cenv = rp.comfy_env(h, env)
    assert cenv["CRISSA_RENDER_COMFY_RUNNER"] == rr.script(h)
    assert rc.card_lock(cenv) == str(tmp_path / "c" / "card.lock")       # not lost by naming the runner
    assert cenv["CRISSA_RENDER_MODELS"] == str(tmp_path / "c" / "models")


def test_render_json_runner_is_honoured_and_the_env_runner_wins(tmp_path):
    # render.json names a runner (his own, not pulled): the runner counts as ready, with or without the files pull
    h, env = _rig(tmp_path, files_ready=True)
    mine = tmp_path / "my-runner.sh"
    mine.write_text("#!/bin/sh\n")
    (h / "render" / "render.json").write_text(json.dumps({"models": str(tmp_path / "models"), "runner": str(mine)}))
    row = _row(h, env)
    assert row["runner"]["state"] == "ready" and str(mine) in row["runner"]["hover"] and row["wired"] is True
    assert rp.comfy_env(h, env)["CRISSA_RENDER_COMFY_RUNNER"] == str(mine)
    off = dict(env, CRISSA_RENDER_PULL="0")                       # the runner pull alone still reads render.json
    row = _row(h, off)
    assert "pull" not in row and row["runner"]["state"] == "ready" and row["wired"] is True
    assert rp.comfy_env(h, off)["CRISSA_RENDER_COMFY_RUNNER"] == str(mine)
    # a render.json runner that is not on disk does not count
    (h / "render" / "render.json").write_text(json.dumps({"models": str(tmp_path / "models"),
                                                          "runner": str(tmp_path / "gone.sh")}))
    row = _row(h, env)
    assert row["runner"]["state"] == "missing" and row["wired"] is False and row["why"] == row["runner"]["hover"]
    # the hand-set runner always wins: no runner block, the env's runner is the one used
    hand = dict(env, CRISSA_RENDER_COMFY_RUNNER="/some/runner.sh")
    row = _row(h, hand)
    assert "runner" not in row and row["wired"] is True
    assert rp.comfy_env(h, hand)["CRISSA_RENDER_COMFY_RUNNER"] == "/some/runner.sh"


def test_all_switches_off_the_env_is_as_is(tmp_path):
    h, env = _rig(tmp_path, files_ready=True)
    off = dict(env, CRISSA_RENDER_PULL="0", CRISSA_RENDER_RUNNER_PULL="0")
    assert rp.comfy_env(h, off) is off
    row = _row(h, off)
    assert "runner" not in row and "pull" not in row and row["wired"] is False
    assert row["why"] == "No ComfyUI runner set on this machine (CRISSA_RENDER_COMFY_RUNNER)."
