#!/usr/bin/env python3
"""FlashHead's weights for the GPU mouth tier (K5, crissa-1d 2026-11-25): every file the Pro route reads, fetched from its
pinned source (config/flashhead-weights.json) or copied from a folder that already holds them, each checked by size and
sha256 before it is put in place. Refuses any file of the fast variant (Model_Lite, VAE_LTX: Open-RAIL-M) by name, and any
file the manifest does not list.

usage:  flashhead-weights.py --dest DIR [--source DIR] [--verify] [--manifest FILE]
  --dest    where the weights live (the kit: <state home>/flashhead/weights)
  --source  a folder that holds the same paths (another install, a mirror): copied, never downloaded
  --verify  check what is in --dest, fetch nothing
Exit 0 = every file in place and checked; 1 = a fetch or a check failed (the reason on stderr); 2 = refused.
A download goes to <dest>/.partial/ first and is moved in only after its sha matches; a file already in place with the right
size and sha is kept. Each file is written under a 7 GB cap (the largest is 6.0 GB).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import resource
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "config" / "flashhead-weights.json"
FILE_CAP = 7 * 1024 ** 3
CHUNK = 4 * 1024 * 1024


def load(path: Path = MANIFEST) -> dict:
    d = json.loads(Path(path).read_text())
    bad = [f["path"] for f in d.get("files", []) if any(r.lower() in f["path"].lower() for r in d.get("refuse", []))]
    if bad:
        raise ValueError("the manifest lists a refused file: %s" % ", ".join(bad))
    return d


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(CHUNK), b""):
            h.update(b)
    return h.hexdigest()


def good(path: Path, row: dict) -> bool:
    try:
        return path.stat().st_size == int(row["size"]) and sha256(path) == row["sha256"]
    except OSError:
        return False


def _one_question(url: str, what: str) -> str:
    """Build 31: the one outbound question (lib/crissa_egress.refusal): "" = go, else the plain sentence. Opens nothing."""
    import pathlib as _pl  # noqa: PLC0415
    _lib = str(_pl.Path(__file__).resolve().parent.parent / "lib")
    if _lib not in sys.path:
        sys.path.insert(0, _lib)
    import crissa_egress  # noqa: PLC0415
    return crissa_egress.refusal(url, what)


def fetch(url: str, to: Path, opener=urllib.request.urlopen) -> None:
    _no = _one_question(url, "the drawn head's model files")      # build 31: asked before the first byte
    if _no:
        raise PermissionError(_no)
    to.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "crissa-flashhead-weights/1"})
    with opener(req, timeout=60) as r, open(to, "wb") as f:
        shutil.copyfileobj(r, f, CHUNK)


def place(dest: Path, d: dict, source: Path | None = None, verify: bool = False, opener=urllib.request.urlopen,
          say=print) -> list[str]:
    """Every file in place and checked; returns the problems in plain words ([] = all good)."""
    problems = []
    for row in d["files"]:
        target = dest / row["path"]
        if good(target, row):
            say("ok      %s" % row["path"])
            continue
        if verify:
            problems.append("%s is missing or not as pinned" % row["path"])
            continue
        tmp = dest / ".partial" / row["path"]
        try:
            if source is not None:
                src = Path(source) / row["path"]
                if not src.is_file():
                    src = Path(source) / Path(row["path"]).name
                tmp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, tmp)
                how = "copied from %s" % src
            else:
                fetch(row["url"], tmp, opener=opener)
                how = "fetched"
        except (OSError, ValueError) as e:
            problems.append("%s could not be %s: %s" % (row["path"], "copied" if source is not None else "fetched", e))
            continue
        if not good(tmp, row):
            problems.append("%s did not match its pinned size and sha256 (not used)" % row["path"])
            tmp.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, target)
        say("placed  %s (%s)" % (row["path"], how))
    shutil.rmtree(dest / ".partial", ignore_errors=True)
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="FlashHead's weights, pinned and checked")
    ap.add_argument("--dest", required=True)
    ap.add_argument("--source", default="")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--manifest", default=str(MANIFEST))
    a = ap.parse_args(argv)
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_CAP, FILE_CAP))
    except (ValueError, OSError):
        pass
    try:
        d = load(Path(a.manifest))
    except (OSError, ValueError) as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    problems = place(Path(a.dest), d, Path(a.source) if a.source else None, a.verify)
    if problems:
        print("FAILED: " + "; ".join(problems), file=sys.stderr)
        return 1
    print("all %d files in place and checked in %s" % (len(d["files"]), a.dest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
