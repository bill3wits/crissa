"""THE BRAIN STARTS AFTER THE DRAWN HEAD IS READY (build 30, M4; the card trap: memory drawn-head-cannot-restart-beside-running-brain
-20261215; his 12-16 'make any system like mine have same experience at boot by default').

A brain server on this machine takes its share of the card memory that is FREE when it starts; if it starts before the drawn head
has loaded, the head may not fit. The kit ships no engine (his ruling): the brain is whatever server the User named at Connect.
So this does two things, from the launcher, in the background, once per start:

1. A START COMMAND THE USER NAMES (<state home>/brain-start.json {"command": ["docker", "start", "my-brain"]}, or
   CRISSA_BRAIN_START="docker start my-brain"): run ONCE, after the drawn head's /health says ready (or at once when this
   machine has no drawn head), and only if the brain does not already answer. No shell; a time limit; its words are logged.
   Naming the command is the User's permission to run it; nothing else is started, nothing is fetched.
2. WITH NO COMMAND NAMED: report only. When the brain on this machine already answers before the drawn head is ready, the
   log and the record say so in plain words ('start the brain after Crissa's face').

The record: <state home>/logs/brain-order.json (the last start) + a line in the launcher's log. Kill CRISSA_BRAIN_AFTER_FACE=0.
A brain on another machine is never started from here.

THE STORED PAIRS (build 31; lib/crissa_brain_roads.py, <state home>/brain-roads.json: a stop / start pair per brain and the
brain a boot starts). brain-start.json above stays readable as THE OLD FORM (old_settings()). settings() is what a boot runs:
  CRISSA_BRAIN_START (the person's one-off) wins over everything, as before;
  with CRISSA_BRAIN_SWAP_ROAD at 1 and a boot brain named in the store, that brain's stored start is the command
  ("from": "roads", "brain": its key), so the brain the Control Panel's Switch last switched to is the one a boot starts;
  otherwise the old form. With the switch at report (shipped) the old form is run and the record's `swap_road_would` says
  the command the store names when it is another one; at 0 the store is not read."""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

SWITCH_ENV = "CRISSA_BRAIN_AFTER_FACE"
COMMAND_ENV = "CRISSA_BRAIN_START"
CONFIG_FILE = "brain-start.json"
RECORD = "brain-order.json"
WAIT_FACE_S = 900.0          # the drawn head's first warm-up can take minutes after a cold boot (compile + warm starts)
COMMAND_TIMEOUT_S = 180.0
POLL_S = 3.0
LOOPBACK = ("127.0.0.1", "localhost", "::1", "0.0.0.0")


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "1")).strip().lower() not in ("0", "off", "false", "no")


