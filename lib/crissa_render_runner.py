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
import hashlib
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


def pins(path=None) -> list:
    """EVERY tested pin, newest last (build 28, B6). The file holds {"pins": [...]} plus the fields every pin shares (a pin
    may override one); the older one-pin shape, every key at the top, is read for ever (an older kit file, a test's fake)."""
    d = json.loads(Path(path or PIN_FILE).read_text(encoding="utf-8"))
    if isinstance(d, dict) and isinstance(d.get("pins"), list):
        shared = {k: v for k, v in d.items() if k != "pins"}
        return [dict(shared, **p) for p in d["pins"] if isinstance(p, dict)]
    return [d] if isinstance(d, dict) else []


def is_proven(p: dict) -> bool:
    """A pin's set (the workflows and engine files tested with it) is proven unless its works_with says proven: false.
    A pin with no works_with (the older shape) is proven."""
    w = p.get("works_with")
    return not (isinstance(w, dict) and w.get("proven") is False)


def pin(path=None, version=None) -> dict:
    """THE pin: the NEWEST pin whose set is proven (the newest of all when none is). `version` names one pin instead.
    The pin of the INSTALLED version is pin_for(its version), never this."""
    ps = pins(path)
    if version:
        return next((p for p in ps if p.get("version") == version), {})
    if not ps:
        raise ValueError("the runner pin file holds no pin")
    return next((p for p in reversed(ps) if is_proven(p)), ps[-1])


def pin_for(version, path=None) -> dict:
    """The pin of one tested version ({} when the kit does not list it)."""
    return pin(path, version=str(version or "-"))


WORKFLOW_DIR = ROOT / "config" / "crissa-render-workflows"
UNPROVEN_WORDS = "A newer runner is built into this kit but is not proven with the workflows yet."


def workflow_hash(name: str, folder=None) -> str:
    """sha256 of one shipped workflow file ('' when it is not there)."""
    try:
        return hashlib.sha256((Path(folder or WORKFLOW_DIR) / name).read_bytes()).hexdigest()
    except OSError:
        return ""


def set_of(p: dict) -> dict:
    """The SET a pin names (what was tested with it): {"version", "workflows": {file: sha256}, "engines": [row ids],
    "proven", "note"}."""
    w = p.get("works_with") if isinstance(p.get("works_with"), dict) else {}
    return {"version": str(p.get("version") or ""), "workflows": dict(w.get("workflows") or {}),
            "engines": [str(e) for e in w.get("engines") or []], "proven": is_proven(p), "note": str(w.get("note") or "")}


def current_set(h=None, path=None) -> dict:
    """THE SET the kit offers: the newest pin whose set is proven; when none is proven, the INSTALLED version's pin (else
    the oldest pin). One answer for the Update key, 'bring everything in line' and the agent's tool."""
    ps = pins(path)
    got = next((p for p in reversed(ps) if is_proven(p)), None)
    if got is None:
        cur = str(_state(h or home()).get("current") or "")
        got = next((p for p in ps if p.get("version") == cur), ps[0] if ps else {})
    return set_of(got)


def newer_unproven(path=None) -> bool:
    """True when a pin newer than the newest proven one is built into the kit but its set is not proven yet."""
    ps = pins(path)
    last = max((i for i, p in enumerate(ps) if is_proven(p)), default=-1)
    return any(not is_proven(p) for p in ps[last + 1:])


# ---- the workflows' nodes against the BUILT runner's source (read as text; nothing of the runner is imported or run) -----------
NODE_SOURCES_MAX = 4000          # source files read at most
NODE_FILE_MAX = 4_000_000        # bytes of one file read at most


