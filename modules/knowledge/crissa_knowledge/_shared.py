"""The pack's shared pieces, from the copy beside this file (a pack installs a module on its own: config/crissa-packages.json
`vendor`) or from the tree's lib/ (the repo)."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

PACK = Path(__file__).resolve().parents[3]          # modules/knowledge/crissa_knowledge -> the pack


def shared(name: str):
    try:
        return importlib.import_module("." + name, __package__)
    except ImportError:
        lib = str(PACK / "lib")
        if lib not in sys.path:
            sys.path.insert(0, lib)
        return importlib.import_module(name)


def switch(name: str, env=None, default: bool = True) -> bool:
    import os
    e = os.environ if env is None else env
    v = str(e.get(name) if e.get(name) is not None else "").strip().lower()
    if v in ("0", "off", "false", "no"):
        return False
    if v in ("1", "on", "true", "yes"):
        return True
    return default
