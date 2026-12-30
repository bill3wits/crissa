"""The brain card's Pull key (build 28, plan C2). The kit ships no engine and no weights: a brain is pulled only when the
person presses Pull, from a row of the tested list, never switched or started by the pull.

THE ROW KIND. config/tested-pulls.json holds engine rows (the Render page) and, since build 28, rows of
  "kind": "brain"  with  id (the preset id of config/crissa-brain-presets.json), repo ("org/name"), revision (a pinned
  commit, never a branch name), files [{"path", "size", optional "sha256"}] (a row that lists only "patterns" is valid but
  not pullable: this build does not read a hub's file listing), license, need_gb, and optionally hub, license_text,
  license_card, use_restriction (true = the page's licence tick is required), notes.
No brain row ships in the file: each brain's licence and revision are looked up and listed by a person first.

THE PULL is lib/crissa_render_pull.pull (one loop for both pages): files go to <brains folder>/.staging/<folder>/ first, with
the Range resume, the size cap and the sha256 check; only when EVERY file is there and the folder looks like a model does the
whole folder move to <brains folder>/<folder> (the name the preset's OPS_MODEL gives), where the card finds it. A failed pull
leaves its partial files in .partial / .staging (they resume on the next press and Clean House lists them); the folder is
never offered half done. Nothing here switches, starts or restarts anything.

THE VIEW (what the card shows for an absent brain): ok only with a valid row, the disk passing (under the kit's 89 % gate and
the row's need_gb plus the list's margin_gb free), and offline mode (CRISSA_OFFLINE) off; otherwise one plain sentence.

Paths for tests: CRISSA_PANEL_BRAIN_DIRS (the card's own: the first folder is where a brain lands), CRISSA_RENDER_PULL_LIST
(another tested list), CRISSA_RENDER_PULL_HUB. Pure stdlib plus the two modules named."""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
from pathlib import Path

import crissa_render_pull as rp

KIND = "brain"
STATE = "brain-pull.json"
STAGING = ".staging"
DISK_LIMIT_PCT = 89
NO_ROW = "No tested download is listed for this brain yet."
_TRUE = ("1", "true", "yes", "on")
_LOCK = threading.Lock()
_THREADS: dict = {}
_UNPINNED = ("", "main", "master", "latest", "head")
_SHA = re.compile(r"^[0-9a-fA-F]{64}$")


def SPAWN(fn, name="brain-pull"):      # tests run it at once
    t = threading.Thread(target=fn, name=name, daemon=True)
    t.start()
    return t


def _env(env):
    return os.environ if env is None else env


def offline(env=None) -> bool:
    return str(_env(env).get("CRISSA_OFFLINE", "0")).strip().lower() in _TRUE


# ---- the row kind ---------------------------------------------------------------------------------------------------------
def _bad_path(p) -> bool:
    p = str(p or "")
    return (not p) or p.startswith("/") or "\\" in p or "\0" in p or ".." in p.split("/") or p.endswith("/")


def validate(row) -> str:
    """'' when `row` is a usable brain row; else the one plain reason. Checks the schema only (nothing is read from disk)."""
    if not isinstance(row, dict) or row.get("kind") != KIND:
        return "it is not a brain row"
    if not str(row.get("id") or "").strip():
        return "it has no id"
    if not re.match(r"^[\w.-]+/[\w.-]+$", str(row.get("repo") or "")):
        return "its repo is not written as org/name"
    if str(row.get("revision") or "").strip().lower() in _UNPINNED:
        return "its revision is not pinned to one commit"
    if not str(row.get("license") or "").strip():
        return "it names no licence"
    try:
        if float(row.get("need_gb")) <= 0:
            return "its need_gb is not a positive number"
    except (TypeError, ValueError):
        return "its need_gb is not a number"
    hub = str(row.get("hub") or "https://huggingface.co")
    if not hub.startswith("https://"):
        return "its hub is not an https address"
    files, pats = row.get("files"), row.get("patterns")
    if not files and not pats:
        return "it lists neither files nor patterns"
    if files:
        if not isinstance(files, list):
            return "its files are not a list"
        seen = set()
        for f in files:
            if not isinstance(f, dict) or _bad_path(f.get("path")):
                return "a file path in it is not a plain relative path"
            if f["path"] in seen:
                return "%s is listed twice" % f["path"]
            seen.add(f["path"])
            try:
                if int(f.get("size")) <= 0:
                    return "%s has no positive size" % f["path"]
            except (TypeError, ValueError):
                return "%s has no size" % f["path"]
            if f.get("sha256") and not _SHA.match(str(f["sha256"])):
                return "%s has a sha256 that is not 64 hex digits" % f["path"]
    elif not (isinstance(pats, list) and all(isinstance(x, str) and x for x in pats)):
        return "its patterns are not a list of text"
    return ""