def runner_nodes(code) -> set:
    """Every node class name the runner's SOURCE declares, read with `ast` only (the runner tree is untrusted code: it is
    never imported or run). Two shapes are read: a NODE_CLASS_MAPPINGS dict literal (nodes.py, comfy_extras/*.py; also
    `.update({...})` and `NODE_CLASS_MAPPINGS["Name"] = ...`), and a `node_id="Name"` keyword (the newer io.ComfyNode
    classes' schema). A file that does not parse is skipped. A name built at run time (not a string in the source) is not seen."""
    import ast  # noqa: PLC0415
    code = Path(code)
    files = [code / "nodes.py"] + sorted((code / "comfy_extras").rglob("*.py")) if (code / "comfy_extras").is_dir() \
        else [code / "nodes.py"]
    names: set = set()

    def keys(d):
        return {k.value for k in getattr(d, "keys", []) if isinstance(k, ast.Constant) and isinstance(k.value, str)}

    def is_map(t):
        return isinstance(t, ast.Name) and t.id == "NODE_CLASS_MAPPINGS"
    for f in files[:NODE_SOURCES_MAX]:
        try:
            if f.stat().st_size > NODE_FILE_MAX:
                continue
            tree = ast.parse(f.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError, ValueError, RecursionError):
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and any(is_map(t) for t in n.targets):
                names |= keys(n.value)
            elif isinstance(n, ast.AnnAssign) and is_map(n.target) and n.value is not None:
                names |= keys(n.value)
            elif isinstance(n, ast.Call):
                if isinstance(n.func, ast.Attribute) and is_map(n.func.value) and n.func.attr == "update" and n.args:
                    names |= keys(n.args[0])
                for kw in n.keywords:
                    if kw.arg == "node_id" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        names.add(kw.value.value)
            elif isinstance(n, ast.Subscript) and is_map(n.value) and isinstance(n.slice, ast.Constant) \
                    and isinstance(n.slice.value, str) and isinstance(getattr(n, "ctx", None), ast.Store):
                names.add(n.slice.value)
    return names


def workflow_nodes(path) -> set:
    """The node classes one workflow file uses. The shipped files are in ComfyUI's API shape: {"graph": {id: {"class_type":
    ...}}} (the kit's own wrapper), or the bare {id: {"class_type"}} map; the editor shape ({"nodes": [{"type": ...}]}) is
    read too."""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    out: set = set()
    if isinstance(d, dict) and isinstance(d.get("nodes"), list):
        out |= {str(n["type"]) for n in d["nodes"] if isinstance(n, dict) and n.get("type")}
    g = d.get("graph") if isinstance(d, dict) and isinstance(d.get("graph"), dict) else d
    if isinstance(g, dict):
        out |= {str(v["class_type"]) for v in g.values() if isinstance(v, dict) and v.get("class_type")}
    return out


def workflow_nodes_check(code, wset: dict, folder=None) -> tuple:
    """(ok, one plain sentence): every node class the set's workflow files use is in the built runner's source."""
    have = runner_nodes(code)
    names = sorted((wset or {}).get("workflows") or {})
    if not names:
        return True, "this tested row names no workflow, so there is nothing to look up"
    if not have:
        return False, "no node class could be read from the runner's source"
    for name in names:
        try:
            used = workflow_nodes(Path(folder or WORKFLOW_DIR) / name)
        except (OSError, ValueError):
            return False, "The workflow %s cannot be read." % name
        for node in sorted(used - have):
            return False, "The workflow %s uses the node %s, which this runner version does not have." % (name, node)
    return True, "every node of %d workflow%s is in the runner's source" % (len(names), "" if len(names) == 1 else "s")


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


def source_url(p: dict | None = None) -> str:
    """The page of the pinned version at its own project: <repo>/tree/<tag> (the pin's repo and tag). '' when the pin names
    no https repo or no tag, or CRISSA_PULL_SOURCE_LINE is 0. No network."""
    if str(os.environ.get("CRISSA_PULL_SOURCE_LINE", "1")).strip().lower() in ("0", "off", "false", "no"):
        return ""
    p = p or pin()
    repo, tag = str(p.get("repo") or "").strip().rstrip("/"), str(p.get("tag") or "").strip()
    return "%s/tree/%s" % (repo, tag) if (tag and repo.startswith("https://") and len(repo) > 8) else ""