def _read(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _roads():
    try:
        import crissa_brain_roads  # noqa: PLC0415
        return crissa_brain_roads
    except Exception:  # noqa: BLE001  a kit without the stored pairs: the old form alone
        return None


def settings(home, env=None) -> dict:
    """What a boot runs: {"command": [argv] or [], "wait_face_s": float, "from": "env" | "roads" | "file" | ""}, plus
    "brain" (the stored boot brain's key) when the command is the store's, and "would" ({"brain", "command"}) when the
    store names another command that is not used (the swap road at report)."""
    s = old_settings(home, env)
    rm = _roads()
    if rm is None or s.get("from") == "env" or s.get("problem"):
        return s
    try:
        m = rm.mode(env)
        b = rm.boot_start(home) if m != "off" else None
    except Exception:  # noqa: BLE001  the store never breaks a start
        return s
    if b is None:
        return s
    if m == "act":
        return {"command": list(b["command"]), "wait_face_s": s["wait_face_s"], "from": "roads", "brain": b["key"]}
    if b["command"] != s["command"]:
        s["would"] = {"brain": b["key"], "command": list(b["command"])}
    return s


def old_settings(home, env=None) -> dict:
    """THE OLD FORM: {"command": [argv] or [], "wait_face_s": float, "from": "env" | "file" | ""}."""
    e = os.environ if env is None else env
    raw = str(e.get(COMMAND_ENV) or "").strip()
    f = _read(Path(home) / CONFIG_FILE)
    try:
        wait = float(f.get("wait_face_s") or WAIT_FACE_S)
    except (TypeError, ValueError):
        wait = WAIT_FACE_S
    wait = max(10.0, min(wait, 3600.0))
    if raw:
        try:
            return {"command": shlex.split(raw), "wait_face_s": wait, "from": "env"}
        except ValueError:
            return {"command": [], "wait_face_s": wait, "from": "", "problem": "%s could not be read" % COMMAND_ENV}
    cmd = f.get("command")
    if isinstance(cmd, str):
        try:
            cmd = shlex.split(cmd)
        except ValueError:
            cmd = []
    if not (isinstance(cmd, list) and cmd and all(isinstance(x, str) and x for x in cmd)):
        cmd = []
    return {"command": cmd, "wait_face_s": wait, "from": "file" if cmd else ""}


def brain_url(home) -> str:
    """The brain's base address from <home>/agent.json ('' = none named)."""
    return str(_read(Path(home) / "agent.json").get("url") or "").strip()


def is_local(url: str) -> bool:
    try:
        h = (urllib.parse.urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return h in LOOPBACK


def _get_json(url: str, timeout: float = 3.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 - loopback addresses only (checked by callers)
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def brain_answers(url: str, get=_get_json) -> bool:
    """The brain's /models answers (an OpenAI-style server). Loopback only."""
    if not url or not is_local(url):
        return False
    base = url.rstrip("/")
    for tail in ("/chat/completions", "/completions"):
        if base.endswith(tail):
            base = base[: -len(tail)]
    try:
        get(base + "/models")
        return True
    except Exception:  # noqa: BLE001
        return False


def face_ready(face_url: str, get=_get_json) -> bool:
    try:
        return bool((get(face_url.rstrip("/") + "/health") or {}).get("ready"))
    except Exception:  # noqa: BLE001 - a 503 while it loads is 'not yet'
        return False


def _run(argv: list, timeout: float) -> tuple:
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()[-400:]


def order(home, face_url: str = "", *, env=None, get=_get_json, run=_run, sleep=time.sleep, clock=time.monotonic,
          face_alive=lambda: True) -> dict:
    """One pass (blocking): wait for the drawn head, then start the named brain if it does not answer. Returns the record."""
    home = Path(home)
    s = settings(home, env)
    url = brain_url(home)
    rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "face": bool(face_url), "command": s["command"], "brain": url,
           "action": "", "words": "", "from": s.get("from", ""), "boot_brain": s.get("brain", "")}
    if s.get("would"):                               # the stored pairs name another start; the swap road is not on, so it is not run
        rec["swap_road_would"] = shlex.join(s["would"]["command"])
    if not on(env):
        rec.update(action="off", words="%s=0: the brain's start order is not watched" % SWITCH_ENV)
        return rec
    if s.get("problem"):
        rec.update(action="problem", words=s["problem"])
        return rec
    local = is_local(url)
    up_before = False                                # the brain answered while the face was NOT yet ready (only that is reported)
    waited = 0.0
    if face_url:
        t0 = clock()
        while not face_ready(face_url, get):
            if not face_alive():
                rec["face_note"] = "the drawn head stopped before it was ready"
                break
            if clock() - t0 >= s["wait_face_s"]:
                rec["face_note"] = "the drawn head was not ready in %d s" % int(s["wait_face_s"])
                break
            if not s["command"] and not up_before and local and brain_answers(url, get):
                up_before = True                     # the brain answers while the face is still loading
            sleep(POLL_S)
        waited = clock() - t0
    rec["waited_s"] = round(waited, 1)
    if not s["command"]:
        if face_url and up_before:
            rec.update(action="report", words=("the brain on this machine was answering before Crissa's drawn head was ready; a "
                                               "brain takes the card memory that is free when it starts, so start the brain "
                                               "after Crissa's face (name its start command in %s and Crissa starts it then)"
                                               % CONFIG_FILE))
        else:
            rec.update(action="none", words="no brain start command named; nothing started")
        return rec
    if not local:
        rec.update(action="skipped", words="the brain is not on this machine (%s): nothing is started from here" % (url or "none named"))
        return rec
    if brain_answers(url, get):
        rec.update(action="already up", words="the brain already answers; the start command was not run")
        return rec
    try:
        code, out = run(list(s["command"]), COMMAND_TIMEOUT_S)
    except FileNotFoundError:
        rec.update(action="failed", words="the brain's start command was not found: %s" % s["command"][0])
        return rec
    except subprocess.TimeoutExpired:
        rec.update(action="failed", words="the brain's start command did not finish in %d s" % int(COMMAND_TIMEOUT_S))
        return rec
    except OSError as e:
        rec.update(action="failed", words="the brain's start command could not run: %s" % type(e).__name__)
        return rec
    rec["exit"] = code
    rec["output"] = out
    rec.update(action="started" if code == 0 else "failed",
               words=("the brain was started after Crissa's face (%s)" % " ".join(s["command"])) if code == 0
               else "the brain's start command ended with %d: %s" % (code, out[-160:]))
    return rec


def write_record(home, rec: dict) -> None:
    try:
        p = Path(home) / "logs" / RECORD
        p.parent.mkdir(parents=True, exist_ok=True)
        t = p.with_suffix(".tmp")
        t.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
        os.replace(t, p)
    except OSError:
        pass


def start_thread(home, face_url: str = "", log=print, *, env=None, face_alive=lambda: True, **kw) -> "threading.Thread | None":
    """The launcher's call: one daemon thread per start. Never raises."""
    if not on(env):
        return None

    def body():
        try:
            rec = order(home, face_url, env=env, face_alive=face_alive, **kw)
        except Exception as e:  # noqa: BLE001
            rec = {"action": "error", "words": "the brain's start order was not checked: %s" % type(e).__name__}
        write_record(home, rec)
        if rec.get("action") not in ("none", "off"):
            log("brain   %s" % rec.get("words", ""))
    t = threading.Thread(target=body, name="brain-after-face", daemon=True)
    t.start()
    return t
