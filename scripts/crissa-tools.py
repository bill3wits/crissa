#!/usr/bin/env python3
"""The tools pack's install, the same shape as the kit's knowledge lane.

    python3 scripts/crissa-tools.py --install [--home DIR]
    python3 scripts/crissa-tools.py --plan [--home DIR]

--install inserts the index schema (memory/index.db) and writes <home>/tools/install.json.
--plan prints what a later serve would cover: the index, the kit's knowledge lane, and CUA.
Neither command starts a process. CUA is not started: it has no install record yet.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    path = ROOT / "modules" / "tools" / "load.py"
    spec = importlib.util.spec_from_file_location("crissa_tools_load", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _home(arg: str | None) -> Path:
    if arg:
        return Path(arg).expanduser()
    env = os.environ.get("CRISSA_HOME")
    if env:
        return Path(env).expanduser()
    sys.path.insert(0, str(ROOT / "lib"))
    import crissa_home  # noqa: E402
    return Path(crissa_home.HOME)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--install", action="store_true", help="insert the index schema and write the install record")
    ap.add_argument("--plan", action="store_true", help="print the serve list; start nothing")
    ap.add_argument("--home", default=None, help="the state home (default: CRISSA_HOME, else the kit's)")
    a = ap.parse_args(argv)
    if not a.install and not a.plan:
        ap.error("name --install or --plan")
    mod = _load()
    home = _home(a.home)
    out = mod.ensure(home) if a.install else mod.routine(home)
    print(json.dumps(out, indent=1))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
