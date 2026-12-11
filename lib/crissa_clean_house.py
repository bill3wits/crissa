"""CLEAN HOUSE (build 28, part B4): what can be given back to the disk, listed plainly, removed only by the person's tick.

survey(roots) lists rows {id, title, path, bytes, kind, in_use, why_kept, removable}:
    old-version   an item's old versions beside the one in use, and the earlier files a brought-in-line set kept for Go back
                  (model files named *.aligned-old, the item's workflows-earlier folder; in use while the set is on trial) (the list comes from crissa_item_update.prune_old's dry run;
                  the one in use and the one kept for Go back are listed too, as kept)
    partial       a pull that was left half done (models/.partial, the brain card pull's .partial / .staging, a runner's .tmp folder, a pack's .incoming-<tag> stage)
    old-pack      packs/<id>/<tag> folders other than the tag the pack's install.json names
    old-release   a release folder of the kit's own update, older than the build that runs
    log           a *.log file in the state home's logs folder older than the log limit (the audit .jsonl is never listed)
    model         every model file in the models folder, shown with its size. NEVER proposed by default, NEVER removed by
                  anything but a tick on that very row (remove(model_ids=...)), and a model the brain / voice / drawn head /
                  render engine configuration names is in_use and cannot be ticked.
remove(roots, ids, model_ids, confirm) RE-SURVEYS and removes only ids that survey returned as removable in the same call;
each through ONE guarded remover. A forged id is ignored. One failure does not stop the rest. No timer exists:
CRISSA_CLEAN_HOUSE_TIMER ships 0 ("nothing is ever cleaned by itself") and nothing here reads it to start anything.

EVERY root is injected (Roots): a test gives temp folders only; this module reads no environment and no fixed path.
THE GUARD (_remove_path) refuses: a path that is not strictly INSIDE one of the allowed roots (real paths compared), a
symlink, a root itself, the install tree or anything that contains it, anything under the state home that is not in the
folders survey lists (settings files such as agent.json, render.json, update.json are never inside them), and a folder
that holds the state home. Pure stdlib.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import crissa_item_update as iu

LOG_DAYS = 30
MODEL_EXT = (".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".gguf", ".onnx", ".sft")


@dataclass
class Roots:
    home: Path                                             # the state home (packs/, logs/); its settings are never touched
    items: list = field(default_factory=list)              # crissa_item_update.Item rows (versions beside each other)
    releases: Path | None = None                           # the kit's own update's releases folder
    running_version: str = ""                              # the build that runs (releases older than it can go)
    models: Path | None = None                             # the models folder
    brains: Path | None = None                             # where the brain card's pull lands (its .partial / .staging leftovers are listed)
    install: Path | None = None                            # the install tree: never touched
    config_texts: Callable = lambda: []                    # () -> [text]: what the brain / voice / head / engine config says
    now: Callable = time.time
    log_days: int = LOG_DAYS


def _real(p) -> str:
    return os.path.realpath(str(p))


def _size(p: Path) -> int:
    try:
        if p.is_symlink():
            return 0
        if p.is_file():
            return p.stat().st_size
    except OSError:
        return 0
    return iu._bytes(p)


def _row(id_, title, path, kind, in_use=False, why="", removable=True, bytes_=None) -> dict:
    p = Path(path)
    return {"id": id_, "title": title, "path": str(p), "bytes": _size(p) if bytes_ is None else bytes_, "kind": kind,
            "in_use": bool(in_use), "why_kept": why, "removable": bool(removable) and not in_use and not why}


def _kept(id_, title, path, kind, why, in_use=True) -> dict:
    return _row(id_, title, path, kind, in_use=in_use, why=why, removable=False)


# ---- the survey -----------------------------------------------------------------------------------------------------------
def _not_tested(path) -> str:
    """' (not tested by the kit)' for a runner version the kit built from a release it has no lock for (its runner.json says so)."""
    try:
        return " (not tested by the kit)" if json.loads((Path(path) / "runner.json").read_text(encoding="utf-8")).get("untested") is True else ""
    except (OSError, ValueError):
        return ""


def _versions(r: Roots) -> list:
    out = []
    for it in r.items:
        st = it.state()
        for key, why in (("current", "In use now."), ("previous", "Kept so Go back works.")):
            v = st.get(key)
            if key == "previous" and v and v != iu.usable_previous(it):
                continue                                                 # its trial failed: not a way back, so prune_old lists it as removable
            if v and (it.base / v).is_dir():
                out.append(_kept("version:%s:%s" % (it.name, v), "%s %s%s" % (it.label, v, _not_tested(it.base / v)), it.base / v, "old-version", why,
                                 in_use=(key == "current")))
        got = iu.prune_old(it)                                           # the dry list: never its own logic here
        for x in got.get("would_remove") or []:
            out.append(_row("version:%s:%s" % (it.name, x["name"]), "%s %s (an older version)%s" % (it.label, x["name"], _not_tested(it.base / x["name"])),
                            it.base / x["name"], "old-version", bytes_=x["bytes"]))
        for x in got.get("refused") or []:
            out.append(_kept("version:%s:%s" % (it.name, x["name"]), "%s %s" % (it.label, x["name"]),
                             it.base / x["name"], "old-version", x["why"], in_use=False))
    return out


def _partials(r: Roots) -> list:
    out = []
    for it in r.items:
        base = it.base
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for n in names:
            p = base / n
            if (n.endswith(".tmp") or n.endswith(".building")) and not p.is_symlink() and p.is_dir() \
                    and not iu._lock_path(it, n.removesuffix(".building").removesuffix(".tmp")).exists():
                out.append(_row("partial:runner:%s" % n, "An unfinished build (%s)" % n, p, "partial"))
    if r.models:
        part = r.models / ".partial"
        if part.is_dir() and not part.is_symlink():
            for root, _d, files in os.walk(part):
                for f in sorted(files):
                    p = Path(root) / f
                    rel = os.path.relpath(p, part)
                    out.append(_row("partial:model:%s" % rel, "A half-pulled model file (%s)" % rel, p, "partial"))
    if r.brains:                                           # the brain card's pull: half-pulled files and a staged folder that never moved in
        for sub in (".partial", ".staging"):
            part = r.brains / sub
            if part.is_dir() and not part.is_symlink():
                for root, _d, files in os.walk(part):
                    for f in sorted(files):
                        p = Path(root) / f
                        rel = os.path.relpath(p, part)
                        out.append(_row("partial:brain:%s/%s" % (sub, rel), "A half-pulled brain file (%s)" % rel, p, "partial"))
    packs = r.home / "packs"
    if packs.is_dir():
        for pk in sorted(os.listdir(packs)):
            for n in sorted(os.listdir(packs / pk)) if (packs / pk).is_dir() else []:
                p = packs / pk / n
                if n.startswith(".incoming-") and p.is_dir() and not p.is_symlink():
                    out.append(_row("partial:pack:%s/%s" % (pk, n), "An unfinished pack download (%s)" % pk, p, "partial"))
    return out


def _aligned(r: Roots) -> list:
    """The EARLIER files an alignment (crissa_item_update.align) kept so Go back returns the whole set: a model file
    renamed `<name>.aligned-old` beside its new one, and the earlier workflow files in the item's `workflows-earlier` folder.
    While the set is on trial they are in use; after that the person may remove them (Go back then says the set cannot go
    back as a whole)."""
    out = []
    for it in r.items:
        trial = bool(iu.record(it).get("set_trial"))
        why = "On trial: kept so a failed first job can put the earlier file back." if trial else ""
        earlier = it.base / iu.EARLIER_DIR
        if earlier.is_dir() and not earlier.is_symlink():
            for f in sorted(os.listdir(earlier)):
                p = earlier / f
                if p.is_file() and not p.is_symlink():
                    out.append(_row("earlier:workflow:%s:%s" % (it.name, f), "An earlier workflow file (%s), kept for Go back" % f,
                                    p, "old-version", in_use=trial, why=why))
    if r.models and r.models.is_dir():
        trial = any(iu.record(it).get("set_trial") for it in r.items)
        for root, dirs, files in os.walk(r.models):
            dirs[:] = [x for x in dirs if x != ".partial"]
            for f in sorted(files):
                p = Path(root) / f
                if f.endswith(iu.OLD_SUFFIX) and not p.is_symlink():
                    rel = os.path.relpath(p, r.models)
                    out.append(_row("earlier:model:%s" % rel, "An earlier model file (%s), kept for Go back" % rel[:-len(iu.OLD_SUFFIX)],
                                    p, "old-version", in_use=trial,
                                    why="On trial: kept so a failed first job can put the earlier file back." if trial else ""))
    return out


def _old_packs(r: Roots) -> list:
    out = []
    packs = r.home / "packs"
    if not packs.is_dir():
        return out
    for pk in sorted(os.listdir(packs)):
        d = packs / pk
        if not d.is_dir() or d.is_symlink():
            continue
        try:
            tag = str(json.loads((d / "install.json").read_text(encoding="utf-8")).get("tag") or "")
        except (OSError, ValueError, AttributeError):
            tag = ""
        for n in sorted(os.listdir(d)):
            p = d / n
            if n.startswith(".") or not p.is_dir():
                continue
            id_ = "pack:%s/%s" % (pk, n)
            if not tag:
                out.append(_kept(id_, "%s %s" % (pk, n), p, "old-pack", "This pack has no install record, so nothing in it is called old.", False))
            elif n == tag:
                out.append(_kept(id_, "%s %s" % (pk, n), p, "old-pack", "In use now."))
            else:
                out.append(_row(id_, "%s %s (an older download)" % (pk, n), p, "old-pack"))
    return out


def _releases(r: Roots) -> list:
    out = []
    if not r.releases or not r.releases.is_dir():
        return out
    run = re.match(r"^\s*(\d+)\.(\d+)\.(\d+)", r.running_version or "")
    for n in sorted(os.listdir(r.releases)):
        p = r.releases / n
        if not p.is_dir() or p.is_symlink():
            continue
        try:
            v = str(json.loads((p / "release.json").read_text(encoding="utf-8")).get("version") or "")
        except (OSError, ValueError, AttributeError):
            v = ""
        m = re.match(r"^\s*(\d+)\.(\d+)\.(\d+)", v)
        id_ = "release:" + n
        if not run or not m:
            out.append(_kept(id_, "Release %s" % (v or n), p, "old-release", "It cannot be told whether this is older than the build in use.", False))
        elif tuple(map(int, m.groups())) < tuple(map(int, run.groups())):
            out.append(_row(id_, "Update file of %s (older than the build in use)" % v, p, "old-release"))
        else:
            out.append(_kept(id_, "Release %s" % v, p, "old-release", "This is the build in use or a newer one.", True))
    return out


def _logs(r: Roots) -> list:
    out = []
    d = r.home / "logs"
    if not d.is_dir() or d.is_symlink():
        return out
    for n in sorted(os.listdir(d)):
        p = d / n
        if p.is_symlink() or not p.is_file() or ".log" not in n or n.endswith(".jsonl"):
            continue
        try:
            age = (r.now() - p.stat().st_mtime) / 86400.0
        except OSError:
            continue
        if age >= r.log_days:
            out.append(_row("log:" + n, "Log %s (%d days old)" % (n, int(age)), p, "log"))
    return out


def _models(r: Roots) -> list:
    out = []
    if not r.models or not r.models.is_dir():
        return out
    try:
        texts = [str(t) for t in (r.config_texts() or [])]
    except Exception:  # noqa: BLE001
        texts = None
    for root, dirs, files in os.walk(r.models):
        dirs[:] = [x for x in dirs if x != ".partial"]
        for f in sorted(files):
            p = Path(root) / f
            if p.is_symlink() or not f.lower().endswith(MODEL_EXT):          # an earlier file (.aligned-old) is its own row, not a model
                continue
            rel = os.path.relpath(p, r.models)
            named = texts is None or any(f in t or Path(f).stem in t or rel in t for t in texts)   # unreadable config = in use
            row = _row("model:" + rel, "Model %s" % rel, p, "model", in_use=named,
                       why="The current brain, voice, drawn head or render engine names it." if named else "")
            row["removable"] = not named
            out.append(row)
    return out


def survey(roots: Roots) -> dict:
    """{"rows": [...], "freeable": bytes of removable rows that are not models, "models": bytes of removable models}. Never raises."""
    rows: list = []
    for fn in (_versions, _partials, _aligned, _old_packs, _releases, _logs, _models):
        try:
            rows.extend(fn(roots))
        except Exception as e:  # noqa: BLE001
            rows.append({"id": "error:%s" % fn.__name__.strip("_"), "title": "A part of the survey stopped (%s)" % e,
                         "path": "", "bytes": 0, "kind": "error", "in_use": False, "why_kept": str(e), "removable": False})
    seen, uniq = set(), []
    for x in rows:
        if x["id"] not in seen:
            seen.add(x["id"])
            uniq.append(x)
    return {"rows": uniq,
            "freeable": sum(x["bytes"] for x in uniq if x["removable"] and x["kind"] != "model"),
            "models": sum(x["bytes"] for x in uniq if x["removable"] and x["kind"] == "model")}


# ---- the guarded remover --------------------------------------------------------------------------------------------------
def _allowed_roots(r: Roots) -> list:
    out = [it.base for it in r.items]
    out += [r.home / "packs", r.home / "logs"]
    if r.releases:
        out.append(r.releases)
    if r.models:
        out.append(r.models)
    if r.brains:
        out.append(r.brains)
    return [_real(x) for x in out if x]


def _remove_path(r: Roots, path) -> tuple:
    """(ok, why). The ONE place anything is deleted."""
    p = Path(path)
    if p.is_symlink():
        return False, "it is a link, so it is left alone"
    real = _real(p)
    if os.path.dirname(real) == real or not os.path.lexists(str(p)):
        return False, "it is not there"
    roots = _allowed_roots(r)
    if real in roots:
        return False, "it is a whole folder the kit keeps"
    if not any(real.startswith(x.rstrip(os.sep) + os.sep) for x in roots):
        return False, "it is outside the folders Clean House may touch"
    home = _real(r.home)
    if home == real or home.startswith(real.rstrip(os.sep) + os.sep):
        return False, "it holds the kit's settings"
    if r.install:
        ins = _real(r.install)
        if real == ins or ins.startswith(real.rstrip(os.sep) + os.sep) or real.startswith(ins.rstrip(os.sep) + os.sep):
            return False, "it is the install"
    try:
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
    except OSError as e:
        return False, "it could not be removed (%s)" % e
    return (not os.path.lexists(str(p))), ""


def remove(roots: Roots, ids, model_ids=(), confirm: bool = False) -> dict:
    """Remove what was asked, only what a fresh survey lists as removable. Models only by `model_ids`. Returns
    {"ok", "freed", "lines": [{"id", "ok", "why"}], "removed": [ids]}. Without confirm nothing is removed. Never raises."""
    try:
        if not confirm:
            return {"ok": False, "freed": 0, "lines": [], "removed": [], "why": "Nothing was removed: it was not confirmed."}
        rows = {x["id"]: x for x in survey(roots)["rows"]}
        want = [(str(i), False) for i in (ids or [])] + [(str(i), True) for i in (model_ids or [])]
        freed, lines, removed = 0, [], []
        busy = ""
        for it in roots.items:
            busy = busy or it.busy()
        for id_, as_model in want:
            row = rows.get(id_)
            if row is None:
                continue                                                # a forged or stale id: ignored
            if (row["kind"] == "model") != as_model:
                lines.append({"id": id_, "ok": False, "why": "A model is removed only by its own tick."})
                continue
            if not row["removable"] or row["in_use"]:
                lines.append({"id": id_, "ok": False, "why": row["why_kept"] or "It is kept."})
                continue
            if busy and row["kind"] in ("old-version", "partial"):
                lines.append({"id": id_, "ok": False, "why": "%s. Try again when it is done." % busy.rstrip(".")})
                continue
            ok, why = _remove_path(roots, row["path"])
            lines.append({"id": id_, "ok": ok, "why": "Removed %s." % row["title"] if ok else "%s: %s." % (row["title"], why)})
            if ok:
                freed += row["bytes"]
                removed.append(id_)
        return {"ok": True, "freed": freed, "lines": lines, "removed": removed}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "freed": 0, "lines": [], "removed": [], "why": "Clean House stopped: %s" % e}


def default_selection(rows) -> list:
    """What a tick-all offers: every removable row that is not a model."""
    return [x["id"] for x in rows if x["removable"] and x["kind"] != "model"]
