#!/usr/bin/env python3
"""Pull a Render engine's files from the tested list (config/tested-pulls.json), or check them (build 26; the code is
lib/crissa_render_pull.py, the page's Pull key runs the same pull).

usage:  render-pull.py --engine ID [--models DIR] [--home DIR] [--accept-licence] [--hub URL] [--verify]
  --engine          the engine id on the tested list (qwen-image-2512)
  --models          the models folder (default: the setting's, <home>/render/render.json, else <home>/render/models)
  --home            the state home (pull.json, sha-cache.json); default the kit's
  --accept-licence  the licence tick: without it nothing is asked of the hub
  --hub             another hub address (a mirror; tests: a loopback server)
  --verify          check the files in place (name + size + sha256), fetch nothing
Exit 0 = every file in place and checked; 1 = a fetch or a check failed (Pull again resumes); 2 = refused (no tick, no
disk room, a read-only folder, an engine not on the list). The file-size limit is the list's largest file + 64 MB: no
fixed per-file cap, and a file is never written past its listed size.
"""
from __future__ import annotations

import argparse
import os
import resource
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_render_pull as rpl  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="A Render engine's files, pinned and checked")
    ap.add_argument("--engine", required=True)
    ap.add_argument("--models", default="")
    ap.add_argument("--home", default="")
    ap.add_argument("--accept-licence", action="store_true")
    ap.add_argument("--hub", default="")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--list", default="")
    a = ap.parse_args(argv)
    env = dict(os.environ, CRISSA_RENDER_PULL="1")
    if a.models:
        env["CRISSA_RENDER_MODELS"] = a.models
    if a.hub:
        env["CRISSA_RENDER_PULL_HUB"] = a.hub
    if a.list:
        env["CRISSA_RENDER_PULL_LIST"] = a.list
    h = Path(a.home) if a.home else None
    row = rpl.row_for(a.engine, env)
    if row is None:
        print("refused: %s is not on the tested list" % a.engine, file=sys.stderr)
        return 2
    if a.verify:
        bad = [x for x in rpl.found(row, h, env, read=True) if x["state"] != "ok"]
        for x in bad:
            print("%-8s %s" % (x["state"], x["path"]), file=sys.stderr)
        if bad:
            return 1
        print("all %d files in place and checked in %s" % (len(row["files"]), rpl.models_dir(h, env)))
        return 0
    cap = max(int(f["size"]) for f in row["files"]) + 64 * 1024 * 1024
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (cap, cap))
    except (ValueError, OSError):
        pass
    try:
        problems = rpl.pull(row, h, env, ticked=a.accept_licence, say=lambda s: print(s, flush=True))
    except rpl.Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    if problems:
        print("FAILED: " + "; ".join(problems), file=sys.stderr)
        return 1
    print("all %d files in place and checked in %s" % (len(row["files"]), rpl.models_dir(h, env)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
