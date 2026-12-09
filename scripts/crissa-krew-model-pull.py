#!/usr/bin/env python3
"""Pull one Hugging Face model into this user's hub, the first time it is chosen.

The Control Panel's Krew box starts this when Pull is pressed. On a machine whose
Python does not have huggingface_hub yet, the first press installs that library
for this user and then downloads. The hub folder and the token are the user's
own (HF_HOME, HUGGINGFACE_HUB_CACHE, HF_TOKEN). The card size is read here too,
and the script says whether the weights fit. It does not start the lane and it
does not restart anything.

  python3 scripts/crissa-krew-model-pull.py --repo Org/Name --status ~/.crissa/krew-model-pull.json
"""
from __future__ import annotations

import argparse
import json
import os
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


def _write(path: Path, **kw) -> None:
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
            # A venv can take the library into itself. A system Python installs it for this user.
            cmd = [sys.executable, "-m", "pip", "install", "huggingface_hub"]
            if sys.prefix == getattr(sys, "base_prefix", sys.prefix):
                cmd.insert(-1, "--user")
            subprocess.check_call(cmd)
        _write(status, phase="pulling", repo=args.repo, pid=os.getpid(), note="downloading into this user's hub")
        from huggingface_hub import snapshot_download  # noqa: PLC0415
        folder = snapshot_download(args.repo, cache_dir=_cache_dir())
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
