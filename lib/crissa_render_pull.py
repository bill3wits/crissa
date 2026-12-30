"""THE RENDER PAGE'S ENGINE PULL AND RUN-IF-ALL-SET (build 26, items 3 and 4 of share PLAN-20261205-render-included-in-26.md).

THE TESTED LIST, config/tested-pulls.json: one row per engine, pinned (hub repo at one revision, each file with its path in
the repo, the model subfolder it goes into, its size and sha256, the licence and a pointer to its text, the card memory it
needs). Weights never ship in the kit: the person pulls them at their own press.

THE PULL (from scripts/flashhead-weights.py's way: a file goes to <models>/.partial/ first and is moved in only after its
size and sha256 match), plus:
  - an HTTP Range RESUME of a partial file (a cut transfer goes on from its last byte; a server that ignores the Range
    starts that file over);
  - a progress line in few words ("Qwen image: 12.1 of 30.1 GB") in <home>/render/pull.json, which the page reads;
  - NO fixed per-file cap: a file is never written past its listed size (the list is the cap), and the command line tool
    sets its file-size limit from the list's largest file;
  - the LICENCE TICK before the first byte (no tick = refused, nothing asked of the hub);
  - a DISK check before starting (free >= what is still to come + the list's margin_gb);
  - the card fit is the page's own (need + the engine file's headroom), shown first on the pull's face.

RUN IF ALL SET: the setting <home>/render/render.json {"models": DIR, "runner": PATH, "models_read_only": true|false}.
When every file of the row is found under DIR/<subfolder>/<name> by name + size + sha256, the row is ready and the Render
key just runs: NO download. The sha is cached by path + size + mtime (<home>/render/sha-cache.json), so a press does not
re-read 30 GB. "runner" is the ComfyUI runner script the comfy engine starts per job (the runner builder fills it; an env
CRISSA_RENDER_COMFY_RUNNER still wins); DIR reaches the runner as CRISSA_RENDER_MODELS (its extra model folder).
"models_read_only": true = this folder is only read (the reference machine points it at a models folder of its own): a pull into
it is refused.

The row states on the page: not pulled (Pull, the size and the licence tick), checking (a first sha read), pulling (a
bar), ready, in use. Visible words never say her / she.

Switch: CRISSA_RENDER_PULL=1 (default off: the page is as before; no setting is read, no pull answers). Test settings:
CRISSA_RENDER_PULL_HUB (the hub address, e.g. a loopback server), CRISSA_RENDER_PULL_LIST (another tested list),
CRISSA_RENDER_MODELS (the models folder; the setting's otherwise). Pure stdlib."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIST_FILE = ROOT / "config" / "tested-pulls.json"
CHUNK = 4 * 1024 * 1024
GB = 1e9
TICK_S = 1.0
UA = "render-pull/1"                    # a generic client name: nothing of the kit, project, person or machine
_LOCK = threading.Lock()
_THREADS: dict = {}                   # engine id -> the pull thread in this process
_CHECKS: dict = {}                    # engine id -> a first sha check running in this process


def SPAWN(fn, name="render-pull"):    # tests run it at once
    t = threading.Thread(target=fn, name=name, daemon=True)
    t.start()
    return t


class _Starting:
    @staticmethod
    def is_alive() -> bool:
        return True


class Refused(RuntimeError):
    """A pull refused before its first byte (no tick, no disk room, a read-only folder, ...)."""


class PullError(RuntimeError):
    pass


def _env(env):
    return os.environ if env is None else env


def _get(name, env=None, default=""):
    return str(_env(env).get(name, default) or "").strip()


def on(env=None) -> bool:
    return _get("CRISSA_RENDER_PULL", env, "0").lower() in ("1", "true", "yes", "on")


# ---- the tested list ------------------------------------------------------------------------------------------------------
def extra_rows_on(env=None) -> bool:
    # 0 (shipped) | 1: at 1 the rows marked "extra": true (the two further brains, build 31) are listed; at 0 every reader answers as without them
    return _get("CRISSA_BRAIN_ROWS_EXTRA", env, "0").lower() in ("1", "true", "yes", "on")


def load_list(path=None, env=None) -> dict:
    p = Path(path or _get("CRISSA_RENDER_PULL_LIST", env) or LIST_FILE)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"pulls": []}
    if not isinstance(d, dict):
        return {"pulls": []}
    if isinstance(d.get("pulls"), list) and not extra_rows_on(env):
        d = dict(d, pulls=[r for r in d["pulls"] if not (isinstance(r, dict) and r.get("extra"))])
    return d


def row_for(engine_id: str, env=None, path=None) -> dict | None:
    for r in load_list(path, env).get("pulls") or []:
        if isinstance(r, dict) and engine_id and engine_id in (r.get("engine"), r.get("id")):
            return r
    return None


def margin_bytes(env=None, path=None) -> int:
    try:
        return int(float(load_list(path, env).get("margin_gb", 2)) * GB)
    except (TypeError, ValueError):
        return int(2 * GB)


def total_bytes(row: dict) -> int:
    return sum(int(f["size"]) for f in row.get("files") or [])


def file_url(row: dict, f: dict, env=None) -> str:
    hub = (_get("CRISSA_RENDER_PULL_HUB", env) or str(row.get("hub") or "")).rstrip("/")
    return "%s/%s/resolve/%s/%s" % (hub, row["repo"], row["revision"], f["path"])


def source_on(env=None) -> bool:
    """CRISSA_PULL_SOURCE_LINE (kill only, default 1): the pages show the address a pull fetches from."""
    return _get("CRISSA_PULL_SOURCE_LINE", env, "1").strip().lower() not in ("0", "off", "false", "no")


def source_url(row: dict, env=None) -> str:
    """The page a person can open to inspect exactly what a pull fetches: <hub>/<repo>/tree/<revision>. The hub is the one
    file_url uses. '' when the row has no repo or no revision, or the hub is not an https address. No network."""
    try:
        hub = (_get("CRISSA_RENDER_PULL_HUB", env) or str(row.get("hub") or "")).strip().rstrip("/")
        repo = str(row.get("repo") or "").strip().strip("/")
        rev = str(row.get("revision") or "").strip()
    except AttributeError:
        return ""
    if not (repo and rev and hub.startswith("https://") and len(hub) > len("https://")):
        return ""
    return "%s/%s/tree/%s" % (hub, repo, rev)


def gb(n: float) -> str:
    return "%.1f" % (float(n) / GB)


def line(label: str, done: float, total: float) -> str:
    """The page's few words: 'Qwen image: 12.1 of 30.1 GB'."""
    return "%s: %s of %s GB" % (label, gb(done), gb(total))