def rows(env=None, path=None) -> dict:
    """{preset id: row} for every brain row on the list (valid or not; check with validate)."""
    out = {}
    for r in rp.load_list(path, env).get("pulls") or []:
        if isinstance(r, dict) and r.get("kind") == KIND and str(r.get("id") or ""):
            out[str(r["id"])] = r
    return out


def row_for(preset_id: str, env=None, path=None) -> dict | None:
    return rows(env, path).get(str(preset_id or ""))


def folder_name(preset_id: str) -> str:
    """The folder a pulled brain lands in: the name the preset's OPS_MODEL gives (what the card's finder looks for)."""
    try:
        import crissa_brain_picker as kp  # noqa: PLC0415
        p = (kp.load().get("presets") or {}).get(preset_id) or {}
        return str(Path(str((p.get("env") or {}).get(kp.LANE["model_env"]) or "")).name)
    except Exception:  # noqa: BLE001
        return ""


def pull_row(row: dict, name: str) -> dict:
    """The row as the shared pull loop reads it: every file under .staging/<name>/, named by its repo path."""
    out = dict(row)
    out["engine"] = row["id"]
    out["label"] = str(row.get("label") or name or row["id"])
    out["files"] = [{"name": f["path"], "path": f["path"], "subfolder": "%s/%s" % (STAGING, name), "size": int(f["size"]),
                     "sha256": str(f.get("sha256") or "").lower()} for f in row.get("files") or []]
    return out


def brains_root(home=None, env=None) -> Path:
    got = str(_env(env).get("CRISSA_PANEL_BRAIN_DIRS") or "").strip()
    if got:
        return Path(got.split(os.pathsep)[0]).expanduser()
    return rp._home(home) / "models"


# ---- the checks ------------------------------------------------------------------------------------------------------------
def _disk(path: Path):
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    u = shutil.disk_usage(p)
    return round(100.0 * u.used / u.total) if u.total else 100, u.free


def _need_why(row: dict, root: Path, env, disk) -> str:
    """'' when the disk passes: under the kit's gate and room for the row's need_gb plus the list's margin."""
    pct, free = (disk or _disk)(root)
    if pct >= DISK_LIMIT_PCT:
        return "The disk is at %d%%; a download waits until it is under %d%%." % (pct, DISK_LIMIT_PCT)
    need = float(row.get("need_gb") or 0) * rp.GB + rp.margin_bytes(env)
    if free < need:
        return "This brain needs %s GB free; %s GB are free." % (rp.gb(need), rp.gb(free))
    return ""


def _pullable_why(preset_id: str, env=None, disk=None, home=None) -> tuple:
    """(row, why): why '' = nothing in the way. row None = no usable row."""
    row = row_for(preset_id, env)
    if row is None:
        return None, NO_ROW
    bad = validate(row)
    if bad:
        return None, "The tested download for this brain cannot be used: %s." % bad
    if not row.get("files"):
        return None, "Its tested download lists patterns, not files, so it cannot be pulled yet."
    if not folder_name(preset_id):
        return None, "This brain has no folder name in the kit's list, so it cannot be pulled."
    if offline(env):
        return row, "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched."
    _no = rp._one_question("", "the brain pull", _env(env))      # build 31: the one question (kill-search, the Office lock)
    if _no:
        return row, _no
    why = _need_why(row, brains_root(home, env), env, disk)
    return row, why


# ---- what the card shows ---------------------------------------------------------------------------------------------------
def live(preset_id: str, home=None):
    s = rp.read_state(home, STATE)
    if s.get("id") != preset_id or s.get("state") != "pulling":
        return None
    t = _THREADS.get(preset_id)
    if int(s.get("pid") or 0) == os.getpid():
        return s if (t is not None and t.is_alive()) else None
    return s if rp._alive(s.get("pid")) else None


