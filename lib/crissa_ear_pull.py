"""The Control Panel's key for the new ear (build 28, plan A12). An install made before 1.0.28 still hears with the older
files; until the person presses Pull, nothing changes and nothing is downloaded. The press fetches the new ear's files
(Cohere Transcribe 2.0 nano, ONNX, about 284 MB) through the shared pull loop (lib/crissa_render_pull.pull: Range resume, the
size cap, the sha256 of every file), then the voice module's own unpacker checks and places them
(crissa_voice.asr_setup.finish_cohere). It never restarts the speech service: the service takes the new files the next time
it starts, and until then the older ear keeps hearing.

GET /v1/ear on the panel server = view(); POST /v1/ear {"pull": true} = start(). Kill: CRISSA_PANEL_EAR=0 (both routes 404,
the page as before). Offline mode (CRISSA_OFFLINE, HF_HUB_OFFLINE, kill-search) and the disk gate refuse in one sentence
before the first byte. Pure stdlib plus the two modules named."""
from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import crissa_render_pull as rp

STATE = "ear-pull.json"
ID = "ear"
_RUNNING = [False]
_LOCK = threading.Lock()
_FALSE = ("0", "off", "false", "no")


def SPAWN(fn, name="ear-pull"):      # tests run it at once
    t = threading.Thread(target=fn, name=name, daemon=True)
    t.start()
    return t


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_EAR", "1")).strip().lower() not in _FALSE


def _asr():
    here = str(Path(__file__).resolve().parents[1] / "modules" / "voice")
    if here not in sys.path:
        sys.path.insert(0, here)
    from crissa_voice import asr_setup  # noqa: PLC0415
    return asr_setup


HOVER = ("Cohere Transcribe 2.0 nano (Apache-2.0, Cohere Labs), as a third party's ONNX conversion. It hears on the CPU and "
         "uses no card memory. Pulled from the model hub at one pinned version and checked file by file; nothing is "
         "downloaded until you press. The older ear keeps working until then, and the speech service takes the new one the "
         "next time it starts.")


def _live(home=None):
    s = rp.read_state(home, STATE)
    if s.get("state") != "pulling":
        return None
    if int(s.get("pid") or 0) == os.getpid():
        return s if _RUNNING[0] else None
    return s if rp._alive(s.get("pid")) else None


def _with_source(out: dict, A, env=None) -> dict:
    """CRISSA_PULL_SOURCE_LINE (kill only, default 1): the page this key's files come from, as text. No network."""
    if rp.source_on(env):
        src = rp.source_url(_row(A), env)
        if src:
            out["source"] = src
    return out


def view(home=None, env=None) -> dict:
    """{"available", "state": idle | pulling | done | failed, "line", "hover", "pct", "error"}. available = the key is shown."""
    A = _asr()
    run = _live(home)
    last = rp.read_state(home, STATE)
    if run:
        done, total = float(run.get("done") or 0), float(run.get("total") or 0)
        out = {"ok": True, "available": True, "state": "pulling", "line": str(run.get("line") or "Pulling the faster ear"),
               "hover": HOVER, "pct": round(100.0 * done / total, 1) if total else 0.0, "error": ""}
        return _with_source(out, A, env)
    offer = A.ear_offer()
    state = "idle"
    err = ""
    if last.get("state") == "failed" and last.get("error"):
        state, err = "failed", str(last["error"])
    elif last.get("state") == "done" and A.cohere_ready():
        state = "done"
    return _with_source({"ok": True, "available": bool(offer["available"]), "state": state, "line": offer["line"], "hover": HOVER,
                         "pct": 0.0, "error": err, "licence": A.COHERE_LICENCE}, A, env)


def _row(A) -> dict:
    return {"id": ID, "engine": ID, "label": "The faster ear", "repo": A.COHERE_REPO, "revision": A.COHERE_REV,
            "hub": "https://huggingface.co", "license": A.COHERE_LICENCE,
            "files": [{"name": rel, "path": rel, "subfolder": A.COHERE_STAGE.name, "size": n, "sha256": h}
                      for rel, (n, h) in A.COHERE_FILES.items()]}


def start(home=None, env=None, opener=None, spawn=None) -> dict:
    """The Pull press: the refusals now, the pull on its own thread. NEVER restarts or switches anything."""
    A = _asr()
    spawn = spawn or SPAWN
    with _LOCK:
        if _live(home):
            return {"ok": False, "error": "The faster ear is already being pulled."}
        if A.cohere_ready():
            return {"ok": True, "note": "Ready: nothing to pull."}
        try:
            A._refuse_before_first_byte(A.COHERE_DOWNLOAD_BYTES + A.COHERE_UNPACKED_BYTES, A.COHERE)
        except Exception as e:  # noqa: BLE001 - one plain sentence, never a traceback
            return {"ok": False, "error": str(e)[:300]}
        row = _row(A)
        total = rp.total_bytes(row)
        rp._write_state(home, {"id": ID, "state": "pulling", "pid": os.getpid(), "done": 0, "total": total,
                               "line": rp.line(row["label"], 0, total), "error": "", "at": time.time()}, STATE)
        _RUNNING[0] = True
    job_env = dict(os.environ) if env is None else dict(env)

    def job():
        try:
            problems = rp.pull(row, home, job_env, ticked=True, opener=opener, models=A.ROOT, state=STATE)
            if not problems:
                A.finish_cohere(A.COHERE_STAGE, A.COHERE, log=lambda *a: None)
                rp._write_state(home, dict(rp.read_state(home, STATE), state="done", error=""), STATE)
        except Exception as e:  # noqa: BLE001
            rp._write_state(home, dict(rp.read_state(home, STATE), state="failed", error=(str(e) or type(e).__name__)[:300]), STATE)
        finally:
            _RUNNING[0] = False
    spawn(job)
    return {"ok": True, "note": "Pulling the faster ear (%d MB)." % int(round(total / 1e6))}