def press_source(h, p: dict | None = None) -> str:
    """b31 J13 B (kill switch CRISSA_RENDER_FROM_TRUE, default on): the address the Pull key will REALLY fetch from. With the
    'newest ComfyUI' choice on, the press takes the newest release (read at the press), so the line names the project's
    releases page, or the release's own page when the saved answer already names one newer than the tested pin. Otherwise
    the tested pin's page. No network. Never raises."""
    p = p or pin()
    tested = source_url(p)
    if not tested or str(os.environ.get("CRISSA_RENDER_FROM_TRUE", "1")).strip().lower() in ("0", "off", "false", "no"):
        return tested
    try:
        import crissa_render_newest as nw  # noqa: PLC0415
        if not nw.chosen(h):
            return tested
        got = nw.row_for(h)
        repo = str(p.get("repo") or "").strip().rstrip("/")
        if got.get("ok"):
            return "%s/tree/%s" % (repo, got["tag"])
        if got.get("tag"):                      # the saved answer: nothing newer (or tried and failed): the tested one is built
            return tested
        return repo + "/releases"               # not read yet: the press reads it, then takes it
    except Exception:  # noqa: BLE001
        return tested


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


_FAILED_LINE = "ComfyUI %s did not draw on this computer. The Pull key now installs the tested version."


def _failed_first_job(h, version: str) -> bool:
    """True when the record of the updates (lib/crissa_item_update.py) marks this version failed-on-trial and says the Pull key
    is the way on (no earlier version existed to go back to)."""
    try:
        d = json.loads((Path(h) / "render" / "runner" / "item-update.json").read_text(encoding="utf-8"))
        rb = d.get("rolled_back") or {}
        return version in (d.get("failed_on_trial") or {}) and bool(rb.get("pull_tested")) and rb.get("from") == version
    except (OSError, ValueError, AttributeError):
        return False


def untested_version(h, version: str) -> bool:
    """True when a built version is one the kit has not tested (its runner.json says so; build 28, B7)."""
    try:
        return json.loads(paths(h, version)["facts"].read_text(encoding="utf-8")).get("untested") is True
    except (OSError, ValueError):
        return False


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
    if source_url(p):
        out["source"] = source_url(p)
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
    if cur and _built(paths(h, cur)) and untested_version(h, cur) and _failed_first_job(h, cur):
        # a first pull took a release the kit has not tested and its first job failed: the Pull key installs the tested version
        return dict(out, state="failed", words="Did not draw", hover=_FAILED_LINE % cur)
    if cur and _built(paths(h, cur)):
        return dict(out, state="ready", words="Runner ready",
                    hover="ComfyUI %s, pulled %s, in %s. %s%s" % (cur, d.get("pulled_at", ""), paths(h, cur)["ver"],
                                                                   out["licence"],
                                                                   " This version is not tested by the kit." if untested_version(h, cur) else ""))
    have = found(h)
    if have:                    # this computer already has a ComfyUI the kit did not pull: named, never marked ready
        return dict(out, state="found", words="ComfyUI %s" % have["version"], version=have["version"], found=have,
                    hover="ComfyUI %s is in %s: this computer already has it." % (have["version"], have["dir"]))
    if out.get("source"):
        out["source"] = press_source(h, p) or out["source"]       # the two states whose key presses a pull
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


_DIST = {"yaml": "pyyaml", "pil": "pillow"}


def constraints_text(p: dict) -> str:
    """The versions an UNLOCKED build holds, one `name==version` per line, taken from the tested pin's lock: the torch
    family ONLY (torch, torchvision, torchaudio when the lock has it). The pin's check list is NOT held: a release pins some
    of those exactly (v0.48.0: comfy-aimdo==0.6.2), and holding the tested versions made every such release unbuildable."""
    have = lock_versions((ROOT / p["lock"]).read_text(encoding="utf-8"))
    names = ["torch", "torchvision", "torchaudio"]  # the release's own requirements decide every other package;
    # the smoke test still imports the check list and compares the torch family with the tested pin's
    out, seen = [], set()
    for n in names:
        n = n.lower()
        d = _DIST.get(n, n.replace("_", "-"))
        if d in have and have[d] and d not in seen:
            seen.add(d)
            out.append("%s==%s" % (d, have[d]))
    return "\n".join(out) + "\n"


