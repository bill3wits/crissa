"""AN UPDATE CAN NEVER BREAK A WORKING INSTALL (build 28, part B1 of share PLAN-20261210-build-28.md; the owner's words
12-05: every button pulls or starts, versions pinned by a tested list, an update tests itself and rolls back by itself,
check-and-tell, a switch for offline offices).

ONE module for any item that keeps its versions BESIDE each other (a folder per version, one of them current, one the
previous). Six small functions, every one of them REFUSING in one plain sentence and never raising:

    build_beside(item, target)   builds the tested target in its own folder; never current
    smoke_test(item, version)    the kind's fixed checks against the built folder, without making it current
    activate(item, version)      only after a recorded pass for exactly that version, never while the item is busy
    rollback(item)               back to the previous version, under the same busy refusal
    prune_old(item, keep, confirm)   a dry list unless confirm=True; never current, previous, a locked or foreign folder
    update(item)                 build_beside, smoke_test, activate in a row, stopping at the first refusal

THE TRIAL (B1b, the foreman's ruling): a smoke test proves the folder is whole and its Python imports, NOT that the item
starts or does its work. So a version activated on a smoke test alone is ON TRIAL: activate() records it. The kind's first
real success calls confirm_trial(); a start failure or a first job that ends in an error calls trial_failed(), which rolls
back by itself (under rollback()'s busy rule; a refused rollback is recorded and said) and leaves one plain line for the
page. After the trial is confirmed nothing rolls back by itself. clear_stale_lock() removes a build lock only when its
process is gone AND it is older than LOCK_LIMIT_S.

NOTHING HERE DELETES OR CHANGES THE VERSION IN USE except activate() and rollback(), which move the pointer through the
kind's own writer (for the Render runner, lib/crissa_render_runner.py activate_version and go_back) and leave both
folders whole. The world is injected (World: clock, disk reader, command runner, environment, pid check; the item's busy
reader), so a test needs no network, no card and no real install.

THE KIND IS A ROW, NOT A CODE PATH: an Item holds callables (its tested rows, state, build, checks, switch, back, busy).
render_runner() is the first kind; a brain model is a second factory of the same shape, not built here.

THE TESTED LIST: the Render runner's tested rows are the kit's runner pins (config/crissa-render-runner.json: one pin per
tested ComfyUI tag with its commit, lock and set). config/tested-pulls.json is the list of MODEL FILES for the engine pull; a
runner is not a model file and has no row there. Offline office: CRISSA_OFFLINE=1 refuses every build (nothing is fetched).

State: <versions folder>/item-update.json = {"versions": {name: {"status", "built_at", "smoke"}}, "progress", "last_update",
"restart_owed"}; written atomically. Pure stdlib.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import crissa_render_runner as _rr

try:
    from crissa_update import DISK_LIMIT_PCT
except Exception:  # noqa: BLE001
    DISK_LIMIT_PCT = 89
RECORD = "item-update.json"
NOT_TESTED = " It is not tested by the kit."
LOCK_LIMIT_S = 3 * 3600          # a build lock older than this is reported as left over, never broken
_TRUE = ("1", "true", "yes", "on")


# ---- the injected world ---------------------------------------------------------------------------------------------------
def _alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def _disk(path) -> tuple:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    u = shutil.disk_usage(p)
    return (round(100.0 * u.used / u.total) if u.total else 100, u.free)


@dataclass
class World:
    now: Callable = time.time
    disk: Callable = _disk                      # (path) -> (percent used, free bytes)
    run: Callable = subprocess.run              # the command runner (git, uv, python)
    env: dict = field(default_factory=lambda: dict(os.environ))
    alive: Callable = _alive                    # (pid) -> bool
    pid: int = field(default_factory=os.getpid)


@dataclass
class Item:
    name: str
    label: str
    base: Path                                  # the versions folder: one folder per version beside the others
    rows: Callable                              # () -> the tested rows, each {"version", "need_gb", ...}
    state: Callable                             # () -> {"current", "previous"}
    build: Callable                             # (row) -> {"ok", "why"}: builds base/<version>, never current
    checks: Callable                            # (version, row) -> [(name, fn() -> (ok, detail))]
    complete: Callable                          # (version) -> bool: the folder is whole
    switch: Callable                            # (version) -> {"ok", "why"}: the kind's own writer
    back: Callable                              # () -> {"ok", "why"}: the kind's own go-back
    busy: Callable = lambda: ""                 # () -> '' or a plain sentence
    unproven: Callable = lambda: ""             # () -> '' or a sentence: a newer version is built in, its set not proven
    restart_unit: str = ""                      # a unit that must restart for a new current ('' = none)
    world: World = field(default_factory=World)


# ---- small helpers --------------------------------------------------------------------------------------------------------
def _fail(why: str, **kv) -> dict:
    return dict(kv, ok=False, why=why)


def _hhmm(t) -> str:
    try:
        return time.strftime("%H:%M", time.localtime(float(t)))
    except (OSError, ValueError, OverflowError, TypeError):
        return "an unknown time"


def offline(item: Item) -> bool:
    """True when CRISSA_OFFLINE is set in the item's world: nothing is fetched or built."""
    return str(item.world.env.get("CRISSA_OFFLINE", "0")).strip().lower() in _TRUE


def outside_refusal(item: Item, what: str = "this update") -> str:
    """Build 31: the one outbound question (lib/crissa_egress.refusal) in the item's world: "" = go, else the plain sentence
    (offline mode, kill-search, or Office with a document open). Asked after offline() at every place that fetches or builds."""
    import crissa_egress  # noqa: PLC0415
    return crissa_egress.refusal("", what, env=item.world.env)


