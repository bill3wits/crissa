"""THE KREW BUTTON (2026-12-05, his words: "can we make Krew button start plugin if present?").

With the Krew pack installed, the menu's Krew key (the Qt glass and the browser Wall: one action, /v1/menu
{"action": "krew_open"}) starts the pack's board and opens it; a second press opens it without starting it twice.
With the pack absent the key is not offered at all.

What "start" is, and is not (his kept ruling 11-28: the Krew's own brain is never started beside her; the twins of
her camera and recognizer are never started, they contend with her camera and port 8096):
  - STARTED: the board only, the unit the pack's panel manifest names as its dashboard (krew-dashboard.service: the
    pack's own board page on 127.0.0.1:9129). It needs no brain and no other unit.
  - NEVER STARTED by this key: krew-engine@* (the Krew's own brains), rail-camera, audio8-asr (the twins), and the
    pack's gateways (any unit with "gateway" in its name: the crew's turns run there, on a brain). REFUSED is a hard list: a
    manifest that names one of them as its dashboard is refused with one line.

Switch: CRISSA_KREW_BUTTON=1 (default off = the Krew key exactly as build 25 / 26 had it).
"""
from __future__ import annotations

import fnmatch
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request

ACTION = "krew_open"
REFUSED = ("krew-engine@*", "rail-camera*", "audio8-asr*", "*gateway*")   # no framework name in a kit file (house words)
WAIT_S = 20.0
_LOCK = threading.Lock()


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_KREW_BUTTON", "")).strip().lower() in ("1", "true", "yes", "on")


def refused(unit: str) -> bool:
    u = str(unit or "").strip()
    return any(fnmatch.fnmatch(u, p) for p in REFUSED)


def board(tiles=None) -> dict:
    """{"unit", "url"} of the pack's board from its panel manifest tiles; {} = no board (the pack is not installed,
    or it names no dashboard). `tiles` for tests; else the kit's add-on reader."""
    if tiles is None:
        try:
            import crissa_panel_addons as addons
            import crissa_panel_conf as conf
            tiles = addons.view(conf.load(), []).get("tiles") or []
        except Exception:  # noqa: BLE001  no add-on reader = no board
            tiles = []
    for t in tiles or []:
        if not isinstance(t, dict):
            continue
        unit = str(t.get("unit") or "")
        href = str(t.get("href") or "")
        if unit.endswith("dashboard.service") and href.startswith(("http://", "https://")):
            return {"unit": unit, "url": href}
    return {}


def answers(url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:     # noqa: S310  a local page from the manifest
            return int(getattr(r, "status", 200)) < 500
    except urllib.error.HTTPError as e:
        return int(e.code) < 500
    except Exception:  # noqa: BLE001
        return False


def _start(unit: str) -> tuple[bool, str]:
    try:
        p = subprocess.run(["systemctl", "--user", "--no-ask-password", "start", unit],
                           capture_output=True, text=True, timeout=30)
    except Exception as e:  # noqa: BLE001
        return False, "%s: %s" % (type(e).__name__, e)
    return p.returncode == 0, (p.stderr or p.stdout or "").strip()[:200]


def press(*, tiles=None, probe=answers, start=_start, sleep=time.sleep, wait_s: float = WAIT_S) -> dict:
    """One press: open the board, starting it first only when its page does not answer. Never two starts at once."""
    b = board(tiles)
    if not b:
        return {"ok": False, "error": "Krew is not installed here."}
    url, unit = b["url"], b["unit"]
    if probe(url):
        return {"ok": True, "url": url, "started": False, "note": "Krew's board is open."}
    if refused(unit):
        return {"ok": False, "error": "Krew names %s as its board; this key never starts that." % unit}
    if not _LOCK.acquire(blocking=False):
        return {"ok": False, "busy": True, "error": "Krew's board is starting. Press again in a moment."}
    try:
        if probe(url):
            return {"ok": True, "url": url, "started": False, "note": "Krew's board is open."}
        ok, why = start(unit)
        if not ok:
            return {"ok": False, "error": "Krew's board did not start: %s" % (why or "no reason given")}
        end = time.monotonic() + float(wait_s)
        while time.monotonic() < end:
            if probe(url):
                return {"ok": True, "url": url, "started": True, "note": "Krew's board started."}
            sleep(0.5)
        return {"ok": False, "error": "Krew's board started but its page did not answer in %d s." % int(wait_s)}
    finally:
        _LOCK.release()
