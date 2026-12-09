"""THE RENDER KEY'S RUNNER (build 26, item 2 of share PLAN-20261205-render-included-in-26.md; switch
CRISSA_RENDER_RUNNER_PULL, default off).

A comfy engine row (lib/crissa_render_comfy.py) needs a RUNNER: a script that starts ComfyUI for one job and stops it.
ComfyUI is GPL-3.0, so it is never shipped in the kit: at the person's press (the Render page's Pull key, with a licence
tick) this module fetches the PINNED ComfyUI from its own project and builds it in its own environment under the state
home, from the kit's lock file (config/crissa-render-runner.json + its lock):

    <home>/render/runner/state.json                 {"current", "previous", "pull": {...}}
    <home>/render/runner/<version>/code             the pinned tag, checked against the pinned commit
    <home>/render/runner/<version>/env              its Python environment, built from the lock with uv
    <home>/render/runner/<version>/extra_model_paths.yaml   where its models live (CRISSA_RENDER_MODELS; default
                                                    <home>/render/models; never fetched here)
    <home>/render/runner/<version>/run-comfy.sh     the runner (config/crissa-render-runner/run-comfy.sh.in filled in):
                                                    `run-comfy.sh PORT WORKDIR` stays attached, `run-comfy.sh stop PORT`

BUILD BESIDE (the house's env_rebuild idea, not its code): a pull builds into <version>.building, checks it (the pinned
commit, the locked versions import), and only then renames it to <version> and points state.json's current at it; the
version it replaces stays as previous, its folder untouched, for Go back (go_back()). An update is a new version in the
config: built beside, switched on a pass. One pull at a time (a lock file); a pull cut off by a restart says so and the
next press starts it clean.

Code and Python packages only: no model file is fetched here. Never raises to the page: status() and pull() return
plain words. Pure stdlib (git and uv are run as programs).
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIN_FILE = ROOT / "config" / "crissa-render-runner.json"
TEMPLATE = ROOT / "config" / "crissa-render-runner" / "run-comfy.sh.in"
STEPS = ("code", "packages", "check")
LICENCE_WORDS = ("ComfyUI is fetched from its own project (%s) under its own licence, %s. "
                 "It is not part of this kit and is not shipped with it.")
TICK_WORDS = "ComfyUI, %s: fetched from its own project, not shipped"
_ACTIVE = threading.Event()          # a pull runs in this process


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_RENDER_RUNNER_PULL", "0")).strip().lower() in ("1", "true", "yes", "on")


def pin(path=None) -> dict:
    return json.loads(Path(path or PIN_FILE).read_text(encoding="utf-8"))


def home() -> Path:
    try:
        import crissa_home  # noqa: PLC0415
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def paths(h, version: str) -> dict:
    base = Path(h) / "render" / "runner"
    v = base / version
    return {"base": base, "state": base / "state.json", "lock": base / "pull.lock", "log": base / "pull.log",
            "ver": v, "building": base / (version + ".building"), "code": v / "code", "env": v / "env",
            "py": v / "env" / "bin" / "python", "script": v / "run-comfy.sh", "extra": v / "extra_model_paths.yaml",
            "facts": v / "runner.json"}


def licence_words(p: dict | None = None) -> str:
    p = p or pin()
    return LICENCE_WORDS % (p.get("repo", "").replace("https://", ""), p.get("license", "GPL-3.0"))


def tick_words(p: dict | None = None) -> str:
    return TICK_WORDS % (p or pin()).get("license", "GPL-3.0")


# ---- the state file -------------------------------------------------------------------------------------------------------
def _state(h) -> dict:
    try:
        d = json.loads((Path(h) / "render" / "runner" / "state.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(h, d: dict) -> None:
    f = Path(h) / "render" / "runner" / "state.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def _set_pull(h, **kv) -> None:
    d = _state(h)
    p = dict(d.get("pull") or {})
    p.update(kv)
    d["pull"] = p
    _save(h, d)


def _built(pp: dict) -> bool:
    return pp["py"].is_file() and (pp["code"] / "main.py").is_file() and pp["script"].is_file()


def script(h=None) -> str:
    """The installed current runner script, '' when none is ready."""
    h = h or home()
    cur = str(_state(h).get("current") or "")
    if not cur:
        return ""
    pp = paths(h, cur)
    return str(pp["script"]) if _built(pp) else ""


def card_lock(h=None) -> str:
    """The card lock the installed runner was built with ('' when none is ready)."""
    h = h or home()
    cur = str(_state(h).get("current") or "")
    if not cur or not script(h):
        return ""
    try:
        return str(json.loads(paths(h, cur)["facts"].read_text(encoding="utf-8")).get("card_lock") or "")
    except (OSError, ValueError):
        return ""


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _du_gb(p: Path) -> float:
    tot = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                tot += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return round(tot / 1e9, 1)


DU_EVERY_S = 2.0
_DU: dict = {}


def _bytes_cached(p: Path) -> int:
    """Bytes on disk under p (a du-like walk), read at most every DU_EVERY_S per folder."""
    now = time.time()
    hit = _DU.get(str(p))
    if hit and now - hit[0] < DU_EVERY_S:
        return hit[1]
    tot = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                tot += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    _DU[str(p)] = (now, tot)
    return tot


def _amount(b: int) -> str:
    return "%d MB" % round(b / 1e6) if b < 1e9 else "%.1f GB" % (b / 1e9)


def _clock(s: float) -> str:
    s = max(0, int(s))
    return "%d:%02d" % (s // 60, s % 60)


_VERSION_RE = re.compile(r"""^\s*__version__\s*=\s*['"]([^'"\s]+)['"]""", re.M)


def found(h=None) -> dict:
    """A ComfyUI this computer already has, or {}. Where: the parent of the render setting's "models" folder
    (<home>/render/render.json, crissa_render_pull.setting) when that parent holds main.py and a comfyui_version.py with
    a __version__ string. The version is read as TEXT: nothing is imported, run or started. Never raises."""
    try:
        import crissa_render_pull  # noqa: PLC0415
        models = str(crissa_render_pull.setting(h or home()).get("models") or "").strip()
        if not models:
            return {}
        parent = Path(models).expanduser().parent
        if not (parent / "main.py").is_file():
            return {}
        with open(parent / "comfyui_version.py", encoding="utf-8", errors="replace") as f:
            m = _VERSION_RE.search(f.read(8192))
        return {"dir": str(parent), "version": m.group(1)} if m else {}
    except (OSError, ValueError, ImportError):
        return {}


def status(h=None, p: dict | None = None) -> dict:
    """{"state": missing | found | pulling | failed | ready, "words" (few, for the face), "hover" (the detail), "version",
    "licence", "tick"}. Never raises."""
    h = h or home()
    try:
        p = p or pin()
    except (OSError, ValueError):
        return {"state": "failed", "words": "Runner pin missing", "hover": "The kit's runner pin file is unreadable.",
                "version": "", "licence": "", "tick": ""}
    out = {"version": p["version"], "licence": licence_words(p), "tick": tick_words(p)}
    d = _state(h)
    pl = d.get("pull") or {}
    if pl.get("state") == "pulling":
        if _ACTIVE.is_set() or (int(pl.get("pid") or 0) != os.getpid() and _alive(pl.get("pid"))):
            step = str(pl.get("step") or "code")
            n = STEPS.index(step) + 1 if step in STEPS else 1
            now = time.time()
            ago = _clock(now - float(pl.get("started") or now))
            size = float(p.get("size_gb", 6))
            hover = "Fetching ComfyUI %s and building its own environment (about %g GB); started %s ago. " % (
                pl.get("version", p["version"]), size, ago)
            if step == "packages":
                pp = paths(h, str(pl.get("version") or p["version"]))
                got = _bytes_cached(pp["building"]) + _bytes_cached(pp["base"] / "uv-cache")
                motion = _amount(got) if got >= 1_000_000 else _clock(now - float(pl.get("step_at") or now))
                words = "Pulling %d/%d · about %g GB · %s" % (n, len(STEPS), size, motion)
                hover += "Fetched so far: %s (downloads and the environment). " % _amount(got)
            else:
                words = "Pulling %d/%d · %s" % (n, len(STEPS), step)
            return dict(out, state="pulling", words=words, hover=hover + "The page can be left; it carries on.")
        pl = dict(pl, state="failed", why="The pull was cut off (the player stopped). Pull again starts it clean.")
    cur = str(d.get("current") or "")
    if cur and _built(paths(h, cur)):
        return dict(out, state="ready", words="Runner ready",
                    hover="ComfyUI %s, pulled %s, in %s. %s" % (cur, d.get("pulled_at", ""), paths(h, cur)["ver"],
                                                                 out["licence"]))
    have = found(h)
    if have:                    # this computer already has a ComfyUI the kit did not pull: named, never marked ready
        return dict(out, state="found", words="ComfyUI %s" % have["version"], version=have["version"], found=have,
                    hover="ComfyUI %s is in %s: this computer already has it." % (have["version"], have["dir"]))
    if pl.get("state") == "failed":
        return dict(out, state="failed", words="Pull failed", hover=str(pl.get("why") or "The pull did not finish."))
    return dict(out, state="missing", words="Runner missing",
                hover="This engine runs in ComfyUI %s, which is not on this computer yet. Pull fetches it (code and "
                      "packages, about 6 GB; no model). %s" % (p["version"], out["licence"]))


# ---- the pull ---------------------------------------------------------------------------------------------------------------
def _run(argv: list, log: Path, timeout: float, env: dict | None = None, runner=subprocess.run) -> "tuple[int, str]":
    try:
        r = runner([str(a) for a in argv], capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        out, rc = "%s: %s" % (type(e).__name__, e), 124
    else:
        out, rc = (r.stdout or "") + (r.stderr or ""), r.returncode
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write("\n%s $ %s\n%s\n[exit %d]\n" % (time.strftime("%H:%M:%S"), " ".join(map(str, argv)), out[-20000:], rc))
    except OSError:
        pass
    return rc, out


def _last(out: str) -> str:
    lines = [ln.strip() for ln in (out or "").strip().splitlines() if ln.strip()]
    return lines[-1][:240] if lines else ""


def lock_versions(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "--")) and "==" in line:
            name, ver = line.split("==", 1)
            out[name.strip().lower()] = ver.split()[0].strip().rstrip("\\").strip() if ver.split() else ""
    return out


# the person's own git / uv / pip settings never ride on the fetch: a gitconfig's insteadOf (https -> ssh), extra header,
# proxy or credential helper, a uv.toml, a keyring, an index URL in the environment. HOME and PATH stay as they are.
_GIT_NO_HELPER = ["-c", "credential.helper=", "-c", "protocol.allow=never", "-c", "protocol.https.allow=always"]


def _clean_env(base_env) -> dict:
    """A copy of base_env for every git and uv call of the pull: every GIT_*, UV_* and PIP_* the person set is dropped,
    then git reads no global or system config and never prompts, and uv reads no config file and no keyring."""
    e = {k: v for k, v in dict(base_env).items()
         if not k.startswith(("GIT_", "UV_", "PIP_")) and k not in ("SSH_ASKPASS",)}
    e.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
             GIT_ASKPASS="/bin/false", SSH_ASKPASS="/bin/false",
             UV_NO_CONFIG="1", UV_KEYRING_PROVIDER="disabled")
    return e


def not_https(p: dict) -> str:
    """The pin's URL that is not https (the fetch refuses it), or ''."""
    for k in ("repo", "index", "torch_index"):
        if p.get(k) and not str(p[k]).startswith("https://"):
            return "%s %s" % (k, p[k])
    return ""