def record(item: Item) -> dict:
    try:
        d = json.loads((item.base / RECORD).read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    if not isinstance(d.get("versions"), dict):
        d["versions"] = {}
    return d


def _save(item: Item, d: dict) -> None:
    f = item.base / RECORD
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def _mark(item: Item, version: str, **kv) -> None:
    d = record(item)
    d["versions"][version] = dict(d["versions"].get(version) or {}, **kv)
    _save(item, d)


def _lock_path(item: Item, version: str) -> Path:
    return item.base / (version + ".build.lock")


def _lock_read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _lock_words(item: Item, version: str) -> str:
    """'' = no lock; else the plain sentence for a lock that is there. A lock is never removed here."""
    path = _lock_path(item, version)
    if not path.exists():
        return ""
    d = _lock_read(path)
    started, pid = d.get("started"), d.get("pid")
    age = item.world.now() - float(started or 0)
    if pid and item.world.alive(pid) and 0 <= age < LOCK_LIMIT_S:
        return "A build of %s is already running (started %s)." % (version, _hhmm(started))
    why = ("it is older than %d hours" % (LOCK_LIMIT_S // 3600)) if pid and item.world.alive(pid) else \
        ("process %s is not running" % pid if pid else "it names no process")
    return ("A lock file is left over from a build of %s (started %s; %s). It is not removed automatically: "
            "delete %s when no build is running." % (version, _hhmm(started), why, path))


def _newest(rows: list) -> dict:
    def key(r):
        m = re.match(r"^\s*v?(\d+)\.(\d+)\.(\d+)", str(r.get("version") or ""))
        return tuple(int(x) for x in m.groups()) if m else (-1,)
    return max(rows, key=key) if rows else {}


def _row(item: Item, target: str) -> dict:
    return next((r for r in item.rows() if str(r.get("version")) == str(target)), {})


def _bytes(p: Path) -> int:
    tot = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                tot += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return tot


# ---- a version whose trial failed is never a way back ----------------------------------------------------------------
def _day(ts) -> str:
    try:
        return time.strftime("%Y-%m-%d", time.localtime(float(ts)))
    except (TypeError, ValueError, OverflowError, OSError):
        return "an earlier day"


def failed_on_trial(item: Item) -> dict:
    """{version: {"why", "at"}} for every version whose trial failed and that has not since passed one."""
    f = record(item).get("failed_on_trial")
    return {str(k): dict(v) for k, v in f.items() if isinstance(v, dict)} if isinstance(f, dict) else {}


def failed_line(item: Item, version: str) -> str:
    f = failed_on_trial(item).get(str(version))
    return "%s did not work here on %s, so it is not offered as a way back." % (version, _day(f.get("at"))) if f else ""


def usable_previous(item: Item) -> str:
    """The kept version Go back may return to: the state's previous unless its trial failed ('' then)."""
    p = str(item.state().get("previous") or "")
    return "" if p and p in failed_on_trial(item) else p


# ---- 1. build beside ------------------------------------------------------------------------------------------------------
def build_beside(item: Item, target: str) -> dict:
    """Build the tested target in its own folder beside the others and record it as built. NOT current. Refuses: offline
    mode, a target that is not on the tested list, the version in use or the one kept for Go back, a build of the same
    target already running (or a lock left over), a disk at the kit's gate or short of the row's room. A failed build
    leaves the working version as it was. Never raises."""
    try:
        target = str(target or "")
        if offline(item):
            return _fail("Offline mode is on (CRISSA_OFFLINE), so nothing is fetched or built.")
        _no = outside_refusal(item)
        if _no:
            return _fail(_no)
        row = _row(item, target)
        if not row:
            tested = ", ".join(str(r.get("version")) for r in item.rows()) or "none"
            return _fail("%s is not on the kit's tested list (tested: %s), so it is not built." % (target or "That version", tested))
        st = item.state()
        if target == st.get("current"):
            return _fail("%s is the version in use already." % target)
        if target == usable_previous(item):
            return _fail("%s is the previous version, kept for Go back." % target)
        words = _lock_words(item, target)
        if words:
            return _fail(words)
        if item.complete(target):
            if not record(item)["versions"].get(target):
                _mark(item, target, status="built", built_at=item.world.now())
            return {"ok": True, "why": "%s is already built beside." % target, "version": target}
        pct, free = item.world.disk(item.base)
        if pct >= DISK_LIMIT_PCT:
            return _fail("The disk is at %d%%; an update waits until it is under %d%%." % (pct, DISK_LIMIT_PCT))
        need = float(row.get("need_gb") or 0)
        if need and free < need * 1e9:
            return _fail("The build needs %g GB free; %g GB are free." % (need, round(free / 1e9, 1)))
        item.base.mkdir(parents=True, exist_ok=True)
        lock = _lock_path(item, target)
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            return _fail(_lock_words(item, target) or "A build of %s is already running." % target)
        with os.fdopen(fd, "w") as f:
            json.dump({"pid": item.world.pid, "started": item.world.now()}, f)
        try:
            got = item.build(row)
        finally:
            try:
                lock.unlink()
            except OSError:
                pass
        if not got.get("ok"):
            _mark(item, target, status="build failed", why=str(got.get("why") or ""), at=item.world.now())
            return _fail("The build of %s failed: %s" % (target, got.get("why") or "no reason given"))
        _mark(item, target, status="built", built_at=item.world.now(), why="", **({"untested": True} if row.get("untested") else {}))
        return {"ok": True, "version": target,
                "why": "%s is built beside the version in use.%s" % (target, NOT_TESTED if row.get("untested") else "")}
    except Exception as e:  # noqa: BLE001
        return _fail("The build stopped: %s" % e)


# ---- 2. smoke test --------------------------------------------------------------------------------------------------------
def smoke_test(item: Item, version: str) -> dict:
    """Run the kind's fixed checks against a built version, in order, stopping at the first that fails; record the result
    ("passed" or "failed: <check>") with the time and every check's name. Makes nothing current. WHAT IT PROVES depends on
    the kind (see render_runner's checks). Never raises."""
    try:
        version = str(version or "")
        if not item.complete(version):
            return _fail("%s is not built here, so there is nothing to test." % (version or "That version"))
        words = _lock_words(item, version)
        if words:
            return _fail(words)
        row = _row(item, version) or {"version": version}
        done, bad = [], ""
        for name, fn in item.checks(version, row):
            try:
                ok, detail = fn()
            except Exception as e:  # noqa: BLE001
                ok, detail = False, "%s: %s" % (type(e).__name__, e)
            done.append({"name": name, "ok": bool(ok), "detail": str(detail or "")})
            if not ok:
                bad = name
                break
        smoke = {"at": item.world.now(), "ok": not bad, "checks": done, "failed": bad}
        status = "passed" if not bad else "failed: " + bad
        keep = record(item)["versions"].get(version, {}).get("status")
        _mark(item, version, status=("current" if keep == "current" and not bad else status), smoke=smoke)
        if bad:
            return _fail("The smoke test of %s failed at '%s': %s" % (version, bad, done[-1]["detail"] or "no detail"),
                         smoke=smoke)
        return {"ok": True, "why": "%s passed its smoke test (%d checks)." % (version, len(done)), "smoke": smoke}
    except Exception as e:  # noqa: BLE001
        return _fail("The smoke test stopped: %s" % e)


# ---- 3. activate ----------------------------------------------------------------------------------------------------------
def activate(item: Item, version: str) -> dict:
    """Make a tested version current (the one in use becomes previous). Refuses: no recorded pass for exactly this
    version, a folder that is no longer whole, the item busy. Never restarts a unit: a kind with a unit records it as
    'restart owed' in the item's record. Never raises."""
    try:
        version = str(version or "")
        rec = record(item)["versions"].get(version) or {}
        if not (rec.get("smoke") or {}).get("ok") or str(rec.get("status")) not in ("passed", "current"):
            return _fail("%s has no recorded pass of its smoke test, so it is not switched on." % (version or "That version"))
        st = item.state()
        if version == st.get("current"):
            return {"ok": True, "why": "%s is the version in use already." % version, "current": version}
        if not item.complete(version):
            return _fail("%s is no longer whole, so it is not switched on." % version)
        busy = item.busy()
        if busy:
            return _fail("%s. Try again when it is done." % busy.rstrip("."))
        old = st.get("current") or ""
        got = item.switch(version)
        if not got.get("ok"):
            return _fail("The switch to %s did not happen: %s" % (version, got.get("why") or "no reason given"))
        d = record(item)
        if old:
            d["versions"][old] = dict(d["versions"].get(old) or {}, status="previous")
        d["versions"][version] = dict(d["versions"].get(version) or {}, status="current", activated_at=item.world.now())
        d["trial"] = {"version": version, "from": old, "since": item.world.now()}     # on trial until a real success
        d.pop("rolled_back", None)                                                    # a later update that passes clears the old line
        if version in (d.get("failed_on_trial") or {}):                               # tried again: the old failure stays until it passes
            d["failed_on_trial"][version] = dict(d["failed_on_trial"][version], tried_again_at=item.world.now())
        if item.restart_unit:
            d["restart_owed"] = {"unit": item.restart_unit, "why": "%s is now %s" % (item.label, version),
                                 "at": item.world.now()}
        _save(item, d)
        return {"ok": True, "why": "%s is now %s; %s is kept for Go back." % (item.label, version, old or "nothing"),
                "current": version, "previous": old}
    except Exception as e:  # noqa: BLE001
        return _fail("The switch stopped: %s" % e)


# ---- 4. rollback ----------------------------------------------------------------------------------------------------------
def rollback(item: Item) -> dict:
    """Go back to the previous version (the kind's own go-back, folders untouched). Refuses with nothing to go back to, or
    while busy. Never raises."""
    try:
        st = item.state()
        al = record(item).get("alignment") if isinstance(record(item).get("alignment"), dict) else {}
        moves = al.get("moves") or []
        if not st.get("previous") and not moves:
            return _fail("There is no earlier version to go back to.")
        if st.get("previous") and not usable_previous(item) and not moves:
            return _fail(failed_line(item, st.get("previous")))
        busy = item.busy()
        if busy:
            return _fail("%s. Try again when it is done." % busy.rstrip("."))
        if moves:                                               # a set was brought in line: Go back returns the WHOLE set
            gone = _missing_old(moves)
            if gone:
                return _fail("The earlier file %s was removed, so the set cannot go back as a whole." % gone)
            if not (st.get("previous") and usable_previous(item) and al.get("runner_to") == st.get("current")):
                got = _undo_moves(item, moves, set_back=True)
                if got.get("ok"):
                    d = record(item)
                    d.pop("alignment", None)
                    d.pop("set_trial", None)
                    _save(item, d)
                    return {"ok": True, "why": "The model files and workflows are back as they were.",
                            "current": st.get("current"), "previous": st.get("previous") or ""}
                return got
        got = item.back()
        if not got.get("ok"):
            return _fail("Going back did not happen: %s" % (got.get("why") or "no reason given"))
        d = record(item)
        if moves:
            undone = _undo_moves(item, moves, set_back=True)
            if not undone.get("ok"):
                return _fail("The runner went back, but the files did not: %s" % undone.get("why"))
            d = record(item)
            d.pop("alignment", None)
            d.pop("set_trial", None)
        new, old = got.get("current"), got.get("previous")
        for v, s in ((new, "current"), (old, "previous")):
            if v:
                d["versions"][v] = dict(d["versions"].get(v) or {}, status=s)
        if item.restart_unit:
            d["restart_owed"] = {"unit": item.restart_unit, "why": "%s went back to %s" % (item.label, new),
                                 "at": item.world.now()}
        _save(item, d)
        return {"ok": True, "why": "%s is back on %s." % (item.label, new), "current": new, "previous": old}
    except Exception as e:  # noqa: BLE001
        return _fail("Going back stopped: %s" % e)


# ---- 5. prune -------------------------------------------------------------------------------------------------------------
def _version_folders(item: Item) -> list:
    out = []
    try:
        names = sorted(os.listdir(item.base))
    except OSError:
        return out
    for n in names:
        if n.endswith((".build.lock", ".tmp")) or n in (RECORD, "uv-cache", "state.json", "pull.lock", "pull.log") \
                or ".replaced-" in n:
            continue
        if (item.base / n).is_dir():                 # a symlink to a folder is listed too, and refused by its real path
            out.append(n)
    return out


def prune_old(item: Item, keep: int = 0, confirm: bool = False) -> dict:
    """The versions that could go: everything in the versions folder except current, previous and the `keep` newest of
    the rest. A dry list unless confirm=True. Never touches current, previous, a version with a build lock (any age),
    or a path whose real path leaves the versions folder. Refuses to delete while busy. Returns would_remove / refused
    ({"name", "bytes" | "why"}), would_free, freed (bytes, 0 for a dry list). Never raises."""
    try:
        st = item.state()
        protected = {st.get("current"), usable_previous(item)} - {"", None}
        base_real = os.path.realpath(item.base)
        names = _version_folders(item)
        rest = [n for n in names if n not in protected]
        rest.sort(key=lambda n: os.lstat(item.base / n).st_mtime, reverse=True)
        kept = set(rest[:max(0, int(keep))])
        would, refused = [], []
        for n in rest:
            if n in kept:
                continue
            p = item.base / n
            real = os.path.realpath(p)
            if os.path.dirname(real) != base_real or os.path.basename(real) != n:
                refused.append({"name": n, "why": "%s resolves outside the versions folder (%s), so it is left alone." % (n, real)})
            elif _lock_path(item, n.removesuffix(".building")).exists():
                refused.append({"name": n, "why": "%s has a build lock, so it is left alone." % n})
            else:
                would.append({"name": n, "bytes": _bytes(p)})
        out = {"ok": True, "dry": not confirm, "would_remove": would, "refused": refused,
               "would_free": sum(x["bytes"] for x in would), "freed": 0, "removed": []}
        if not confirm:
            return out
        busy = item.busy()
        if busy:
            return dict(out, ok=False, why="%s Nothing was removed." % busy.rstrip("."), freed=0, removed=[])
        for x in would:
            p = item.base / x["name"]
            if os.path.realpath(p) != os.path.join(base_real, x["name"]) or p.is_symlink():
                continue
            shutil.rmtree(p, ignore_errors=True)
            if not p.exists():
                out["removed"].append(x["name"])
                out["freed"] += x["bytes"]
        return out
    except Exception as e:  # noqa: BLE001
        return _fail("The clean-up stopped: %s" % e, dry=True, would_remove=[], refused=[], would_free=0, freed=0)


# ---- 5b. the trial: the first real success confirms, a first failure rolls back --------------------------------------------
# ---- 5b0. moved files of a set (align): put back whole --------------------------------------------------------------------
def _missing_old(moves: list) -> str:
    """The first earlier file a move needs to go back that is no longer there ('' when all are)."""
    for m in moves:
        if m.get("old") and not os.path.lexists(m["old"]):
            return str(m["old"])
    return ""


def _put_back(old: str, target: str) -> None:
    """An earlier file returns over the new one (a rename; a copy first when it was kept on another drive)."""
    try:
        os.replace(old, target)
    except OSError:
        tmp = target + ".aligned-back"
        shutil.copy2(old, tmp)
        os.replace(tmp, target)
        os.unlink(old)


def _undo_moves(item: Item, moves: list, set_back: bool = True) -> dict:
    """Put every moved file back: an earlier file returns over the new one; a file the alignment added is removed. Checks
    that every earlier file is still there BEFORE touching anything. Never raises."""
    try:
        gone = _missing_old(moves)
        if gone:
            return _fail("The earlier file %s was removed, so the set cannot go back as a whole." % gone)
        for m in reversed(moves):
            if m.get("old"):
                _put_back(m["old"], m["target"])
            else:
                try:
                    os.unlink(m["target"])
                except FileNotFoundError:
                    pass
        return {"ok": True, "why": "The files are back as they were."}
    except Exception as e:  # noqa: BLE001
        return _fail("The files could not all be put back: %s" % e)


def _rolled_back_line(rb: dict) -> str:
    if not rb:
        return ""
    if rb.get("set"):
        head = "Bringing everything in line did not work (%s)." % (rb.get("why") or "no reason given")
        if rb.get("refused"):
            return "%s Going back did not happen. %s" % (head, str(rb.get("refused")))
        return "%s Everything is back as it was." % head
    if rb.get("pull_tested"):
        return "ComfyUI %s did not draw on this computer. The Pull key now installs the tested version." % rb.get("from")
    head = "The update to %s did not work (%s)." % (rb.get("from"), rb.get("why") or "no reason given")
    if rb.get("refused"):
        return "%s Going back to %s did not happen. %s" % (head, rb.get("to"), str(rb.get("refused")))
    return "%s %s is back in use." % (head, rb.get("to"))


def confirm_trial(item: Item) -> dict:
    """The kind's first real success (for the Render runner: a job that ended with a picture). Clears the trial mark.
    Harmless when no trial is open. Never raises."""
    try:
        d = record(item)
        t = d.get("trial")
        if isinstance(d.get("set_trial"), dict):
            d.pop("set_trial", None)                               # the whole set counts as working after one job
            if not (isinstance(t, dict) and t):
                _save(item, d)
                return {"ok": True, "why": "The Render set is confirmed: it did its first job."}
        if isinstance(t, dict) and t:
            d.pop("trial", None)
            v = t.get("version")
            if v and isinstance(d.get("failed_on_trial"), dict):
                d["failed_on_trial"].pop(v, None)                  # it passed a trial now: no longer marked
            if v:
                d["versions"][v] = dict(d["versions"].get(v) or {}, confirmed_at=item.world.now())
            _save(item, d)
            return {"ok": True, "why": "%s is confirmed: it did its first job." % v}
        return {"ok": True, "why": "No update is on trial."}
    except Exception as e:  # noqa: BLE001
        return _fail("The trial could not be confirmed: %s" % e)


def trial_failed(item: Item, why: str) -> dict:
    """The kind's start limit passed without it coming up, or its first job ended in an error: roll back by itself. Only
    while the trial is open: after confirm_trial() it refuses, a later failure being an ordinary failure. A refused
    rollback (the item is busy, nothing to go back to) is recorded under rolled_back["refused"] and shown on the page, and
    the trial stays open for another try. A trial of a whole set (align(): runner, model files and workflows moved together)
    rolls back the WHOLE set: the runner through rollback(), then every moved file. Never raises."""
    try:
        d = record(item)
        t = d.get("trial") if isinstance(d.get("trial"), dict) else {}
        st = item.state()
        s = d.get("set_trial") if isinstance(d.get("set_trial"), dict) else {}
        runner_open = bool(t) and t.get("version") == st.get("current")
        if not runner_open and not s:
            return _fail("No update is on trial, so nothing is rolled back by itself.")
        why = str(why or "").strip().rstrip(".") or "no reason given"
        bad = t.get("version") if runner_open else ""
        old = str(t.get("from") or st.get("previous") or "") if runner_open else str(st.get("current") or "")
        if runner_open:
            got = rollback(item)
        else:
            busy = item.busy()
            got = _fail("%s. Try again when it is done." % busy.rstrip(".")) if busy else \
                {"ok": True, "current": old, "previous": ""}
            if got["ok"]:
                got = _undo_moves(item, s.get("moves") or [], set_back=True)
        if not got.get("ok") and runner_open and not st.get("previous") and not s \
                and (record(item).get("versions", {}).get(bad) or {}).get("untested"):
            # a first pull took a release the kit has not tested and its first job failed: there is no version to go back to.
            # The release is marked (never taken again by itself) and the Pull key now builds the tested version (a press).
            d = record(item)
            d.pop("trial", None)
            d["versions"][bad] = dict(d["versions"].get(bad) or {}, trial_failed=why)
            d.setdefault("failed_on_trial", {})[bad] = {"why": why, "at": item.world.now()}
            d["rolled_back"] = {"from": bad, "to": "", "why": why, "at": item.world.now(), "pull_tested": True}
            _save(item, d)
            return {"ok": True, "why": _rolled_back_line(d["rolled_back"]), "rolled_back": d["rolled_back"]}
        if not got.get("ok"):
            d = record(item)
            d["rolled_back"] = dict({"from": bad, "to": old, "why": why, "at": item.world.now(), "refused": got.get("why")},
                                    **({"set": True} if s else {}))
            _save(item, d)
            return _fail(str(got.get("why")), rolled_back=d["rolled_back"])
        # (with the runner trial open, rollback() above has already put the moved files back: Go back returns the whole set)
        d = record(item)
        d.pop("trial", None)
        d.pop("set_trial", None)
        d.pop("alignment", None)
        if bad:
            d["versions"][bad] = dict(d["versions"].get(bad) or {}, status="previous", trial_failed=why)
            d.setdefault("failed_on_trial", {})[bad] = {"why": why, "at": item.world.now()}
        d["rolled_back"] = dict({"from": bad, "to": got.get("current") or old, "why": why, "at": item.world.now()},
                                **({"set": True} if s else {}))
        _save(item, d)
        return {"ok": True, "why": _rolled_back_line(d["rolled_back"]), "rolled_back": d["rolled_back"]}
    except Exception as e:  # noqa: BLE001
        return _fail("The roll-back stopped: %s" % e)


def dismiss_rollback(item: Item) -> dict:
    """The person dismisses the roll-back line."""
    try:
        d = record(item)
        d.pop("rolled_back", None)
        _save(item, d)
        return {"ok": True, "why": "Dismissed."}
    except Exception as e:  # noqa: BLE001
        return _fail("Could not dismiss it: %s" % e)


# ---- 5c. a stale build lock -----------------------------------------------------------------------------------------------
def _locks(item: Item) -> list:
    try:
        return sorted(n for n in os.listdir(item.base) if n.endswith(".build.lock") and (item.base / n).is_file())
    except OSError:
        return []


def _lock_state(item: Item, name: str) -> tuple:
    """(dead, old, started, pid) of a lock file."""
    d = _lock_read(item.base / name)
    pid, started = d.get("pid"), d.get("started")
    dead = not (pid and item.world.alive(pid))
    old = (item.world.now() - float(started or 0)) >= LOCK_LIMIT_S
    return dead, old, started, pid


def _stale_lock(item: Item) -> dict:
    """The first lock the page reports as left over (its process is gone, or it is past its limit); {} when none."""
    try:
        for n in _locks(item):
            dead, old, started, pid = _lock_state(item, n)
            if dead or old:
                return {"version": n.removesuffix(".build.lock"), "name": n, "started": started,
                        "clearable": dead and old}
    except Exception:  # noqa: BLE001
        pass
    return {}


def clear_stale_lock(item: Item, version: str = "") -> dict:
    """Remove ONE build lock, only when its process is not running AND it is older than LOCK_LIMIT_S; otherwise refuse
    with the reason. `version` names which (default: the first the page reports). Only a plain `<name>.build.lock` file
    directly inside the versions folder is ever removed. Never raises."""
    try:
        want = str(version or "")
        if want and (os.sep in want or want.startswith(".")):
            return _fail("%s is not a lock this item keeps." % want)
        names = [want + ".build.lock"] if want else [x["name"] for x in [_stale_lock(item)] if x]
        if not names or not (item.base / names[0]).is_file() or (item.base / names[0]).is_symlink():
            return _fail("There is no lock file to clear.")
        n = names[0]
        dead, old, started, pid = _lock_state(item, n)
        if not dead:
            return _fail("A build of %s is still running (process %s), so its lock stays." % (n.removesuffix(".build.lock"), pid))
        if not old:
            return _fail("The lock is not %d hours old yet, so it stays (its process is gone; wait, or let it age)." %
                         (LOCK_LIMIT_S // 3600))
        (item.base / n).unlink()
        return {"ok": True, "why": "The left-over lock of %s is removed." % n.removesuffix(".build.lock")}
    except Exception as e:  # noqa: BLE001
        return _fail("The lock could not be cleared: %s" % e)


# ---- 6. update (what the page's Update key calls) -------------------------------------------------------------------------
def status(item: Item) -> dict:
    """What the page needs: current, previous, target (the newest tested version that is not in use or kept; '' when
    none), running, step, line, last (the last update's result), restart_owed. Never raises."""
    try:
        st = item.state()
        d = record(item)
        prog = d.get("progress") or {}
        running = bool(prog.get("running")) and item.world.alive(prog.get("pid"))
        new = str(_newest(item.rows()).get("version") or "")
        prev = usable_previous(item)
        target = new if new and new not in (st.get("current"), prev) else ""
        raw_prev = str(st.get("previous") or "")
        tried = failed_on_trial(item).get(target) if target else None
        tried_line = ("%s was tried here on %s and did not work (%s). Pressing Update tries it again." % (
            target, _day(tried.get("at")), tried.get("why") or "no reason given")) if tried else ""
        trial = d.get("trial") if isinstance(d.get("trial"), dict) else {}
        if trial and trial.get("version") != st.get("current"):
            trial = {}                                                   # the pointer moved on its own: no trial is open
        set_trial = bool(d.get("set_trial"))
        rb = d.get("rolled_back") if isinstance(d.get("rolled_back"), dict) else {}
        return {"current": st.get("current") or "", "previous": prev, "target": target,
                "failed_previous": ({"version": raw_prev, "line": failed_line(item, raw_prev)}
                                    if raw_prev and not prev else {}),
                "tried_before_line": tried_line,
                "running": running, "step": prog.get("step") if running else "", "line": prog.get("line") if running else "",
                "last": d.get("last_update") or {}, "restart_owed": d.get("restart_owed") or {},
                "trial": trial,
                "trial_line": ("%s is on trial: it counts as working after its first finished job." % trial["version"])
                if trial else ("The new Render set is on trial: it counts as working after its first finished job."
                               if set_trial else ""),
                "set_trial": set_trial,
                "rolled_back": rb, "rolled_back_line": _rolled_back_line(rb),
                "stale_lock": _stale_lock(item), "unproven_line": str(item.unproven() or "")}
    except Exception as e:  # noqa: BLE001
        return {"current": "", "previous": "", "target": "", "running": False, "step": "", "line": "", "last": {},
                "restart_owed": {}, "trial": {}, "trial_line": "", "rolled_back": {}, "rolled_back_line": "",
                "stale_lock": {}, "unproven_line": "", "error": str(e)}


def _progress(item: Item, **kv) -> None:
    try:
        d = record(item)
        d["progress"] = dict(d.get("progress") or {}, **kv)
        _save(item, d)
    except OSError:
        pass


def update(item: Item, target: str = "") -> dict:
    """build_beside, smoke_test, activate for the newest tested version (or `target`), stopping at the first refusal or
    failure. The working version stays current in every failure path. Returns {"ok", "why", "steps": [{"step", "ok",
    "why"}]}. One update at a time. Progress is written to the item's record for the page. Never raises."""
    steps: list = []
    try:
        st = item.state()
        target = str(target or _newest(item.rows()).get("version") or "")
        if not target or target == st.get("current"):
            return {"ok": True, "why": "%s is already on the tested version%s." % (item.label, (" " + target) if target else ""),
                    "steps": steps}
        item.base.mkdir(parents=True, exist_ok=True)
        lf = open(item.base / "update.lock", "a+")                      # noqa: SIM115  held for the whole update
        try:
            try:
                fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return {"ok": False, "why": "An update is already running.", "steps": steps}
            _progress(item, running=True, pid=item.world.pid, started=item.world.now(), step="build",
                      line="Building %s beside the one in use" % target)
            plan = (("build", "Building %s beside the one in use" % target, lambda: build_beside(item, target)),
                    ("smoke test", "Testing %s (it is not in use yet)" % target, lambda: smoke_test(item, target)),
                    ("switch", "Switching to %s" % target, lambda: activate(item, target)))
            result = {"ok": True, "why": "", "steps": steps}
            for name, line, fn in plan:
                _progress(item, step=name, line=line)
                got = fn()
                steps.append({"step": name, "ok": bool(got.get("ok")), "why": str(got.get("why") or "")})
                if not got.get("ok"):
                    result.update(ok=False, why=str(got.get("why") or "The update stopped."))
                    break
            else:
                result["why"] = "%s is now %s; the one before it is kept for Go back." % (item.label, target)
            d = record(item)
            d["last_update"] = {"ok": result["ok"], "why": result["why"], "target": target, "at": item.world.now()}
            d["progress"] = {"running": False, "pid": item.world.pid, "ended": item.world.now()}
            _save(item, d)
            return result
        finally:
            lf.close()
    except Exception as e:  # noqa: BLE001
        _progress(item, running=False)
        return {"ok": False, "why": "The update stopped: %s" % e, "steps": steps}


# ---- the first kind: the Render runner ------------------------------------------------------------------------------------
def render_busy(home) -> str:
    """'' when no render job and no runner pull runs, else one plain sentence."""
    try:
        import crissa_render_page  # noqa: PLC0415
        if crissa_render_page.load(home).get("job"):
            return "A render job is running."
    except Exception:  # noqa: BLE001
        pass
    try:
        if _rr.status(home).get("state") == "pulling":
            return "A runner pull is running."
    except Exception:  # noqa: BLE001
        pass
    return ""


def render_runner(home=None, world: World | None = None, rows: list | None = None, busy: Callable | None = None,
                  unproven: bool = False, workflow_dir=None, extra_rows: Callable | None = None) -> Item:
    """The Render runner (a pulled ComfyUI, one folder per version under <home>/render/runner/). rows = the tested rows
    (default: the kit's tested pins whose set is proven; unproven=True adds the rest, for the foreman's card proof;
    extra_rows() = more rows, the newest release the person chose, each marked untested).

    THE SMOKE TEST PROVES, in order: (1) the folder is whole (python, code/main.py, run-comfy.sh, the models paths file, a
    readable runner.json); (2) the code is the row's pinned commit (git rev-parse in the built folder, and the commit the
    build recorded); (3) its Python environment imports every package the pin lists and torch / torchvision are the
    versions the kit's lock names; (4) run-comfy.sh parses (bash -n), has no unfilled value and names THIS version's
    python. IT DOES NOT PROVE: that ComfyUI starts, that a workflow runs, that the card, the models or the ports work,
    or that a picture comes out. That is the card-window proof, run by hand on a scratch home.

    (5, build 28 B6) EVERY NODE CLASS THE ROW'S SET OF WORKFLOW FILES USES IS DECLARED IN THE BUILT RUNNER'S SOURCE (nodes.py
    and comfy_extras/*.py read with `ast`; nothing of the runner is imported). IT PROVES a node name the workflows ask for
    exists in that version's code, so a renamed or dropped node fails here, off the card. IT DOES NOT PROVE the node's inputs
    still match, that its model files load, that the graph runs or draws, or a name the source builds at run time."""
    h = Path(home or _rr.home())
    w = world or World()
    rows_fn = (lambda: [dict(r) for r in rows]) if rows is not None else \
        (lambda: [dict(p) for p in _rr.pins() if unproven or _rr.is_proven(p)])
    if extra_rows is not None:
        # B7: rows the person's own choice adds (the newest release, not tested by the kit); only ever asked for when it is on
        base_rows = rows_fn
        rows_fn = lambda: base_rows() + [dict(r) for r in extra_rows() or []]       # noqa: E731
    base = h / "render" / "runner"

    def state():
        d = _rr._state(h)
        return {"current": str(d.get("current") or ""), "previous": str(d.get("previous") or "")}

    def build(row):
        got = _rr.pull(h, runner=w.run, p=row, env=w.env, activate=False)
        return {"ok": bool(got.get("ok")), "why": str(got.get("why") or "")}

    def checks(version, row):
        pp = _rr.paths(h, version)
        ce = _rr._clean_env(w.env)
        cmds = _rr.commands(pp["ver"], row) if row.get("python") else {}

        def whole():
            bad = [n for n, f in (("python", pp["py"]), ("code/main.py", pp["code"] / "main.py"), ("run-comfy.sh", pp["script"]),
                                  ("extra_model_paths.yaml", pp["extra"]), ("runner.json", pp["facts"])) if not f.is_file()]
            if not bad:
                try:
                    json.loads(pp["facts"].read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    bad.append("runner.json (unreadable)")
            return (not bad, ("missing: " + ", ".join(bad)) if bad else "every file the runner needs is there")

        def commit():
            want = str(row.get("commit") or "")
            if row.get("unlocked"):
                # B7: a release the kit has no commit for: the commit its build recorded is the one the folder must hold
                try:
                    want = str(json.loads(pp["facts"].read_text(encoding="utf-8")).get("commit") or "")
                except (OSError, ValueError):
                    want = ""
                rc, out = _rr._run(cmds["head"], pp["log"], 60, ce, w.run)
                head = _rr._last(out)
                if not want or rc != 0 or head != want:
                    return False, "the code in the folder is commit %s, the build recorded %s" % (head[:12] or "unknown",
                                                                                              want[:12] or "none")
                return True, "the code is commit %s, the one the build recorded (not tested by the kit)" % want[:12]
            if not want:
                return False, "the tested row names no commit"
            try:
                got = str(json.loads(pp["facts"].read_text(encoding="utf-8")).get("commit") or "")
            except (OSError, ValueError):
                got = ""
            if got != want:
                return False, "the build recorded commit %s, the tested row says %s" % (got[:12] or "none", want[:12])
            rc, out = _rr._run(cmds["head"], pp["log"], 60, ce, w.run)
            head = _rr._last(out)
            return (rc == 0 and head == want), ("the code is commit %s" % want[:12]) if head == want else \
                "the code in the folder is commit %s, not %s" % (head[:12] or "unknown", want[:12])

        def packages():
            rc, out = _rr._run(cmds["check"], pp["log"], 300, ce, w.run)
            try:
                got = json.loads(_rr._last(out))
            except ValueError:
                got = {}
            want = _rr.lock_versions((_rr.ROOT / row["lock"]).read_text(encoding="utf-8")) if row.get("lock") else {}
            bad = [k for k in (row.get("versions") or ("torch", "torchvision")) if want.get(k) and got.get(k) != want[k]]
            if rc != 0:
                return False, _rr._last(out) or "its Python could not import the packages (exit %d)" % rc
            return (not bad), ("%s not as locked" % ", ".join(bad)) if bad else "the packages import and match the lock"

        def script():
            try:
                text = pp["script"].read_text(encoding="utf-8")
            except OSError:
                return False, "run-comfy.sh cannot be read"
            if "@@" in text:
                return False, "run-comfy.sh has an unfilled value"
            if str(pp["py"]) not in text:
                return False, "run-comfy.sh does not name this version's python"
            rc, out = _rr._run(["bash", "-n", pp["script"]], pp["log"], 30, ce, w.run)
            return rc == 0, "run-comfy.sh parses" if rc == 0 else (_rr._last(out) or "run-comfy.sh does not parse")

        def nodes():
            return _rr.workflow_nodes_check(pp["code"], _rr.set_of(row), workflow_dir)
        return [("the folder is whole", whole), ("the code is the pinned commit", commit),
                ("its packages import as locked", packages), ("the runner script reads", script),
                ("the workflows' nodes exist in this runner", nodes)]

    return Item(name="render-runner", label="The Render runner", base=base, rows=rows_fn, state=state, build=build,
                checks=checks, complete=lambda v: bool(v) and _rr._built(_rr.paths(h, v)),
                switch=lambda v: _rr.activate_version(h, v), back=lambda: _rr.go_back(h),
                busy=busy or (lambda: render_busy(h)), restart_unit="", world=w,
                unproven=(lambda: _rr.UNPROVEN_WORDS if (rows is None and not unproven and _rr.newer_unproven()) else ""))


# ---- ONE TESTED SET: bring everything in line (build 28, B6) --------------------------------------------------------------
"""The runner, the workflow files and the engines' model files interlock, so they are updated TOGETHER: the kit's
current_set() (crissa_render_runner: the newest runner pin whose set is proven) names the runner version, the sha256 of
each workflow file and the engine rows tested with it. plan_alignment() lists what differs; align() builds and tests all of
it BESIDE what is in use, switches nothing until every row has passed, then switches every row together and puts the
whole set ON TRIAL as one (the first finished job confirms it; a failed first job puts all of it back; Go back returns all
of it). Only what differs is fetched. An engine the person never installed is never added: alignment keeps what is here in
step. It never starts by itself: the person presses the key (or asks, in the agent's tool)."""
ALIGN_LOCK = "align.lock"
OLD_SUFFIX = ".aligned-old"
NEW_SUFFIX = ".aligned-new"
EARLIER_DIR = "workflows-earlier"      # the earlier workflow files, kept in the item's folder (the kit's own folder gets no litter)


@dataclass
class AlignWorld:
    """What align() reads and does, injected so a test needs no network, no card and no real install."""
    item: Item                                     # the Render runner item (its own World carries disk, clock, env)
    set: Callable = None                           # () -> {"version", "workflows": {file: sha256}, "engines": [row ids], "proven"}
    engine_row: Callable = None                    # (id) -> the tested-pulls row, or None
    models: Callable = None                        # () -> the models folder
    found: Callable = None                         # (row) -> [{"name", "state": ok | missing | size | sha, "path"}]
    found_quick: Callable = None                   # same, never reading a whole file (an unread sha counts as right): the view's poll
    fetch: Callable = None                         # (row, file, part: Path, tick) -> None; raises on any failure
    sha: Callable = None                           # (path) -> sha256
    workflow_dir: Path | None = None               # the workflow files in use
    workflow_source: Path | None = None            # the kit's tested copies
    margin: int = 2_000_000_000                    # the list's disk margin (bytes)


def render_world(home=None, item: Item | None = None, env: dict | None = None) -> AlignWorld:
    """The real wiring: the kit's current set, the tested-pulls rows and the pull loop's own file reader and fetcher."""
    import crissa_render_pull as _rp  # noqa: PLC0415
    h = Path(home or _rr.home())
    item = item or render_runner(h)
    e = dict(item.world.env) if env is None else env

    def fetch(row, f, part, tick):
        _rp._fetch(_rp.file_url(row, f, e), part, int(f["size"]), tick)
    return AlignWorld(item=item, set=lambda: _rr.current_set(h), engine_row=lambda i: _rp.row_for(i, e),
                      models=lambda: _rp.models_dir(h, e), found=lambda row: _rp.found(row, h, e, read=True),
                      found_quick=lambda row: _rp.found(row, h, e, read=False),
                      fetch=fetch, sha=_rp.sha256, workflow_dir=_rr.WORKFLOW_DIR, workflow_source=_rr.WORKFLOW_DIR,
                      margin=_rp.margin_bytes(e))


def _vtuple(v) -> tuple:
    m = re.match(r"^\s*v?(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else ()


def _plain(v) -> str:
    return str(v or "").lstrip("v")


def _gb(n) -> str:
    return "%g" % round(float(n) / 1e9, 1)


def plan_alignment(aw: AlignWorld, quick: bool = False) -> dict:
    """What differs between this computer and the kit's current set, as rows {id, what, have, want, action: nothing | build |
    pull | replace, bytes_to_fetch, need_bytes, words}. A row whose action is "nothing" costs nothing. {"behind", "rows",
    "bytes", "line", "set", "unproven_line"}. quick=True (the page's poll) never reads a whole model file. Reads only; never
    raises."""
    try:
        item = aw.item
        ws = aw.set()
        rows = []
        # the runner
        st = item.state()
        have, want = str(st.get("current") or ""), str(ws.get("version") or "")
        r = {"id": "runner", "what": "Runner", "have": have, "want": want, "action": "nothing", "bytes_to_fetch": 0,
             "need_bytes": 0}
        if not have or not item.complete(have):
            r["words"] = "Runner: not installed, nothing to do."
        elif not want or have == want:
            r["words"] = "Runner %s: already right." % _plain(have)
        elif _vtuple(have) > _vtuple(want):
            r["words"] = "Runner %s: newer than this kit's tested set, left as it is." % _plain(have)
        elif not _row(item, want):
            r["words"] = "Runner %s: this kit does not list it as tested, so it is not built." % _plain(want)
        else:
            row = _row(item, want)
            built = item.complete(want)
            r.update(action="build", bytes_to_fetch=0 if built else int(float(row.get("size_gb") or 0) * 1e9),
                     need_bytes=0 if built else int(float(row.get("need_gb") or row.get("size_gb") or 0) * 1e9))
            r["words"] = "Runner %s to %s (%s GB)." % (_plain(have), _plain(want), _gb(r["bytes_to_fetch"])) \
                if not built else "Runner %s to %s (already built beside)." % (_plain(have), _plain(want))
        rows.append(r)
        # the engines' model files
        for eid in ws.get("engines") or []:
            row = aw.engine_row(eid)
            if not row:
                continue
            label = str(row.get("label") or eid)
            files = {str(f["name"]): f for f in row.get("files") or []}
            got = (aw.found_quick or aw.found)(row) if quick else aw.found(row)
            got = [dict(x, state="ok") if x["state"] == "unread" else x for x in got]
            states = [x["state"] for x in got]
            e = {"id": "engine:" + str(eid), "what": label, "have": "", "want": str(row.get("revision") or "")[:8],
                 "action": "nothing", "bytes_to_fetch": 0, "need_bytes": 0}
            if not got or all(x == "missing" for x in states):
                e["words"] = "%s: not installed, nothing to do." % label
            elif all(x == "ok" for x in states):
                e["words"] = "%s files: already right." % label
            else:
                todo = [x for x in got if x["state"] != "ok"]
                n = sum(int(files[x["name"]]["size"]) for x in todo if x["name"] in files)
                e.update(action="replace" if any(x["state"] in ("size", "sha") for x in todo) else "pull",
                         bytes_to_fetch=n, need_bytes=n)
                e["words"] = "%s: %d file%s to %s (%s GB)." % (label, len(todo), "" if len(todo) == 1 else "s",
                                                                 "replace" if e["action"] == "replace" else "fetch", _gb(n))
            rows.append(e)
        # the workflow files
        wf = ws.get("workflows") or {}
        wdir = Path(aw.workflow_dir or _rr.WORKFLOW_DIR)
        todo = sorted(n for n, h in wf.items() if _rr.workflow_hash(n, wdir) != h)
        rows.append({"id": "workflows", "what": "Workflows", "have": "%d of %d right" % (len(wf) - len(todo), len(wf)),
                     "want": "%d" % len(wf), "action": "replace" if todo else "nothing", "bytes_to_fetch": 0,
                     "need_bytes": 0, "files": todo,
                     "words": ("Workflows: %d to replace." % len(todo)) if todo else "Workflows: already right."})
        behind = any(x["action"] != "nothing" for x in rows)
        return {"ok": True, "behind": behind, "rows": rows, "bytes": sum(x["bytes_to_fetch"] for x in rows),
                "line": " ".join(x["words"] for x in rows), "set": ws, "unproven_line": str(item.unproven() or "")}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "behind": False, "rows": [], "bytes": 0, "line": "", "set": {}, "unproven_line": "",
                "error": "The plan could not be made: %s" % e}


def _dev(p) -> int:
    p = Path(p)
    while not p.exists() and p != p.parent:
        p = p.parent
    return os.stat(p).st_dev


def _disk_refusal(aw: AlignWorld, plan: dict) -> str:
    """'' or one sentence: the kit's disk gate and the whole plan's bytes, counted together per drive, before a byte is asked."""
    item = aw.item
    places = []
    rn = sum(r["need_bytes"] for r in plan["rows"] if r["id"] == "runner")
    mn = sum(r["need_bytes"] for r in plan["rows"] if r["id"].startswith("engine:"))
    if rn:
        places.append((item.base, rn))
    if mn:
        places.append((Path(aw.models()), mn))
    per: dict = {}
    for p, n in places:
        per.setdefault(_dev(p), [p, 0])[1] += n
    for p, n in per.values():
        pct, free = item.world.disk(p)
        if pct >= DISK_LIMIT_PCT:
            return "The disk is at %d%%; bringing everything in line waits until it is under %d%%." % (pct, DISK_LIMIT_PCT)
        if free < n + aw.margin:
            return "Bringing everything in line needs %s GB free; %s GB are free." % (_gb(n + aw.margin), _gb(free))
    return ""


def _stage_failed(row_what: str, why: str) -> dict:
    return _fail("%s failed: %s Nothing was switched." % (row_what, str(why).rstrip(".") + "."), failed=row_what)


def align(aw: AlignWorld) -> dict:
    """Bring everything in line with the kit's current set in one step. Refuses: offline mode, a second alignment (or a
    runner update) running, the item busy, a disk at the gate or short of the WHOLE plan's bytes. Then: BUILD every row beside
    what is in use (the runner built and smoke tested; each model file fetched to a partial and checked; each workflow file
    staged), and only when every row passed SWITCH them all together; any refusal or error before or during the switch puts
    back what moved and leaves everything as it was. After the switch the whole set is ON TRIAL as one (confirm_trial /
    trial_failed); rollback() returns all of it. Returns {"ok", "why", "rows", "steps"}. Never raises."""
    steps: list = []
    item = aw.item
    try:
        if offline(item):
            return _fail("Offline mode is on (CRISSA_OFFLINE), so nothing is fetched or built.", steps=steps)
        _no = outside_refusal(item)
        if _no:
            return _fail(_no, steps=steps)
        item.base.mkdir(parents=True, exist_ok=True)
        la = open(item.base / ALIGN_LOCK, "a+")                       # noqa: SIM115  held for the whole alignment
        lu = open(item.base / "update.lock", "a+")                    # noqa: SIM115  an update and an alignment never overlap
        try:
            try:
                fcntl.flock(la, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return _fail("Bringing everything in line is already running.", steps=steps)
            try:
                fcntl.flock(lu, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return _fail("An update is already running.", steps=steps)
            return _align_locked(aw, steps)
        finally:
            la.close()
            lu.close()
    except Exception as e:  # noqa: BLE001
        _progress(item, running=False)
        return _fail("Bringing everything in line stopped: %s" % e, steps=steps)


def _align_locked(aw: AlignWorld, steps: list) -> dict:
    staged_new: list = []
    try:
        return _align_run(aw, steps, staged_new)
    finally:
        for p in staged_new:                                  # a staged workflow file that was never switched in is removed
            try:
                if str(p).endswith(NEW_SUFFIX) and os.path.lexists(p):
                    os.unlink(p)
            except OSError:
                pass


def _align_run(aw: AlignWorld, steps: list, staged_new: list) -> dict:
    item = aw.item
    plan = plan_alignment(aw)
    if not plan.get("ok"):
        return _fail(plan.get("error") or "The plan could not be made.", steps=steps)
    if not plan["behind"]:
        return {"ok": True, "why": "Everything is already in line.", "rows": plan["rows"], "steps": steps}
    busy = item.busy()
    if busy:
        return _fail("%s. Bringing everything in line waits until it is done." % busy.rstrip("."), rows=plan["rows"], steps=steps)
    refusal = _disk_refusal(aw, plan)
    if refusal:
        return _fail(refusal, rows=plan["rows"], steps=steps)
    ws = plan["set"]
    todo = [r for r in plan["rows"] if r["action"] != "nothing"]
    _progress(item, running=True, pid=item.world.pid, started=item.world.now(), step="build",
              line="Building the new set beside the one in use")
    staged: list = []                       # (kind, payload) in the order they were built
    # ---- build and test every row beside what is in use; nothing is switched in this half
    for r in todo:
        _progress(item, step="build", line="%s" % r["words"])
        if r["id"] == "runner":
            got = build_beside(item, r["want"])
            if got.get("ok"):
                got = smoke_test(item, r["want"])
            steps.append({"step": "runner", "ok": bool(got.get("ok")), "why": str(got.get("why") or "")})
            if not got.get("ok"):
                return _end(item, _stage_failed("Runner %s" % _plain(r["want"]), got.get("why") or "no reason given"), steps, plan)
            staged.append(("runner", r["want"]))
        elif r["id"].startswith("engine:"):
            row = aw.engine_row(r["id"][7:])
            got = _stage_engine(aw, row, r)
            steps.append({"step": r["id"], "ok": got["ok"], "why": got["why"]})
            if not got["ok"]:
                return _end(item, _stage_failed(r["what"], got["why"]), steps, plan)
            staged.append(("files", got["parts"]))
        elif r["id"] == "workflows":
            got = _stage_workflows(aw, ws, r)
            steps.append({"step": "workflows", "ok": got["ok"], "why": got["why"]})
            if not got["ok"]:
                return _end(item, _stage_failed("Workflows", got["why"]), steps, plan)
            staged.append(("files", got["parts"]))
            staged_new.extend(str(p[1]) for p in got["parts"])
    # ---- the switch, all rows together, under the same busy rule as activate()
    _progress(item, step="switch", line="Switching everything together")
    busy = item.busy()
    if busy:
        return _end(item, _fail("%s. It is all built and tested; nothing is switched. Try again when it is done." % busy.rstrip(".")),
                    steps, plan)
    moves: list = []
    try:
        for kind, payload in staged:
            if kind != "files":
                continue
            for target, part, keep in payload:
                target = str(target)
                old = None
                if os.path.lexists(target):
                    if keep:                                  # a file in the kit's own folder: the earlier copy is kept in the item's folder
                        Path(keep).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(target, keep)
                        old = str(keep)
                    else:
                        old = target + OLD_SUFFIX
                        os.replace(target, old)
                moves.append({"target": target, "old": old})
                os.replace(str(part), target)
    except OSError as e:
        _undo_moves(item, moves)
        return _end(item, _fail("The switch did not happen: %s. Everything is as it was." % e), steps, plan)
    runner_from = str(item.state().get("current") or "")
    runner_to = ""
    for kind, payload in staged:
        if kind == "runner":
            got = activate(item, payload)
            steps.append({"step": "switch runner", "ok": bool(got.get("ok")), "why": str(got.get("why") or "")})
            if not got.get("ok"):
                _undo_moves(item, moves)
                return _end(item, _fail("The switch did not happen: %s Everything is as it was." % str(got.get("why")).rstrip(".")
                                        + "."), steps, plan)
            runner_to = payload
    d = record(item)
    d["set_trial"] = {"since": item.world.now(), "moves": moves, "runner_from": runner_from, "runner_to": runner_to}
    d["alignment"] = {"at": item.world.now(), "moves": moves, "runner_from": runner_from, "runner_to": runner_to}
    _save(item, d)
    return _end(item, {"ok": True, "why": "Everything is in line: " + plan["line"] + " It is on trial until the first finished job; "
                       "Go back returns all of it."}, steps, plan)


def _end(item: Item, result: dict, steps: list, plan: dict) -> dict:
    d = record(item)
    d["last_update"] = {"ok": bool(result.get("ok")), "why": str(result.get("why") or ""), "target": "the Render set",
                        "at": item.world.now(), "aligned": True}
    d["progress"] = {"running": False, "pid": item.world.pid, "ended": item.world.now()}
    _save(item, d)
    return dict(result, rows=plan["rows"], steps=steps)


def _stage_engine(aw: AlignWorld, row: dict, r: dict) -> dict:
    """Fetch (or reuse) every file of the row that is not right into models/.partial and check it; nothing is placed."""
    models = Path(aw.models())
    parts = []
    files = {str(f["name"]): f for f in row.get("files") or []}
    states = {x["name"]: x["state"] for x in aw.found(row)}
    for name, f in files.items():
        if states.get(name) == "ok":
            continue
        part = models / ".partial" / str(f.get("subfolder") or "") / str(f["name"])
        part.parent.mkdir(parents=True, exist_ok=True)
        size = int(f["size"])
        try:
            have = part.stat().st_size if part.is_file() else 0
        except OSError:
            have = 0
        if have != size or (f.get("sha256") and aw.sha(part) != f["sha256"]):
            try:
                aw.fetch(row, f, part, lambda n: None)
            except Exception as e:  # noqa: BLE001
                return {"ok": False, "why": "%s could not be fetched (%s)" % (f["name"], e)}
        try:
            got = part.stat().st_size
        except OSError:
            got = -1
        if got != size:
            return {"ok": False, "why": "%s came to %d bytes, not the listed %d" % (f["name"], got, size)}
        if f.get("sha256") and aw.sha(part) != f["sha256"]:
            part.unlink(missing_ok=True)
            return {"ok": False, "why": "%s did not match its listed sha256 (not used)" % f["name"]}
        parts.append((models / str(f.get("subfolder") or "") / str(f["name"]), part, None))
    return {"ok": True, "why": "%d file%s checked" % (len(parts), "" if len(parts) == 1 else "s"), "parts": parts}


def _stage_workflows(aw: AlignWorld, ws: dict, r: dict) -> dict:
    """Copy each differing workflow file from the kit's tested copy to a staging name beside the one in use, after checking
    it is the tested one."""
    src = Path(aw.workflow_source or _rr.WORKFLOW_DIR)
    dst = Path(aw.workflow_dir or _rr.WORKFLOW_DIR)
    parts = []
    for name in r.get("files") or []:
        want = (ws.get("workflows") or {}).get(name)
        try:
            data = (src / name).read_bytes()
        except OSError:
            return {"ok": False, "why": "the kit's copy of %s cannot be read" % name}
        if hashlib.sha256(data).hexdigest() != want:
            return {"ok": False, "why": "the kit's copy of %s is not the tested one" % name}
        new = dst / (name + NEW_SUFFIX)
        new.write_bytes(data)
        parts.append((dst / name, new, aw.item.base / EARLIER_DIR / name))
    return {"ok": True, "why": "%d workflow file%s staged" % (len(parts), "" if len(parts) == 1 else "s"), "parts": parts}
