"""The Qt glass as the desk Wall, as the kit sees it (2026-12-04, HOUSE_WALL_QT_TILE_MODE=1).

The glass writes <state home>/qt-wall.json {pid, tile_mode} while it runs. The player's own paths (Face only, Agent only,
Open the Wall, her face window, the dock icon) ask active() and, when the glass is the Wall, send it a signal instead of
opening the Tk Wall or a second window of her: SIGUSR1 = the fullscreen Wall, SIGUSR2 = her render as one small window.
ONE PICTURE OF HER AT A TIME. With tile mode off the record says so and active() is False: nothing here acts.
"""
from __future__ import annotations

import json
import os
import signal
from pathlib import Path

NAME = "qt-wall.json"
CMDS = {"home": signal.SIGUSR1, "tile": signal.SIGUSR2}


def _home(home=None) -> Path:
    if home is not None:
        return Path(home)
    import crissa_home
    return Path(crissa_home.HOME)


def record_path(home=None) -> Path:
    return _home(home) / NAME


def register(tile_mode: bool, home=None, pid=None) -> None:
    p = record_path(home)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"pid": int(pid or os.getpid()), "tile_mode": bool(tile_mode)}), encoding="utf-8")
    tmp.replace(p)


def unregister(home=None) -> None:
    try:
        record_path(home).unlink()
    except OSError:
        pass


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def active(home=None, alive=None) -> dict:
    """The record when the glass runs with tile mode on, else {}."""
    try:
        rec = json.loads(record_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(rec, dict) or not rec.get("tile_mode"):
        return {}
    if not (alive or _pid_alive)(rec.get("pid")):
        return {}
    return rec


def running(home=None, alive=None) -> dict:
    """The record when the Qt glass runs at all (tile mode or not): it IS the Wall, so no other picture of her is
    offered (build 25, one picture at a time). {} when it is not running."""
    try:
        rec = json.loads(record_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(rec, dict) or not (alive or _pid_alive)(rec.get("pid")):
        return {}
    return rec


def send(cmd: str, home=None, kill=None) -> bool:
    rec = active(home)
    if not rec or cmd not in CMDS:
        return False
    try:
        (kill or os.kill)(int(rec["pid"]), CMDS[cmd])
        return True
    except OSError:
        return False