def commands(pp_building: dict, p: dict, uv: str = "uv") -> dict:
    """The pull's programs, by step (the pinned tag, the lock)."""
    b = pp_building
    py = b / "env" / "bin" / "python"
    lock = ROOT / p["lock"]
    where = (["--no-index", "--find-links", p["find_links"]] if p.get("find_links") else
             ["--index-url", p["index"], "--extra-index-url", p["torch_index"], "--index-strategy", "unsafe-best-match"])
    vers = p.get("versions") or ["torch", "torchvision"]
    return {
        "clone": ["git"] + _GIT_NO_HELPER + ["-c", "advice.detachedHead=false", "clone", "--depth", "1",
                                             "--branch", p["tag"], p["repo"], b / "code"],
        "head": ["git"] + _GIT_NO_HELPER + ["-C", b / "code", "rev-parse", "HEAD"],
        "venv": [uv, "venv", "--python", p["python"], b / "env"],
        "packages": [uv, "pip", "install", "--python", py, "--require-hashes", "-r", lock] + where,
        "check": [py, "-c", "import json, importlib.metadata as m; import %s; print(json.dumps({k: m.version(k) for k in %r}))"
                  % (", ".join(p.get("check") or ["torch"]), list(vers))],
    }


def packages_why(out: str) -> str:
    """uv's refusal in plain words: a file whose bytes differ from the lock, or a lock line without a hash."""
    import re  # noqa: PLC0415
    m = re.search(r"Hash mismatch for `([^`]+)`", out or "")
    if m:
        return ("a downloaded file's bytes do not match the kit's lock (hash mismatch for %s), so nothing was "
                "installed" % m.group(1))
    m = re.search(r"all requirements must have a hash, but none were provided for: (\S+)", out or "")
    if m:
        return "the lock names %s without a hash, so nothing was installed" % m.group(1)
    return _last(out)


