#!/usr/bin/env python3
"""Pull one Hugging Face model into this user's hub, the first time it is chosen.

The Control Panel's Krew box starts this when Pull is pressed. On a machine whose
Python does not have huggingface_hub yet, the first press installs that library
(through uv when the env was made by uv, else pip, else the env's own ensurepip)
and then downloads. Before it fetches it names the model's licence, and it stops
when the disk is at the kit's limit (the same 89 % gate the kit's other downloads use). The hub folder and the token are the user's
own (HF_HOME, HUGGINGFACE_HUB_CACHE, HF_TOKEN). The card size is read here too,
and the script says whether the weights fit. It does not start the lane and it
does not restart anything.

  python3 scripts/crissa-krew-model-pull.py --repo Org/Name --status ~/.crissa/krew-model-pull.json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))


def _mod():
    for name in ("crissa_panel_krew_models", "crissa_panel_krew_models"):
        try:
            return __import__(name)
        except ImportError:
            continue
    raise SystemExit("this install has no krew model box module")


def _write(path: Path, /, **kw) -> None:   # positional-only: the done row carries a `path` of its own
    d = {}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.update(kw, at=time.time())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _cache_dir() -> str | None:
    cache = os.environ.get("HUGGINGFACE_HUB_CACHE")
    if cache:
        return cache
    hf = os.environ.get("HF_HOME")
    if hf:
        return str(Path(hf) / "hub")
    return None


DISK_LIMIT_PCT = 89          # lib/crissa_update.py DISK_LIMIT_PCT: a download waits until the disk is under it


def ensure_hub_lib(run=subprocess.run, which=shutil.which, exe: str | None = None, in_venv: bool | None = None):
    """Make huggingface_hub importable for this Python. (True, "") or (False, one plain sentence).
    In a venv: uv first when uv is on the PATH (an env made by `uv venv` has no pip), then pip, then the env's
    own ensurepip and pip again. On a system Python: pip for this user. Nothing is printed."""
    exe = exe or sys.executable
    if in_venv is None:
        in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    pip = [exe, "-m", "pip", "install"] + ([] if in_venv else ["--user"]) + ["huggingface_hub"]
    roads = []
    uv = which("uv") if in_venv else None
    if uv:
        roads.append([[uv, "pip", "install", "--python", exe, "huggingface_hub"]])
    roads.append([pip])
    if in_venv:
        roads.append([[exe, "-m", "ensurepip", "--upgrade"], pip])
    for steps in roads:
        good = True
        for argv in steps:
            try:
                r = run(argv, capture_output=True, text=True, timeout=900)
            except (OSError, subprocess.SubprocessError):
                good = False
                break
            if r.returncode != 0:
                good = False
                break
        if good:
            return True, ""
    return False, ("The Hugging Face library (huggingface_hub) could not be installed into this Python. Install it "
                   "there once, then press Pull again.")


def disk_gate(cache: Path, need_bytes, disk=shutil.disk_usage):
    """(True, "") or (False, why): the disk holding the hub is under the kit's limit and has room for the model."""
    probe = Path(cache)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        u = disk(probe)
    except OSError:
        return True, ""                       # cannot be read: the fetch itself will say
    pct = int(u.used * 100 / max(1, u.total))
    room = max(0, int(u.total * DISK_LIMIT_PCT / 100) - u.used)
    if pct >= DISK_LIMIT_PCT or room <= 0:
        return False, "The disk is at %d%%. A pull waits until it is under %d%%." % (pct, DISK_LIMIT_PCT)
    if need_bytes and int(need_bytes) > room:
        return False, "This model is larger than the room under %d%% on the disk. Nothing was pulled." % DISK_LIMIT_PCT
    return True, ""


def model_facts(repo: str) -> dict:
    """{"license": str, "bytes": int|None} read from the hub's model page, or {} when it cannot be asked."""
    try:
        from huggingface_hub import HfApi  # noqa: PLC0415
        info = HfApi().model_info(repo, files_metadata=True)
    except Exception:  # noqa: BLE001
        return {}
    card = getattr(info, "card_data", None) or getattr(info, "cardData", None) or {}
    lic = card.get("license") if hasattr(card, "get") else getattr(card, "license", "")
    size = sum(int(getattr(f, "size", 0) or 0) for f in (getattr(info, "siblings", None) or []))
    return {"license": str(lic or ""), "bytes": size or None}


def fetch(repo: str, cache) -> str:
    from huggingface_hub import snapshot_download  # noqa: PLC0415
    return snapshot_download(repo, cache_dir=cache)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Pull one model into this user's Hugging Face hub.")
    p.add_argument("--repo", required=True, help="Org/Name on the hub")
    p.add_argument("--status", required=True, help="where the panel reads how the pull is going")
    args = p.parse_args(argv)
    mod = _mod()
    status = Path(args.status)
    if not mod.REPO_OK.match(args.repo):
        _write(status, phase="failed", repo=args.repo, note="a model id looks like Org/Name")
        return 2
    try:
        if not mod.hub_lib_present():
            _write(status, phase="install", repo=args.repo, pid=os.getpid(),
                   note="installing the Hugging Face library for this user")
            ok, why = ensure_hub_lib()
            if not ok:
                _write(status, phase="failed", repo=args.repo, note=why)
                return 1
        facts = model_facts(args.repo)
        cache = _cache_dir() or str(Path.home() / ".cache" / "huggingface" / "hub")
        ok, why = disk_gate(Path(cache), facts.get("bytes"))
        if not ok:
            _write(status, phase="failed", repo=args.repo, note=why)
            return 1
        lic = facts.get("license") or "not stated on its page"
        _write(status, phase="pulling", repo=args.repo, pid=os.getpid(),
               note="downloading into this user's hub. Licence: %s." % lic)
        folder = fetch(args.repo, _cache_dir())
    except Exception as e:  # noqa: BLE001
        _write(status, phase="failed", repo=args.repo, note=str(e)[:300])
        return 1
    mem = mod.card_memory()
    free = mem["free"]
    note = "pulled"
    if free is None:
        note = "pulled. This computer's card memory could not be read, so the box will not call it a fit."
    else:
        weight = mod.weight_bytes(Path(folder))
        if weight is None:
            note = "pulled. The weight size is not in the files yet."
        elif weight > free:
            note = "pulled. The weights need %s GB and the card has %s GB free, so the box leaves it dim." % (
                mod.gb_word(weight / mod.GB), mod.gb_word(free / mod.GB))
        else:
            note = "pulled. The weights fit in the %s GB free on this card." % mod.gb_word(free / mod.GB)
    _write(status, phase="done", repo=args.repo, path=str(folder), note=note)
    print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