def commands(pp_building: dict, p: dict, uv: str = "uv") -> dict:
    """The pull's programs, by step (the pinned tag, the lock)."""
    b = pp_building
    py = b / "env" / "bin" / "python"
    lock = ROOT / p["lock"]
    where = (["--no-index", "--find-links", p["find_links"]] if p.get("find_links") else
             ["--index-url", p["index"], "--extra-index-url", p["torch_index"], "--index-strategy", "unsafe-best-match"])
    vers = p.get("versions") or ["torch", "torchvision"]
    if p.get("unlocked"):
        # a release the kit has no lock for (build 28, B7): its OWN requirements file, the tested torch family held through
        # a constraints file; no hashes exist for it, so --require-hashes cannot be asked
        pkgs = [uv, "pip", "install", "--python", py, "--only-binary", ":all:",
                "-r", b / "code" / "requirements.txt", "-c", b / "constraints.txt"] + where
    else:
        pkgs = [uv, "pip", "install", "--python", py, "--require-hashes", "-r", lock] + where
    return {
        "clone": ["git"] + _GIT_NO_HELPER + ["-c", "advice.detachedHead=false", "clone", "--depth", "1",
                                             "--branch", p["tag"], p["repo"], b / "code"],
        "head": ["git"] + _GIT_NO_HELPER + ["-C", b / "code", "rev-parse", "HEAD"],
        "venv": [uv, "venv", "--python", p["python"], b / "env"],
        "packages": pkgs,
        "check": [py, "-c", "import json, importlib.metadata as m; import %s; print(json.dumps({k: m.version(k) for k in %r}))"
                  % (", ".join(p.get("check") or ["torch"]), list(vers))],
    }


_PLAIN_REQ = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9._,-]+\])?\s*((==|>=|<=|~=|!=|<|>|===)\s*[A-Za-z0-9.*+!_-]+\s*,?\s*)*"
                        r"(;[^#]*)?(#.*)?$")


def requirements_refusal(text: str) -> str:
    """'' when every line of a release's requirements file is a plain package name with optional version limits (and a
    marker); else the first line that is not (a URL, a path, an option, a git address): such a file is never installed."""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and not _PLAIN_REQ.match(line):
            return line[:80]
    return ""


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


try:
    from crissa_update import DISK_LIMIT_PCT
except Exception:  # noqa: BLE001
    DISK_LIMIT_PCT = 89                      # the kit's own rule for every update (lib/crissa_update.py)


def disk_after(path, need_gb: float) -> int:
    """Percent of the drive that would be used AFTER the pull, read the way every kit update reads it (lib/crissa_update.py:
    (used + need) * 100 / (used + free), truncated, on the folder the new build goes to). One rule, one place."""
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        from crissa_update import Sys  # noqa: PLC0415
        used, free = Sys().disk(p)
    except ImportError:
        u = shutil.disk_usage(str(p))
        used, free = u.used, u.free
    return int((used + float(need_gb) * (1 << 30)) * 100 / max(1, used + free))