def models_dir(h, env=None) -> Path:
    e = os.environ if env is None else env
    return Path(e.get("CRISSA_RENDER_MODELS") or Path(h) / "render" / "models")


def extra_paths_yaml(models: Path) -> str:
    keys = (("checkpoints", "checkpoints"), ("diffusion_models", "diffusion_models"), ("unet", "diffusion_models"),
            ("text_encoders", "text_encoders"), ("clip", "text_encoders"), ("vae", "vae"), ("loras", "loras"),
            ("clip_vision", "clip_vision"), ("configs", "configs"))
    return ("# Written by lib/crissa_render_runner.py: ComfyUI READS its models here (never copied, never fetched by the "
            "pull).\nrender_models:\n    base_path: %s\n" % models
            + "".join("    %s: %s\n" % kv for kv in keys))


def write_script(h, version: str, dest: Path, p: dict, lock_file: str) -> None:
    pp = paths(h, version)                         # the FINAL paths: the folder is renamed into place after the check
    vals = {"VER": version, "PY": pp["py"], "CODE": pp["code"], "EXTRA": pp["extra"],
            "WORKROOT": (Path(h) / "render").resolve(), "HF": Path(h) / "render" / "hf", "LOCK": lock_file,
            "PORTS": " ".join(str(int(x)) for x in p["ports"]), "MEM_MIN": int(p.get("mem_avail_min_gb", 35)),
            "MEM_MAX": p.get("mem_max", "30G"), "RESERVE": p.get("reserve_vram_gb", 6),
            "RUNTIME": int(p.get("runtime_max_s", 7200)), "LOAD_MAX": int(p.get("load_max", 30))}
    text = TEMPLATE.read_text(encoding="utf-8")
    for k, v in vals.items():
        text = text.replace("@@%s@@" % k, str(v))
    dest.write_text(text, encoding="utf-8")
    dest.chmod(0o755)