# ---- the setting --------------------------------------------------------------------------------------------------------
def _home(h=None) -> Path:
    if h:
        return Path(h)
    try:
        import crissa_home
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def folder(h=None) -> Path:
    return _home(h) / "render"


def setting(h=None) -> dict:
    """<home>/render/render.json: {"models": DIR, "runner": PATH, "models_read_only": bool}; {} when absent."""
    try:
        d = json.loads((folder(h) / "render.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def models_dir(h=None, env=None) -> Path:
    return Path(_get("CRISSA_RENDER_MODELS", env) or setting(h).get("models") or (folder(h) / "models"))


def read_only(h=None, env=None) -> bool:
    return bool(setting(h).get("models_read_only")) and not _get("CRISSA_RENDER_MODELS", env)


def comfy_env(h=None, env=None) -> dict:
    """The env the comfy engine runs with: the setting's runner when no runner env is set, and the models folder as
    CRISSA_RENDER_MODELS. With the switch off: the env unchanged."""
    e = dict(_env(env))
    if not on(e):
        return e
    s = setting(h)
    if not str(e.get("CRISSA_RENDER_COMFY_RUNNER") or "").strip() and s.get("runner"):
        e["CRISSA_RENDER_COMFY_RUNNER"] = str(s["runner"])
    if not str(e.get("CRISSA_RENDER_MODELS") or "").strip():
        e["CRISSA_RENDER_MODELS"] = str(models_dir(h, e))
    return e


# ---- finding the files (sha cached by path + size + mtime) --------------------------------------------------------------
def sha256(path: Path) -> str:
    hsh = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(CHUNK), b""):
            hsh.update(b)
    return hsh.hexdigest()


def _cache_file(h=None) -> Path:
    return folder(h) / "sha-cache.json"


def _cache_load(h=None) -> dict:
    try:
        d = json.loads(_cache_file(h).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _cache_put(h, key: str, val: dict) -> None:
    with _LOCK:
        d = _cache_load(h)
        d[key] = val
        f = _cache_file(h)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, f)


def cached_sha(path: Path, h=None, read=True) -> str | None:
    """The file's sha256, from the cache when its size and mtime are unchanged; None = not cached and read=False."""
    try:
        st = path.stat()
    except OSError:
        return None
    key = str(path.resolve())
    c = _cache_load(h).get(key) or {}
    if c.get("size") == st.st_size and c.get("mtime_ns") == st.st_mtime_ns and c.get("sha256"):
        return str(c["sha256"])
    if not read:
        return None
    s = sha256(path)
    _cache_put(h, key, {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": s})
    return s


def target(models: Path, f: dict) -> Path:
    return Path(models) / str(f.get("subfolder") or "") / str(f["name"])


def found(row: dict, h=None, env=None, read=True) -> list:
    """Per file: {"name", "state": ok | missing | size | sha | unread, "path"}. unread = right size, sha not cached yet
    and read=False."""
    models = models_dir(h, env)
    out = []
    for f in row.get("files") or []:
        p = target(models, f)
        st = "missing"
        try:
            if p.stat().st_size != int(f["size"]):
                st = "size"
            else:
                s = cached_sha(p, h, read)
                st = "unread" if s is None else ("ok" if s == f["sha256"] else "sha")
        except OSError:
            st = "missing"
        out.append({"name": f["name"], "state": st, "path": str(p)})
    return out


def all_set(row: dict, h=None, env=None) -> bool:
    return bool(row.get("files")) and all(x["state"] == "ok" for x in found(row, h, env, read=True))


# ---- the pull ----------------------------------------------------------------------------------------------------------
def _partial(models: Path, f: dict) -> Path:
    return Path(models) / ".partial" / str(f.get("subfolder") or "") / str(f["name"])


def disk_free(path: Path) -> int:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def remaining(row: dict, models: Path, h=None) -> tuple[list, int, int]:
    """(the files still to fetch, the bytes still to come, the bytes already here incl. partials)."""
    todo, left, have = [], 0, 0
    for f in row.get("files") or []:
        size = int(f["size"])
        t = target(models, f)
        try:
            if t.stat().st_size == size and (not f.get("sha256") or cached_sha(t, h) == f["sha256"]):
                have += size
                continue
        except OSError:
            pass
        part = _partial(models, f)
        got = part.stat().st_size if part.is_file() else 0
        got = got if got <= size else 0
        todo.append(f)
        left += size - got
        have += got
    return todo, left, have


def _fetch(url: str, part: Path, size: int, tick, opener=None) -> None:
    """One file into its .partial, resuming from the bytes already there. Never writes past `size`."""
    opener = opener or urllib.request.urlopen
    part.parent.mkdir(parents=True, exist_ok=True)
    have = part.stat().st_size if part.is_file() else 0
    if have > size:
        part.unlink()
        have = 0
    if have == size:
        return
    headers = {"User-Agent": UA}
    if have:
        headers["Range"] = "bytes=%d-" % have
    req = urllib.request.Request(url, headers=headers)
    try:
        with opener(req, timeout=60) as r:
            code = getattr(r, "status", None) or r.getcode()
            if have and code == 206:
                cr = str(r.headers.get("Content-Range") or "")
                if not cr.startswith("bytes %d-" % have):
                    raise PullError("the hub answered a different part (%s)" % cr)
                mode = "ab"
            else:
                if have:
                    tick(-have)                       # the server ignored the Range: this file starts over
                have, mode = 0, "wb"
            with open(part, mode) as out:
                while True:
                    b = r.read(CHUNK)
                    if not b:
                        break
                    if have + len(b) > size:
                        raise PullError("%s is bigger than listed (%d bytes): stopped" % (part.name, size))
                    out.write(b)
                    have += len(b)
                    tick(len(b))
    except urllib.error.HTTPError as e:
        if e.code == 416 and have == size:
            return
        raise PullError("the hub said HTTP %d for %s" % (e.code, part.name)) from None
    except (http.client.HTTPException, OSError) as e:
        raise PullError("%s was cut off at %s of %s GB (%s); Pull again resumes it" % (
            part.name, gb(have), gb(size), type(e).__name__)) from None
    if have != size:
        raise PullError("%s was cut off at %s of %s GB; Pull again resumes it" % (part.name, gb(have), gb(size)))


STATE_NAME = "pull.json"


def _state_file(h=None, name: str = STATE_NAME) -> Path:
    return folder(h) / name


def _write_state(h, d: dict, name: str = STATE_NAME) -> None:
    f = _state_file(h, name)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.%d.tmp" % os.getpid())
    tmp.write_text(json.dumps(d) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def read_state(h=None, name: str = STATE_NAME) -> dict:
    try:
        d = json.loads(_state_file(h, name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def pulling(engine_id: str, h=None) -> dict | None:
    """The live pull of this engine (state file says pulling and its process is alive), else None."""
    s = read_state(h)
    if s.get("id") != engine_id or s.get("state") != "pulling":
        return None
    if int(s.get("pid") or 0) == os.getpid():
        t = _THREADS.get(engine_id)
        return s if (t is not None and t.is_alive()) else None
    return s if _alive(s.get("pid")) else None


def offline(env=None) -> bool:
    """b31 J13 C (kill switch CRISSA_RENDER_PULL_OFFLINE, default on): CRISSA_OFFLINE stops the engine-file pull too, as it stops
    the runner pull, the Update and the brain card's Pull."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_RENDER_PULL_OFFLINE", "1")).strip().lower() in ("0", "off", "false", "no"):
        return False
    return str(e.get("CRISSA_OFFLINE", "0")).strip().lower() in ("1", "true", "yes", "on")


OFFLINE_WORDS = "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched."


def _one_question(url: str, what: str, env=None) -> str:
    """Build 31: the one outbound question (lib/crissa_egress.refusal): "" = go, else the plain sentence. Opens nothing."""
    import sys as _sys  # noqa: PLC0415
    _lib = str(Path(__file__).resolve().parent)
    if _lib not in _sys.path:
        _sys.path.insert(0, _lib)
    import crissa_egress  # noqa: PLC0415
    return crissa_egress.refusal(url, what, env=env)


def check(row: dict, h=None, env=None, ticked=False, models=None) -> tuple[list, int, int]:
    """The refusals before the first byte. Returns (todo, bytes to come, bytes here); raises Refused."""
    if offline(env):
        raise Refused(OFFLINE_WORDS)
    _no = _one_question("", "the engine pull", env)      # build 31: the one question (offline mode again, kill-search, the Office lock)
    if _no:
        raise Refused(_no)
    if not ticked:
        raise Refused("Tick the licence (%s) first." % row.get("license", "the engine's"))
    explicit = bool(models)
    models = Path(models) if explicit else models_dir(h, env)
    if not explicit and read_only(h, env):
        raise Refused("The model folder %s is set read only here." % models)
    todo, left, have = remaining(row, models, h)
    need = left + margin_bytes(env)
    free = disk_free(models)
    if todo and free < need:
        raise Refused("Not enough disk: needs %s GB free (%s GB to come + %s GB margin), %s GB free." % (
            gb(need), gb(left), gb(margin_bytes(env)), gb(free)))
    return todo, left, have


def pull(row: dict, h=None, env=None, ticked=False, opener=None, say=None, models=None, state: str = STATE_NAME) -> list:
    """Every file of the row in place and checked; returns the problems in plain words ([] = all good). Refusals raise
    Refused before any byte is asked. Progress goes to <home>/render/pull.json (and `say`).
    (build 28, plan C2) `models` = another destination folder and `state` = another progress file name: the brain card's pull
    (lib/crissa_brain_pull.py) runs THIS function, so there is one pull loop. A file whose row lists no sha256 is held to its
    listed size only."""
    say = say or (lambda *_a: None)
    todo, left, have = check(row, h, env, ticked, models)
    models = Path(models) if models else models_dir(h, env)
    label = str(row.get("label") or row.get("id"))
    total = total_bytes(row)
    st = {"id": row.get("engine") or row.get("id"), "state": "pulling", "pid": os.getpid(), "done": have,
          "total": total, "line": line(label, have, total), "error": "", "at": time.time()}
    _write_state(h, st, state)
    last = [0.0]

    def tick(n):
        st["done"] += n
        now = time.monotonic()
        if now - last[0] >= TICK_S:
            last[0] = now
            st["line"], st["at"] = line(label, st["done"], total), time.time()
            _write_state(h, st, state)
            say(st["line"])
    problems = []
    for f in todo:
        part = _partial(models, f)
        try:
            _fetch(file_url(row, f, env), part, int(f["size"]), tick, opener)
        except PullError as e:
            problems.append(str(e))
            break                                      # the partial stays: Pull again resumes it
        say("checking %s" % f["name"])
        if f.get("sha256") and sha256(part) != f["sha256"]:
            problems.append("%s did not match its listed sha256 (not used)" % f["name"])
            st["done"] -= int(f["size"])
            part.unlink(missing_ok=True)
            break
        t = target(models, f)
        t.parent.mkdir(parents=True, exist_ok=True)
        os.replace(part, t)
        try:
            ts = t.stat()
            if f.get("sha256"):
                _cache_put(h, str(t.resolve()), {"size": ts.st_size, "mtime_ns": ts.st_mtime_ns, "sha256": f["sha256"]})
        except OSError:
            pass
        say("placed %s" % f["name"])
    st["line"], st["at"] = line(label, st["done"], total), time.time()
    st["state"], st["error"] = ("failed", "; ".join(problems)) if problems else ("done", "")
    _write_state(h, st, state)
    if not problems:
        shutil.rmtree(models / ".partial", ignore_errors=True)
    return problems


def start(engine_id: str, h=None, env=None, ticked=False, opener=None) -> dict:
    """The page's Pull press: the refusals now, the pull on its own thread. {"ok", "note"|"error"}."""
    row = row_for(engine_id, env)
    if row is None:
        return {"ok": False, "error": "No tested pull for this engine."}
    with _LOCK:
        if pulling(row.get("engine") or engine_id, h):
            return {"ok": False, "error": "Already pulling."}
        try:
            todo, left, _have = check(row, h, env, ticked)
        except Refused as e:
            return {"ok": False, "error": str(e)}
        if not todo:
            return {"ok": True, "note": "Ready: nothing to pull."}
        eid = row.get("engine") or engine_id
        _write_state(h, {"id": eid, "state": "pulling", "pid": os.getpid(), "done": total_bytes(row) - left,
                         "total": total_bytes(row), "line": line(row.get("label") or eid, total_bytes(row) - left,
                                                                 total_bytes(row)), "error": "", "at": time.time()})
        job_env = dict(os.environ) if env is None else dict(env)

        def job():
            try:
                pull(row, h, job_env, ticked=True, opener=opener)
            except Refused as e:
                _write_state(h, dict(read_state(h), state="failed", error=str(e)))
            except Exception as e:  # noqa: BLE001  one plain line on the page, never a dead pull
                _write_state(h, dict(read_state(h), state="failed", error=(str(e) or type(e).__name__)[:300]))
        _THREADS[eid] = _Starting()                     # a second press waits for this one
    t = SPAWN(job)                                       # outside the lock: the pull takes it for the sha cache
    _THREADS[eid] = t if isinstance(t, threading.Thread) else None
    return {"ok": True, "note": "Pulling %s (%s GB)." % (row.get("label") or eid, gb(left))}


# ---- the row on the page ------------------------------------------------------------------------------------------------
def _check_async(row: dict, h, env) -> None:
    eid = row.get("engine") or row.get("id")
    t = _CHECKS.get(eid)
    if t is not None and t.is_alive():
        return
    _CHECKS[eid] = SPAWN(lambda: found(row, h, env, read=True), name="render-pull-check")


UNTESTED = "Not yet tested by the kit: no picture has been drawn from these files on a card by it."


def row_state(engine_id: str, h=None, env=None, job_engine: str = "", wait: bool = True) -> dict | None:
    """The engine row's pull part for the page, or None (switch off / no tested pull). state: not pulled | checking |
    pulling | ready | in use; words (the chip), line (the bar's words), pct, hover (size, licence, folder).
    b28 D1: "proven": false on a row (sizes and fingerprints read from the hub, no card run yet) is carried as proven
    False with the untested words in the hover; "use_restriction": true (a licence that limits use) is carried too."""
    out = _row_state(engine_id, h, env, job_engine, wait)
    if out is None:
        return None
    row = row_for(engine_id, env) or {}
    out["proven"] = row.get("proven") is not False
    out["use_restriction"] = bool(row.get("use_restriction"))
    if source_on(env):
        out["source"] = source_url(row, env)
    if not out["proven"]:
        out["hover"] = (str(out.get("hover") or "").rstrip() + " " + UNTESTED).strip()
    return out


def _row_state(engine_id: str, h=None, env=None, job_engine: str = "", wait: bool = True) -> dict | None:
    if not on(env):
        return None
    row = row_for(engine_id, env)
    if row is None:
        return None
    label = str(row.get("label") or engine_id)
    total = total_bytes(row)
    base = {"size_gb": gb(total), "license": str(row.get("license") or ""),
            "license_text": str(row.get("license_text") or ""), "license_card": str(row.get("license_card") or ""),
            "need_gb": row.get("need_gb"), "folder": str(models_dir(h, env)), "read_only": read_only(h, env)}
    live = pulling(engine_id, h)
    if live:
        done = float(live.get("done") or 0)
        return dict(base, state="pulling", words="pulling", line=line(label, done, total),
                    pct=round(100.0 * done / total, 1) if total else 0.0,
                    hover="%s. Licence: %s." % (line(label, done, total), base["license"]))
    got = found(row, h, env, read=wait)
    if any(x["state"] == "unread" for x in got):
        _check_async(row, h, env)
        return dict(base, state="checking", words="checking", line="", pct=0.0,
                    hover="Checking the files in %s (once)." % base["folder"])
    if all(x["state"] == "ok" for x in got):
        st = "in use" if job_engine == engine_id else "ready"
        return dict(base, state=st, words=st, line="", pct=100.0,
                    hover="All %d files found and checked in %s. Licence: %s." % (len(got), base["folder"],
                                                                                    base["license"]))
    last = read_state(h)
    why = ""
    if last.get("id") == engine_id and last.get("state") in ("failed", "pulling"):
        why = str(last.get("error") or "") or "Stopped at %s." % line(label, last.get("done") or 0, total)
    _todo, left, have = remaining(row, models_dir(h, env), h)
    hover = "Pull %s GB (%s to come). Licence: %s%s. Into %s." % (
        gb(total), gb(left), base["license"], (" (" + base["license_text"] + ")") if base["license_text"] else "",
        base["folder"])
    if why:
        hover += " Last pull: " + why
    return dict(base, state="not pulled", words="not pulled", line=line(label, have, total) if have else "",
                pct=round(100.0 * have / total, 1) if total else 0.0, left_gb=gb(left), hover=hover,
                error=why)
