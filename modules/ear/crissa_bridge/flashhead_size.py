"""THE DRAWN SQUARE FOLLOWS HER WINDOW (the User 2026-11-28: "make the square follow the window size"; a smaller square
draws faster). Her drawn head (FlashHead) is one fixed square (448 px today) scaled into her film whatever size her tile
is on the glass: 1582 x 890 beside a page, 409 x 230 in her corner. This picks the square for a line from her tile's
height on the glass at the line's START (the spawn of her speaker), never inside a line:

    tile_h(home)        her tile's height in glass px now: the desk Wall's published anchor `ft_box` (written only with
                        this switch on, lib/house_wall_ascii_render.py), None when unknown or older than STALE_S
    tier_for(h, table)  the first row whose min_tile_h the height reaches: DEFAULT_TIERS, or <home>/flashhead-size.json
                        {"tiers": [{"min_tile_h": 640, "size": 448}, ...]} (sizes multiples of 32, 256..512)
    speak_env(base)     the environment for her speaker with HOUSE_FLASHHEAD_WANT_SIZE=<size>, or None (off / unknown:
                        the speaker is spawned exactly as today)

The drawing service ignores the size today: house-speak would carry it as a `size` field on a line's first /line/feed (and
/line/join); the service would need both squares warm to honour it (notes for its owner in the share's RESULT page of
2026-11-28). Switch: CRISSA_FLASHHEAD_SIZE_TIERS=1 (the Wall and the bridge read the same name); unset / 0 = today.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

ON_ENV = "CRISSA_FLASHHEAD_SIZE_TIERS"
WANT_ENV = "HOUSE_FLASHHEAD_WANT_SIZE"
ANCHORS_FILE = "house-wall-ascii.anchors.json"
TABLE_FILE = "flashhead-size.json"
STALE_S = 10.0
# Her tile's height on the glass -> the square. On his 3440 x 1440 glass: beside a page 890 (448), capped beside a page
# at 2x her corner 460 (384), the opened pop 570 (384), her corner 230 (320). The heights are a first guess to be timed
# and looked at on the card (the 320 square's look is not measured).
DEFAULT_TIERS = ({"min_tile_h": 640, "size": 448}, {"min_tile_h": 420, "size": 384}, {"min_tile_h": 0, "size": 320})


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ON_ENV, "0")).strip().lower() in ("1", "true", "yes", "on")


def _ok_size(v) -> int | None:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if 256 <= n <= 512 and n % 32 == 0 else None


def table(home: Path | None = None) -> list[dict]:
    """The tiers, highest first: <home>/flashhead-size.json when it is whole and valid, else DEFAULT_TIERS."""
    rows = None
    if home is not None:
        try:
            d = json.loads((Path(home) / TABLE_FILE).read_text(encoding="utf-8"))
            rows = d.get("tiers") if isinstance(d, dict) else None
        except (OSError, ValueError):
            rows = None
    out = []
    for r in rows if isinstance(rows, list) else []:
        try:
            h = float((r or {}).get("min_tile_h"))
        except (TypeError, ValueError, AttributeError):
            out = []
            break
        s = _ok_size((r or {}).get("size"))
        if s is None or h < 0:
            out = []
            break
        out.append({"min_tile_h": h, "size": s})
    if not out:
        out = [dict(r) for r in DEFAULT_TIERS]
    out.sort(key=lambda r: -r["min_tile_h"])
    if out[-1]["min_tile_h"] > 0:                     # every height gets a square: the smallest row reaches 0
        out[-1] = dict(out[-1], min_tile_h=0.0)
    return out


def tier_for(tile_h: float | None, rows: list[dict] | None = None) -> int | None:
    """The square for a tile `tile_h` px tall, or None when the height is unknown."""
    if tile_h is None:
        return None
    try:
        h = float(tile_h)
    except (TypeError, ValueError):
        return None
    if h <= 0:
        return None
    for r in rows or table(None):
        if h >= float(r["min_tile_h"]):
            return int(r["size"])
    return None


def tile_h(home: Path, now: float | None = None) -> float | None:
    """Her tile's height on the glass from the desk Wall's anchor `ft_box` [x, y, w, h]; None when the Wall has not
    written it (the switch off on the Wall, no Wall) or the file is older than STALE_S."""
    p = Path(home) / ANCHORS_FILE
    try:
        if (time.time() if now is None else float(now)) - p.stat().st_mtime > STALE_S:
            return None
        b = (json.loads(p.read_text(encoding="utf-8")) or {}).get("ft_box")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(b, (list, tuple)) or len(b) < 4:
        return None
    try:
        h = float(b[3])
    except (TypeError, ValueError):
        return None
    return h if h > 0 else None


def want_size(home: Path, env=None, now: float | None = None) -> int | None:
    """The square for a line starting now, or None (off, or her tile's size unknown)."""
    if not on(env):
        return None
    return tier_for(tile_h(home, now), table(home))


def speak_env(home: Path, base=None, now: float | None = None) -> dict | None:
    """Her speaker's environment carrying the wanted square, or None (spawn as today)."""
    b = os.environ if base is None else base
    s = want_size(home, b, now)
    if s is None:
        return None
    return dict(b, **{WANT_ENV: str(s)})