def free_gb(h) -> float:
    p = Path(h)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


def pull(h=None, *, runner=subprocess.run, p: dict | None = None, env=None, say=lambda s: None) -> dict:
    """Fetch and build the pinned runner beside any other version; switch to it only on a pass. Returns {"ok", "why",
    "version", "seconds", "size_gb"}. Never raises."""
    h = Path(h or home())
    out = {"ok": False, "why": "", "version": ""}
    try:
        p = p or pin()
        out["version"] = p["version"]
    except (OSError, ValueError, KeyError) as e:
        out["why"] = "the runner pin is unreadable: %s" % e
        return out
    pp = paths(h, p["version"])
    pp["base"].mkdir(parents=True, exist_ok=True)
    lf = open(pp["lock"], "a+")                                         # noqa: SIM115  held for the whole pull
    try:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            out["why"] = "a pull is already running"
            return out
        _ACTIVE.set()
        try:
            return _pull(h, p, pp, out, runner, env, say)
        except Exception as e:  # noqa: BLE001
            out["why"] = "the pull stopped: %s" % e
            _set_pull(h, state="failed", why=out["why"])
            return out
        finally:
            _ACTIVE.clear()
    finally:
        lf.close()


def _pull(h: Path, p: dict, pp: dict, out: dict, runner, env, say) -> dict:
    e = dict(os.environ if env is None else env)
    t0 = time.time()

    def fail(why):
        out["why"] = why
        _set_pull(h, state="failed", why=why, ended=time.time())
        say("Pull failed: " + why)
        return out
    cur = str(_state(h).get("current") or "")
    if cur == p["version"] and _built(pp):
        _set_pull(h, state="done", version=p["version"], why="")
        out.update(ok=True, why="already ready", seconds=0.0)
        return out
    bad_url = not_https(p)
    if bad_url:
        return fail("the pin names a URL that is not https (%s), so nothing was fetched" % bad_url)
    need = float(p.get("need_gb", 12))
    if free_gb(h) < need:
        return fail("needs %g GB free on the drive of %s; %.0f GB free" % (need, h, free_gb(h)))
    uv = shutil.which("uv", path=e.get("PATH")) or str(Path.home() / ".local" / "bin" / "uv")
    if not Path(uv).is_file():
        return fail("uv is not on this computer (the kit's installer puts it there)")
    b = pp["building"]
    if b.exists():
        shutil.rmtree(b, ignore_errors=True)                              # a cut-off try's leftovers
    b.mkdir(parents=True)
    _set_pull(h, state="pulling", step="code", version=p["version"], pid=os.getpid(), started=t0, why="")
    cmds = commands(b, p, uv)
    ce = _clean_env(e)                                        # every git / uv call: none of the person's own settings
    ce["UV_CACHE_DIR"] = str(pp["base"] / "uv-cache")         # the download lands here: measured, removed after a pass
    say("Fetching ComfyUI %s" % p["version"])
    rc, o = _run(cmds["clone"], pp["log"], 900, ce, runner)
    if rc != 0:
        return fail("the code could not be fetched: %s" % (_last(o) or "exit %d" % rc))
    rc, o = _run(cmds["head"], pp["log"], 60, ce, runner)
    head = _last(o)
    if rc != 0 or head != p["commit"]:
        return fail("the fetched code is not the pinned commit (%s, wanted %s)" % (head[:12] or "unknown",
                                                                                  p["commit"][:12]))
    _set_pull(h, step="packages", step_at=time.time())
    say("Building its environment from the lock (about 6 GB)")
    rc, o = _run(cmds["venv"], pp["log"], 900, ce, runner)
    if rc != 0:
        return fail("its Python %s could not be set up: %s" % (p["python"], _last(o) or "exit %d" % rc))
    rc, o = _run(cmds["packages"], pp["log"], 5400, ce, runner)
    if rc != 0:
        return fail("its packages could not be installed: %s" % (packages_why(o) or "exit %d" % rc))
    _set_pull(h, step="check", step_at=time.time())
    lock_file = e.get("CRISSA_RENDER_COMFY_LOCK") or str(Path(h) / "render" / "card.lock")
    Path(lock_file).parent.mkdir(parents=True, exist_ok=True)
    Path(lock_file).touch(exist_ok=True)
    (b / "extra_model_paths.yaml").write_text(extra_paths_yaml(models_dir(h, e)), encoding="utf-8")
    write_script(h, p["version"], b / "run-comfy.sh", p, lock_file)
    rc, o = _run(cmds["check"], pp["log"], 300, ce, runner)
    want = lock_versions((ROOT / p["lock"]).read_text(encoding="utf-8"))
    try:
        got = json.loads(_last(o))
    except ValueError:
        got = {}
    bad = [k for k in (p.get("versions") or ("torch", "torchvision")) if want.get(k) and got.get(k) != want[k]]
    if rc != 0 or bad:
        return fail("its check failed: %s" % (("%s not as locked" % ", ".join(bad)) if rc == 0 and bad
                                              else _last(o) or "exit %d" % rc))
    secs = round(time.time() - t0, 1)
    (b / "runner.json").write_text(json.dumps({"version": p["version"], "commit": p["commit"], "tag": p["tag"],
                                               "license": p["license"], "card_lock": lock_file, "checked": got,
                                               "seconds": secs, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=1)
                                   + "\n", encoding="utf-8")
    # the switch: only now does the new version take its name and become current; the one it replaces stays
    if pp["ver"].exists():
        aside = pp["base"] / ("%s.replaced-%d" % (p["version"], int(t0)))
        os.replace(pp["ver"], aside)                                      # the same version, broken: replaced
        shutil.rmtree(aside, ignore_errors=True)
    os.replace(b, pp["ver"])
    d = _state(h)
    prev = str(d.get("current") or "")
    d.update(current=p["version"], previous=prev if prev and prev != p["version"] else str(d.get("previous") or ""),
             pulled_at=time.strftime("%Y-%m-%d %H:%M"))
    d["pull"] = {"state": "done", "version": p["version"], "seconds": secs, "ended": time.time()}
    _save(h, d)
    shutil.rmtree(pp["base"] / "uv-cache", ignore_errors=True)   # the environment keeps its own files
    _render_json(h, str(pp["script"]))
    size = _du_gb(pp["ver"])
    say("Runner ready (%s, %.0f s, %g GB)" % (p["version"], secs, size))
    out.update(ok=True, seconds=secs, size_gb=size)
    return out


def _render_json(h, runner_script: str) -> None:
    """<home>/render/render.json's "runner" names the current runner (item 4's run-if-all-set reads it); other keys kept."""
    f = Path(h) / "render" / "render.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    d["runner"] = runner_script
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def go_back(h=None) -> dict:
    """Point current back at the previous version (its folder was kept). Never raises."""
    h = h or home()
    d = _state(h)
    prev, cur = str(d.get("previous") or ""), str(d.get("current") or "")
    if not prev:
        return {"ok": False, "why": "no earlier runner to go back to"}
    if not _built(paths(h, prev)):
        return {"ok": False, "why": "the earlier runner %s is no longer whole" % prev}
    d.update(current=prev, previous=cur)
    _save(h, d)
    _render_json(h, str(paths(h, prev)["script"]))
    return {"ok": True, "current": prev, "previous": cur}


def main(argv=None) -> int:
    """python3 lib/crissa_render_runner.py --pull | --status | --go-back [--home H]; prints JSON."""
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser(description="the Render key's ComfyUI runner (fetched, never shipped)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pull", action="store_true")
    g.add_argument("--status", action="store_true")
    g.add_argument("--go-back", action="store_true")
    ap.add_argument("--home", default=str(home()))
    a = ap.parse_args(argv)
    if a.status:
        print(json.dumps(status(a.home)))
        return 0
    if a.go_back:
        r = go_back(a.home)
    else:
        r = pull(a.home, say=lambda s: print(s, flush=True))
    print(json.dumps(r))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
