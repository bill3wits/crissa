"""What the idle pre-fill builds, and about WHICH face point (build 29, part X, 2026-12-13). Kept OUT of wall_ascii_disk.py on
purpose: that file is part of the pictures' code print (code_print), so every edit of it starts a whole new store; these rules
only choose what the pre-fill draws and never change a picture, so they may change without one.

1. THE WORN LIBRARY'S CLIPS (worn_library_rows): the pack's inventories never list a clip of the library the Wall wears
   (HOUSE_POSE_DIR, e.g. libraries/crissa-desk-v2), so its first plays were drawn fresh. Kill
   HOUSE_WALL_ASCII_PREFILL_WORN_LIBRARY=0.
2. THE FACE POINT (glass_point): a picture's key holds the frame about a face point. The Tk glass draws each clip about its own
   head track's point (X-Face-Point); the QT GLASS draws every clip about the kiosk point (wall_qt_glass.picture_frame passes
   none: KIOSK_FACE (0.4995, 0.322)). A pre-fill that drew about the clip's point was keyed to a frame the Qt glass never asks
   for: every entry missed ("key: face point (0.4995, 0.322), built (0.5022, 0.4903)", 65 times after the first lay, no disk hit
   for any clip). The pre-fill now draws about the point its glass uses. Override HOUSE_WALL_ASCII_PREFILL_POINT=clip|kiosk.
3. THE FRAME SOURCE'S ENVIRONMENT (source_env): the pre-fill's own frame source (house-conductor.py --clip-frames) used to run
   in the WALL's environment, which lacks what the launcher gives the PLAYER for the library worn (HOUSE_FRAME_FROM_LIBRARY
   for a library of a non-native size). So his 1280x720 clips were decoded at 736x400 (jpeg 40 KB against the feed's 85-110 KB)
   and no key ever matched (proof 12-13: 0 of 258 names equal; with the switch 258 of 258, jpeg bytes equal). The source now gets
   lib/crissa_avatar.player_env(HOUSE_POSE_DIR), a variable already set winning. Kill HOUSE_WALL_ASCII_PREFILL_PLAYER_ENV=0.
Standard library only; never raises."""
from __future__ import annotations

import json
import os
from pathlib import Path


def worn_library_on(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_WALL_ASCII_PREFILL_WORN_LIBRARY", "1")).strip().lower() not in ("0", "false", "off", "no")


def worn_library_rows(env=None) -> dict:
    """{clip key: inventory row} of the library this Wall wears (HOUSE_POSE_DIR/inventory.json); {} when off, unnamed or unreadable."""
    env = os.environ if env is None else env
    if not worn_library_on(env):
        return {}
    d = str(env.get("HOUSE_POSE_DIR") or "").strip()
    if not d:
        return {}
    try:
        got = json.loads((Path(d) / "inventory.json").read_text(encoding="utf-8")).get("clips") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    return {k: v for k, v in got.items() if isinstance(v, dict)}


def glass_point(env=None) -> str:
    """'kiosk' = draw every clip about the kiosk point (the Qt glass); 'clip' = about the clip's own head-track point (the Tk glass)."""
    env = os.environ if env is None else env
    raw = str(env.get("HOUSE_WALL_ASCII_PREFILL_POINT", "")).strip().lower()
    if raw in ("clip", "kiosk"):
        return raw
    try:
        import wall_backend
        return "kiosk" if wall_backend.qt_glass_wanted(env) else "clip"
    except Exception:  # noqa: BLE001
        return "clip"


def source_env(env=None) -> dict:
    """The environment for the pre-fill's own frame source: `env` plus what the launcher gives the player for HOUSE_POSE_DIR."""
    env = dict(os.environ if env is None else env)
    if str(env.get("HOUSE_WALL_ASCII_PREFILL_PLAYER_ENV", "1")).strip().lower() in ("0", "false", "off", "no"):
        return env
    d = str(env.get("HOUSE_POSE_DIR") or "").strip()
    if not d:
        return env
    try:
        import crissa_avatar
        for k, v in (crissa_avatar.player_env(d, env) or {}).items():
            env.setdefault(k, str(v))
    except Exception:  # noqa: BLE001
        pass
    return env