def disk_rule_on(env=None) -> bool:
    """CRISSA_RENDER_PULL_DISK_RULE (build 31, kill only, default 1): a FIRST pull obeys the 89 % rule like every update."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_RENDER_PULL_DISK_RULE", "1")).strip().lower() not in ("0", "off", "false", "no")


def pull(h=None, *, runner=subprocess.run, p: dict | None = None, env=None, say=lambda s: None,
         activate: bool = True) -> dict:
    """Fetch and build the pinned runner beside any other version; switch to it only on a pass. Returns {"ok", "why",
    "version", "seconds", "size_gb"}. Never raises. activate=False (lib/crissa_item_update.py build_beside): the same
    build and checks, the folder takes its name, but current, previous and render.json are NOT touched."""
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
            return _pull(h, p, pp, out, runner, env, say, activate)
        except Exception as e:  # noqa: BLE001
            out["why"] = "the pull stopped: %s" % e
            _set_pull(h, state="failed", why=out["why"])
            return out
        finally:
            _ACTIVE.clear()
    finally:
        lf.close()


def _pull(h: Path, p: dict, pp: dict, out: dict, runner, env, say, activate: bool = True) -> dict:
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
    if not activate and _built(pp):
        out.update(ok=True, why="already built beside", seconds=0.0)
        return out
    bad_url = not_https(p)
    if bad_url:
        return fail("the pin names a URL that is not https (%s), so nothing was fetched" % bad_url)
    need = float(p.get("need_gb", 12))
    if free_gb(h) < need:
        return fail("needs %g GB free on the drive of %s; %.0f GB free" % (need, h, free_gb(h)))
    if disk_rule_on(e):
        after = disk_after(pp["base"], need)
        if after >= DISK_LIMIT_PCT:
            return fail("the disk would be at about %d%% after the pull (about %g GB): free room first" % (after, need))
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
    if p.get("unlocked"):
        # build 28, B7: a release the kit has no lock for. Its commit is whatever the tag names; it is RECORDED, not compared.
        if rc != 0 or not re.match(r"^[0-9a-f]{40}$", head):
            return fail("the commit of the fetched code could not be read (%s)" % (head[:12] or "unknown"))
        p = dict(p, commit=head)
        req = b / "code" / "requirements.txt"
        try:
            reqtext = req.read_text(encoding="utf-8")
        except OSError:
            return fail("the release has no requirements file (code/requirements.txt), so its packages cannot be installed")
        odd = requirements_refusal(reqtext)
        if odd:
            return fail("its requirements file has a line that is not a plain package name (%s), so nothing was installed" % odd)
        (b / "constraints.txt").write_text(constraints_text(p), encoding="utf-8")
    elif rc != 0 or head != p["commit"]:
        return fail("the fetched code is not the pinned commit (%s, wanted %s)" % (head[:12] or "unknown",
                                                                                  p["commit"][:12]))
    _set_pull(h, step="packages", step_at=time.time())
    say("Building its environment from the lock (about 6 GB)")
    rc, o = _run(cmds["venv"], pp["log"], 900, ce, runner)
    if rc != 0:
        return fail("its Python %s could not be set up: %s" % (p["python"], _last(o) or "exit %d" % rc))
    rc, o = _run(cmds["packages"], pp["log"], 5400, ce, runner)
    if rc != 0:
        if p.get("unlocked"):
            return fail("its packages could not be installed with the tested torch family held: %s" % (
                packages_why(o) or "exit %d" % rc))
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
                                               **({"untested": True} if p.get("untested") else {}),
                                               "seconds": secs, "at": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=1)
                                   + "\n", encoding="utf-8")
    # the switch: only now does the new version take its name and become current; the one it replaces stays
    if pp["ver"].exists():
        aside = pp["base"] / ("%s.replaced-%d" % (p["version"], int(t0)))
        os.replace(pp["ver"], aside)                                      # the same version, broken: replaced
        shutil.rmtree(aside, ignore_errors=True)
    os.replace(b, pp["ver"])
    if not activate:
        _set_pull(h, state="done", version=p["version"], seconds=secs, ended=time.time(), why="built beside, not current")
        shutil.rmtree(pp["base"] / "uv-cache", ignore_errors=True)
        out.update(ok=True, seconds=secs, size_gb=_du_gb(pp["ver"]))
        return out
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


def activate_version(h, version: str) -> dict:
    """Make a built version current; the one it replaces becomes previous (its folder untouched). The one writer of that
    swap besides go_back (lib/crissa_item_update.activate calls it after its own checks). Never raises."""
    h = h or home()
    d = _state(h)
    cur = str(d.get("current") or "")
    if not version or not _built(paths(h, version)):
        return {"ok": False, "why": "the runner %s is not whole" % version}
    if version == cur:
        return {"ok": True, "current": cur, "previous": str(d.get("previous") or "")}
    d.update(current=version, previous=cur or str(d.get("previous") or ""), pulled_at=time.strftime("%Y-%m-%d %H:%M"))
    _save(h, d)
    _render_json(h, str(paths(h, version)["script"]))
    return {"ok": True, "current": version, "previous": d["previous"]}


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