def view_for(choice: dict, home=None, env=None, disk=None) -> dict:
    """The card's `pull` part for a choice whose folder is absent. With no row: exactly {ok False, why: NO_ROW}."""
    pid = str((choice or {}).get("preset") or (choice or {}).get("id") or "")
    run = live(pid, home)
    if run:
        done, total = float(run.get("done") or 0), float(run.get("total") or 0)
        out = {"ok": False, "state": "pulling", "why": "Pulling: %s" % run.get("line"), "line": str(run.get("line") or ""),
               "pct": round(100.0 * done / total, 1) if total else 0.0}
        if rp.source_on(env) and row_for(pid, env):
            out["source"] = rp.source_url(row_for(pid, env), env)
        return out
    row, why = _pullable_why(pid, env, disk, home)
    if row is None:
        return {"ok": False, "why": why}
    total = sum(int(f["size"]) for f in row["files"])
    lic = str(row.get("license") or "")
    out = {"ok": not why, "why": why or "Pull %s GB. Licence: %s." % (rp.gb(total), lic), "size_gb": rp.gb(total),
           "license": lic, "license_text": str(row.get("license_text") or ""),
           "use_restriction": bool(row.get("use_restriction")), "need_gb": row.get("need_gb")}
    if rp.source_on(env):
        out["source"] = rp.source_url(row, env)     # the page that lists what a press fetches (text; nothing reads it)
    last = rp.read_state(home, STATE)
    if last.get("id") == pid and last.get("state") == "failed" and last.get("error"):
        out["last_error"] = str(last["error"])
        if not why:
            out["why"] += " Last pull: %s. Pull again resumes it." % last["error"]
    return out


# ---- the press -------------------------------------------------------------------------------------------------------------
def _looks_like_model(d: Path) -> bool:
    try:
        import crissa_panel_brain as pb  # noqa: PLC0415
        return pb._is_brain(d)
    except Exception:  # noqa: BLE001
        return (d / "config.json").is_file() and any(d.glob("*.safetensors"))


def _finish(row: dict, name: str, root: Path, home, problems: list) -> None:
    """After the shared loop: fail on any problem; else the staged folder must look like a model, then moves into place."""
    stage, final = root / STAGING / name, root / name
    if problems:
        rp._write_state(home, dict(rp.read_state(home, STATE), state="failed", error="; ".join(problems)[:300]), STATE)
        return
    if not _looks_like_model(stage):
        rp._write_state(home, dict(rp.read_state(home, STATE), state="failed",
                                   error="the pulled files do not make a model folder (no config or weights); left in %s" % STAGING),
                        STATE)
        return
    os.replace(stage, final)
    try:
        (root / STAGING).rmdir()
    except OSError:
        pass
    rp._write_state(home, dict(rp.read_state(home, STATE), state="done", error=""), STATE)


def start(choice: dict, home=None, env=None, licence=False, opener=None, disk=None, spawn=None) -> dict:
    """The Pull press for one choice. Refuses in one plain sentence, or starts the pull on its own thread and answers at once.
    NEVER switches or starts a brain."""
    pid = str((choice or {}).get("preset") or (choice or {}).get("id") or "")
    if not pid:
        return {"ok": False, "error": "No such brain."}
    with _LOCK:
        if any(t is not None and t.is_alive() for t in _THREADS.values()) or any(live(k, home) for k in _THREADS):
            return {"ok": False, "error": "A brain is already being pulled."}
        row, why = _pullable_why(pid, env, disk, home)
        if row is None or why:
            return {"ok": False, "error": why}
        name = folder_name(pid)
        root = brains_root(home, env)
        if (root / name).exists():
            return {"ok": False, "error": ("%s is already on this computer." % name) if _looks_like_model(root / name) else
                    "A folder named %s is already there and is not a model; it is left alone." % name}
        if row.get("use_restriction") and licence is not True:
            return {"ok": False, "error": "Tick the licence (%s) first." % row["license"]}
        prow = pull_row(row, name)
        total = sum(f["size"] for f in prow["files"])
        env2 = dict(os.environ) if env is None else dict(env)
        rp._write_state(home, {"id": pid, "state": "pulling", "pid": os.getpid(), "done": 0, "total": total,
                               "line": rp.line(prow["label"], 0, total), "error": "", "at": time.time()}, STATE)

        def job():
            try:
                problems = rp.pull(prow, home, env2, ticked=True, opener=opener, models=root, state=STATE)
                _finish(row, name, root, home, problems)
            except rp.Refused as e:
                rp._write_state(home, dict(rp.read_state(home, STATE), state="failed", error=str(e)[:300]), STATE)
            except Exception as e:  # noqa: BLE001  one plain line on the card, never a dead pull
                rp._write_state(home, dict(rp.read_state(home, STATE), state="failed", error=(str(e) or type(e).__name__)[:300]), STATE)
        _THREADS[pid] = _Starting()
    t = (spawn or SPAWN)(job)
    _THREADS[pid] = t if hasattr(t, "is_alive") else _Done()
    return {"ok": True, "note": "Pulling %s (%s GB). Nothing is switched when it is done." % (prow["label"], rp.gb(total))}


class _Starting:
    @staticmethod
    def is_alive() -> bool:
        return True


class _Done:
    @staticmethod
    def is_alive() -> bool:
        return False
