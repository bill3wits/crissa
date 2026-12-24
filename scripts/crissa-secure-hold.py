#!/usr/bin/env python3
"""Freeze Double Secure for a test: a timed lock (12 hours at most) that lets a restart bring it back.

    crissa-secure-hold.py set [--hours N]   works only while Double Secure is held right now
    crissa-secure-hold.py status            locked until HH:MM, or not locked
    crissa-secure-hold.py clear             removes the lock

A TEST aid. The service reads the lock only when CRISSA_SECURE_TEST_HOLD=1 is in its environment (shipped 0). The
lock ends at its time, or at the first click that releases the hold. This command never asks for, reads or stores a
password: the hold itself is made at the Wall with the password. Loopback only. Exit 0 = done, 2 = not done.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules" / "presence"))

NOT_HELD = "Double Secure is not held now. Set it at the Wall with your password first, then run this again."


def _port() -> int:
    env = os.environ.get("CRISSA_PORT_PRESENCE", "").strip()
    if env.isdigit():
        return int(env)
    try:
        off = int(os.environ.get("CRISSA_PORT_OFFSET", "0").strip() or "0")
    except ValueError:
        off = 0
    return 8219 + off


def _lamp() -> dict | None:
    """The presence service's own lamp route (GET /v1/visit_lamp, loopback). None when it cannot be reached."""
    try:
        url = "http://127.0.0.1:%d/v1/visit_lamp" % _port()
        with urllib.request.urlopen(url, timeout=5) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _left(until: float) -> str:
    mins = max(0, int((until - time.time()) // 60))
    return "%d h %d min left" % (mins // 60, mins % 60)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="crissa-secure-hold.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("set")
    s.add_argument("--hours", type=float, default=12.0)
    sub.add_parser("status")
    sub.add_parser("clear")
    a = ap.parse_args(argv)
    try:
        from crissa_presence import test_hold as th
    except Exception as e:
        print("Cannot load the presence module (%s)." % type(e).__name__)
        return 2
    if a.cmd == "status":
        rec = th.read()
        if rec is None:
            print("Not locked.")
        else:
            print("Locked until %s (%s)." % (time.strftime("%H:%M", time.localtime(rec["until"])), _left(rec["until"])))
        return 0
    if a.cmd == "clear":
        print("Lock removed." if th.clear() else "There was no lock.")
        return 0
    if not a.hours > 0:
        print("Hours must be more than 0.")
        return 2
    lamp = _lamp()
    if lamp is None:
        print("The presence service did not answer on 127.0.0.1:%d. Is it running?" % _port())
        return 2
    if lamp.get("hold") is not True:
        print(NOT_HELD)
        return 2
    rec = th.write(a.hours)
    print("Locked until %s (%s). A restart brings Double Secure back until then; a click that releases it ends the lock."
          % (time.strftime("%H:%M", time.localtime(rec["until"])), _left(rec["until"])))
    print("It works only if the service runs with CRISSA_SECURE_TEST_HOLD=1. To check: "
          "systemctl --user show-environment, or the unit's drop-ins (this command cannot read the service's own environment).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
