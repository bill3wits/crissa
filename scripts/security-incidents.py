#!/usr/bin/env python3
"""Print the security file (incidents.jsonl in the security folder of the state home) as a plain table (build 31, S84).

    python3 scripts/security-incidents.py            incidents only, newest last
    python3 scripts/security-incidents.py --all      every row: names, denials and incidents
    python3 scripts/security-incidents.py --home D   another state home

A row marked "would" was written while the flow was in report mode: it says what would have happened, nothing was shown.
Read-only: this script never writes or clears anything.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _home(arg):
    if arg:
        return Path(arg).expanduser()
    env = os.environ.get("CRISSA_HOME")
    if env:
        return Path(env).expanduser()
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
        import crissa_home
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def _rows(h):
    """Every row of every file: the closed files (incidents-<first>-<last>.jsonl, by first time) then the current one."""
    d = Path(h) / "security"
    files = sorted(d.glob("incidents-*.jsonl")) + [d / "incidents.jsonl"]
    out = []
    for p in files:
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                out.append(r)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Print the security file as a table.")
    ap.add_argument("--home")
    ap.add_argument("--all", action="store_true", help="every row, not only incidents")
    a = ap.parse_args(argv)
    rows = _rows(_home(a.home))
    if not a.all:
        rows = [r for r in rows if r.get("kind") == "incident"]
    if not rows:
        print("no incidents recorded" if not a.all else "nothing recorded")
        return 0
    for r in rows:
        kind = str(r.get("kind") or "?")
        who = "%s (%s)" % (r.get("name") or "unnamed visitor", r.get("stranger_id") or "?")
        head = "%s  %-8s %s" % (r.get("ts") or "?", kind, who)
        if kind == "name":
            print(head)
            continue
        if kind == "skipped":
            print("%s  not counted: %s (scope %s)" % (head, r.get("why"), r.get("scope")))
            for t in r.get("tools") or []:
                print("    tool %-18s at %s" % (t.get("name"), t.get("ts")))
            continue
        flags = " would (report mode)" if r.get("would") else ""
        print("%s  attempt %s  scope %s  session %s%s" % (head, r.get("count"), r.get("scope"), r.get("session"), flags))
        for t in r.get("tools") or []:
            print("    tool %-18s at %s" % (t.get("name"), t.get("ts")))
        for q in r.get("asked") or []:
            print("    asked: %s" % q)
        if r.get("asked_withheld"):
            print("    asked: (no words kept: %s)" % r.get("asked_withheld"))
        if r.get("folder"):
            print("    folder: %s" % r["folder"])
        if r.get("plate"):
            print("    plate: %s" % r["plate"])
    print("\n%d row(s)" % len(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
