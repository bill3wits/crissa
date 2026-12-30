"""THE RENDER PAGE'S COMFY ENGINE (build 26; lib/crissa_render_page.py; share REPORT-20261205-b26-render-engine.md).

One job, then exit (his 12-01 words for the picture engines: "on demand, one job then exit"): per job the page starts a
ComfyUI through this machine's RUNNER (a script: `RUNNER PORT WORKDIR` stays attached while ComfyUI runs, `RUNNER stop
PORT` stops it), waits for it to answer, posts the engine's workflow (config/crissa-render-workflows/<engine>.json, a
ComfyUI API graph whose slots are whole string values "$prompt", "$seed", ...), polls /history, fetches every picture by
/view, and stops ComfyUI, whether the job drew or failed. The card check runs before any start (the page's fits = free
>= need + headroom). Model weights are never in the kit: the machine's ComfyUI finds the files the workflow names.

Switch: CRISSA_RENDER_COMFY=1 (default off: every comfy row says "not wired here yet", as before). Settings, all env:
  CRISSA_RENDER_COMFY_RUNNER  the runner script (none = not wired: "no ComfyUI runner set on this machine")
  CRISSA_RENDER_COMFY_PORT    overrides the row's port
  CRISSA_RENDER_COMFY_WORK    the ComfyUI work folder (input/output/temp/user); default <state home>/render/comfy
  CRISSA_RENDER_COMFY_LOCK    a lock file: the start runs under `flock -w 10 LOCK` (one heavy card job at a time)
  CRISSA_RENDER_COMFY_MEM     passed to the runner as MEM_MAX (its memory cap), when set
  CRISSA_RENDER_COMFY_UP_S    seconds to wait for ComfyUI to answer (default 300: the first load reads the weights)
  CRISSA_RENDER_RUNNER_PULL   (item 2 of share PLAN-20261205-render-included-in-26.md; default off) with no runner set,
                              the runner the Render key pulled (lib/crissa_render_runner.py: a pinned ComfyUI fetched
                              from its own project, never shipped) and the card lock it was built with
  CRISSA_RENDER_COMFY_JOB_S   seconds a job may draw (default 900)
  CRISSA_RENDER_MODELS        passed to the runner: the folder that holds the engine's model files (set from
                              <home>/render/render.json by lib/crissa_render_pull.py with CRISSA_RENDER_PULL=1)
Pure stdlib."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import crissa_render_runner

ROOT = Path(__file__).resolve().parent.parent
POLL_S = 1.0
HOST = "127.0.0.1"


def _env(env):
    return os.environ if env is None else env


def _get(name, env=None, default=""):
    return str(_env(env).get(name, default) or "").strip()


def on(env=None) -> bool:
    return _get("CRISSA_RENDER_COMFY", env, "0").lower() in ("1", "true", "yes", "on")


def runner(env=None) -> str:
    got = _get("CRISSA_RENDER_COMFY_RUNNER", env)
    if got or not crissa_render_runner.on(env):
        return got
    return crissa_render_runner.script(_home(env))


def card_lock(env=None) -> str:
    got = _get("CRISSA_RENDER_COMFY_LOCK", env)
    if got or _get("CRISSA_RENDER_COMFY_RUNNER", env) or not crissa_render_runner.on(env):
        return got
    return crissa_render_runner.card_lock(_home(env))


def _home(env=None):
    return _get("CRISSA_HOME", env) or crissa_render_runner.home()


def why_not(row: dict, env=None) -> str:
    """'' when this comfy row can draw here; else one line why not. Pure."""
    if not on(env):
        return "Not wired here yet."
    if not runner(env):
        if crissa_render_runner.on(env):
            return "Runner missing: Pull fetches it."
        return "No ComfyUI runner set on this machine (CRISSA_RENDER_COMFY_RUNNER)."
    wf = workflow_path(row.get("workflow"))
    if not wf or not wf.is_file():
        return "Its workflow file is missing."
    return ""


def workflow_path(rel) -> Path | None:
    if not rel:
        return None
    p = Path(str(rel))
    return p if p.is_absolute() else ROOT / p


def _secs(name, env, default) -> float:
    try:
        return float(_get(name, env, str(default)))
    except ValueError:
        return float(default)


def port_of(row: dict, env=None) -> int:
    try:
        return int(_get("CRISSA_RENDER_COMFY_PORT", env) or row.get("port") or 0)
    except ValueError:
        return int(row.get("port") or 0)


# ---- the workflow ------------------------------------------------------------------------------------------------------
def _fill(x, slots: dict):
    if isinstance(x, str) and x.startswith("$") and x[1:] in slots:
        return slots[x[1:]]
    if isinstance(x, dict):
        return {k: _fill(v, slots) for k, v in x.items()}
    if isinstance(x, list):
        return [_fill(v, slots) for v in x]
    return x


def graph_for(rel, values: dict) -> dict:
    """The engine's workflow with every slot filled (the file's defaults first, then values). Raises ValueError on a slot
    left unfilled."""
    d = json.loads(workflow_path(rel).read_text(encoding="utf-8"))
    slots = dict(d.get("defaults") or {})
    slots.update({k: v for k, v in (values or {}).items() if v is not None})
    for k in ("seed", "width", "height", "steps", "batch"):
        if k in slots:
            slots[k] = int(slots[k])
    if "cfg" in slots:
        slots["cfg"] = float(slots["cfg"])
    left = sorted(n for n in _slots(d["graph"]) if n not in slots)
    if left:
        raise ValueError("workflow slots not filled: %s" % ", ".join(left))
    return _fill(d["graph"], slots)


def _slots(x) -> set:
    if isinstance(x, str):
        return {x[1:]} if x.startswith("$") and x[1:].isidentifier() else set()
    if isinstance(x, dict):
        return set().union(*[_slots(v) for v in x.values()]) if x else set()
    if isinstance(x, list):
        return set().union(*[_slots(v) for v in x]) if x else set()
    return set()


# ---- start and stop ------------------------------------------------------------------------------------------------------
def start_cmd(run: str, port: int, work: str, lock: str) -> list:
    cmd = [str(run), str(int(port)), str(work)]
    return (["flock", "-w", "10", str(lock)] + cmd) if lock else cmd


def stop_cmd(run: str, port: int) -> list:
    return [str(run), "stop", str(int(port))]


def _http(url, data=None, timeout=10.0):
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:          # noqa: S310  loopback only
        return r.read()


def _up(base: str) -> bool:
    try:
        _http(base + "/system_stats", timeout=2.0)
        return True
    except Exception:  # noqa: BLE001
        return False


_REFUSAL_FLOOR = ("The computer has %s GB of free memory and the picture runner wants at least %s GB before it starts. Close "
                  "other programs and try again. (The %s GB is this kit's own figure; CRISSA_RENDER_MEM_FLOOR_GB sets another.)")


def mem_floor_env(env=None) -> str:
    """b31 J13 D: the person's own free-memory floor in GB for the runner (CRISSA_RENDER_MEM_FLOOR_GB), '' = the runner's own
    figure (config/crissa-render-runner.json, mem_avail_min_gb). Only a positive whole number counts."""
    v = _get("CRISSA_RENDER_MEM_FLOOR_GB", env)
    try:
        return str(int(float(v))) if v and float(v) > 0 else ""
    except ValueError:
        return ""


def refusal_words(out: str, code, env=None) -> str:
    """b31 J13 D (kill switch CRISSA_RENDER_RUNNER_REASON, default on): the runner's own reason in plain words. `out` = what the
    runner script printed (its 'REFUSED: ...' line). With nothing printed, or the switch off: the old line with the code."""
    old = "ComfyUI did not come up (its runner ended, code %s)." % code
    if str(_get("CRISSA_RENDER_RUNNER_REASON", env) or "1").strip().lower() in ("0", "off", "false", "no"):
        return old
    line = next((ln.strip() for ln in reversed((out or "").splitlines()) if ln.strip().startswith("REFUSED:")), "")
    if not line:
        return old
    body = line[len("REFUSED:"):].strip()
    m = re.search(r"MemAvailable (\d+) GB is under (\d+) GB", body)
    if m:
        return "ComfyUI was not started: " + _REFUSAL_FLOOR % (m.group(1), m.group(2), m.group(2))
    if "already in use" in body:
        return "ComfyUI was not started: its %s is already in use. Another picture job, or another program, holds it." % body.split(" is ")[0]
    if "card lock" in body:
        return "ComfyUI was not started: another job holds the card's lock right now. Try again when it ends."
    if "not built" in body:
        return "ComfyUI was not started: the runner is not built on this computer. Press Pull to fetch it again."
    if "not allowed" in body or "not a render port" in body:
        return "ComfyUI was not started: the port is not one the runner may use (%s)." % body
    return "ComfyUI was not started: " + body[:240] + "."


class JobError(RuntimeError):
    pass


class JobStopped(JobError):
    """The person ended the job early (the engine's own interrupt). Not a failure of the engine."""


def _interrupted(entry: dict) -> bool:
    st = (entry or {}).get("status") or {}
    return any(isinstance(m, list) and m and m[0] == "execution_interrupted" for m in st.get("messages") or [])


def _error_of(entry: dict) -> str:
    st = (entry or {}).get("status") or {}
    if _interrupted(entry):
        return "The job was stopped."
    for m in st.get("messages") or []:
        if isinstance(m, list) and len(m) > 1 and m[0] == "execution_error" and isinstance(m[1], dict):
            return str(m[1].get("exception_message") or "the engine failed").strip()[:300]
    return "the engine said %s" % (st.get("status_str") or "it failed")


def run_job(row: dict, values: dict, work: str, env=None, log=None) -> list:
    """Start ComfyUI, draw one job, fetch its pictures (a list of PNG bytes), stop ComfyUI. Raises JobError with one
    plain line. ComfyUI is stopped on every way out."""
    say = log or (lambda *_a: None)
    run = runner(env)
    port = port_of(row, env)
    base = "http://%s:%d" % (HOST, port)
    graph = graph_for(row.get("workflow"), values)
    Path(work).mkdir(parents=True, exist_ok=True)
    child_env = dict(os.environ)
    if _get("CRISSA_RENDER_COMFY_MEM", env):
        child_env["MEM_MAX"] = _get("CRISSA_RENDER_COMFY_MEM", env)
    if _get("CRISSA_RENDER_MODELS", env):          # the setting's models folder (lib/crissa_render_pull.py): the runner's extra
        child_env["CRISSA_RENDER_MODELS"] = _get("CRISSA_RENDER_MODELS", env)   # model folder
    floor = mem_floor_env(env)
    if floor:
        child_env["RENDER_MEM_AVAIL_MIN"] = floor          # the script's own override (its figure is baked in at the pull)
    t0 = time.time()
    said = Path(work) / "runner.out"                       # what the runner prints (its refusal reason) stays readable
    with open(said, "w", encoding="utf-8") as sink:
        child = subprocess.Popen(start_cmd(run, port, work, card_lock(env)),  # noqa: S603
                                 stdout=sink, stderr=subprocess.STDOUT, env=child_env,
                                 start_new_session=True)
    say("comfy start port=%d pid=%d" % (port, child.pid))
    try:
        up_by = time.time() + _secs("CRISSA_RENDER_COMFY_UP_S", env, 300)
        while not _up(base):
            if child.poll() is not None:
                try:
                    heard = said.read_text(encoding="utf-8", errors="replace")[-4000:]
                except OSError:
                    heard = ""
                raise JobError(refusal_words(heard, child.returncode, env))
            if time.time() > up_by:
                raise JobError("ComfyUI did not come up in time.")
            time.sleep(POLL_S)
        say("comfy up in %.1f s" % (time.time() - t0))
        try:
            got = json.loads(_http(base + "/prompt", json.dumps({"prompt": graph, "client_id": "render-page"}).encode(),
                                   timeout=30.0) or b"{}")
        except urllib.error.HTTPError as e:
            raise JobError("ComfyUI refused the workflow (HTTP %d): %s" % (
                e.code, e.read(400).decode("utf-8", "replace"))) from None
        pid = str(got.get("prompt_id") or "")
        if not pid:
            raise JobError("ComfyUI gave no job number.")
        done_by = time.time() + _secs("CRISSA_RENDER_COMFY_JOB_S", env, 900)
        t1 = time.time()
        while True:
            try:
                h = json.loads(_http(base + "/history/" + urllib.parse.quote(pid), timeout=10.0) or b"{}")
            except Exception:  # noqa: BLE001
                h = {}
            entry = h.get(pid) if isinstance(h, dict) else None
            if entry:
                st = entry.get("status") or {}
                if st.get("status_str") == "error" or (st and st.get("completed") is False and st.get("status_str")):
                    if _interrupted(entry):
                        raise JobStopped("The job was stopped.")
                    raise JobError(_error_of(entry))
                imgs = []
                for out in (entry.get("outputs") or {}).values():
                    imgs += [i for i in (out.get("images") or []) if i.get("type", "output") == "output"]
                if imgs or st.get("completed"):
                    break
            if time.time() > done_by:
                raise JobError("The picture took too long; the engine was stopped.")
            time.sleep(POLL_S)
        say("comfy drew in %.1f s" % (time.time() - t1))
        pics = []
        for i in imgs:
            q = urllib.parse.urlencode({"filename": i.get("filename", ""), "subfolder": i.get("subfolder", ""),
                                        "type": i.get("type", "output")})
            pics.append(_http(base + "/view?" + q, timeout=30.0))
        if not pics:
            raise JobError("The engine finished with no picture.")
        return pics
    finally:
        try:
            subprocess.run(stop_cmd(run, port), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,  # noqa: S603
                           timeout=60, check=False)
        except Exception:  # noqa: BLE001
            pass
        try:
            child.wait(timeout=60)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=10)
        say("comfy stopped after %.1f s" % (time.time() - t0))
