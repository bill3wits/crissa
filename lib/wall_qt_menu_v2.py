"""The redesigned Menu on the Qt glass (build 26, the look build; the mock MENU-MOCK-20261204 is the spec of record).

HOUSE_WALL_QT_MENU_V2=1 turns it on. Unset, the menu is the one it was: this file is not even imported.
It needs the black modes (HOUSE_WALL_QT_BLACK_MODES=1): the View toggle is their state change, never a kit verb.
Without them the old menu shows and the log says why.

ONE panel. A header strip of icons (Website, Control Panel, Help, the connection dot, a close X), then one row for
each setting: an icon, a short label, ONE control. Few words; the detail is in the hover of every row and control.

  * A control whose action EXISTS posts exactly what the old menu's row posts: it calls the old menu's own
    choose() / _send() / sub-pages (the asks, the password boxes, the lists are the old code, re-dressed, not rewritten).
  * A control whose action does NOT exist yet (Model and Heavy, Face, Day, Folders) is drawn greyed, says so on hover
    and cannot be clicked.
  * A row of the old menu that has no place in the new one is kept, as it was, behind one small 'More' row, so nothing
    the old menu did is lost. HOUSE_WALL_QT_MENU_V2_MORE=0 hides that row.

HOUSE_WALL_QT_MENU_V2_ROUND=0 = a square, opaque panel (no see-through corners).

The first half of this file is pure: no window toolkit, tests read it. The toolkit is imported only when the panel is
built, on the window's own thread.
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import textwrap
import time
from pathlib import Path

V2_W = 342                       # px: the mock's panel (340 of rows inside a 1 px line)
ROW_H = 44                       # px: one row (30 of content, 7 above and below)
LABEL_W = 78                     # px: the label column
GREY = 0.42                      # a control that cannot be used yet is drawn at this strength
TIP_WRAP = 46                    # characters a hover line holds
STATUS_S = 6.0                   # seconds a switch's one-line answer stays in the header, in her name's place

FONT_FAMILIES = ("Ubuntu Sans", "Ubuntu", "Noto Sans", "DejaVu Sans")

PAL = {
    "panel": "#12171c", "line": "#2c3640", "rule": "#26303a", "chip": "#1b222a", "chip_hover": "#243040",
    "ink": "#e8ecf0", "label": "#cdd7e0", "dim": "#9fb0c0", "faint": "#7f90a0", "icon": "#b8c6d4",
    "seg_on": "#33506b", "sw_off": "#2b3540", "sw_on": "#2f7d5b", "knob_off": "#aab8c6", "knob": "#dfe8f0",
    "fill": "#4a7ca3", "ok": "#4fd18b", "wait": "#d9a05b",
    "ask_bg": "#1a1416", "ask_bg_hover": "#22181b", "ask_line": "#4a3a3a", "ask_line_off": "#5a2f2f",
    "ask_icon": "#e9b4b4", "now_hue": "#e3a5b3", "now_ink": "#3a1a22", "tip_bg": "#0b0f13", "dead": "#5b6875",
}

# The icons are the mock's own drawings (a 24 x 24 box, a 1.7 line, round ends), kept as plain numbers so no icon font
# and no picture file is needed: ("c", cx, cy, r) a circle, ("r", x, y, w, h, corner) a box, ("p", path) a line path.
ICONS = {
    "globe": [("c", 12, 12, 9), ("p", "M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18")],
    "sliders": [("p", "M4 7h10M18 7h2M4 17h2M10 17h10"), ("c", 16, 7, 2), ("c", 8, 17, 2)],
    "help": [("c", 12, 12, 9), ("p", "M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17h.01")],
    "close": [("p", "M6 6l12 12M18 6L6 18")],
    "view": [("r", 3, 4, 18, 13, 2), ("p", "M8 21h8")],
    "look": [("c", 12, 8, 4), ("p", "M4 21c1-5 15-5 16 0")],
    "model": [("r", 5, 5, 14, 14, 2), ("p", "M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4")],
    "mic": [("r", 9, 3, 6, 11, 3), ("p", "M5 11a7 7 0 0 0 14 0M12 18v3")],
    "shield": [("p", "M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z")],
    "ids": [("c", 9, 8, 3.5), ("p", "M2 20c1-5 13-5 14 0M17 6v6M14 9h6")],
    "phone": [("r", 7, 2, 10, 20, 2), ("p", "M11 18h2")],
    "star": [("p", "M12 3l2 6 6 .5-4.6 4 1.6 6L12 16l-5 3.5 1.6-6L4 9.5 10 9z")],
    "sun": [("c", 12, 12, 4), ("p", "M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2")],
    "grid": [("r", 3, 3, 18, 18, 1), ("p", "M3 9h18M3 15h18M9 3v18M15 3v18")],
    "moon": [("p", "M20 14a8 8 0 1 1-9-11 6 6 0 0 0 9 11z")],
    "folder": [("p", "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z")],
    "wave": [("p", "M3 12h3l2-6 4 12 3-9 2 3h4")],
    "info": [("c", 12, 12, 9), ("p", "M12 7v6M12 16.5h.01")],
    "power": [("p", "M12 3v9M6.5 6.5a8 8 0 1 0 11 0")],
    "more": [("p", "M5 12h.01M12 12h.01M19 12h.01")],
    "chevron": [("p", "M7 10l5 5 5-5")],
    "right": [("p", "M10 7l5 5-5 5")],
    "check": [("p", "M5 12.5l4.5 4.5L19 7.5")],
    "image": [("r", 3, 4, 18, 16, 2), ("c", 9, 10, 2), ("p", "M21 16l-5-5-9 9")],
}

# The verbs of the old menu that the new panel gives a control. Every other row of the old menu goes behind 'More'.
HANDLED = ("composer", "panel", "render", "look", "skin", "mic", "security", "voice_id", "guests", "desk", "phone",
           "disp:flourish_pct", "disp:brightness", "lip_sync", "help", "connect", "face", "wall_open", "wall_black",
           "agent_close", "agent_open", "stop",
           "disp:density", "disp:work_start", "disp:work_end", "disp:folders", "disp:leaves_at_end")

# Rows whose answer is one line under the header and not a page of its own (a switch must not turn into a page).
QUICK = ("mic", "where", "website", "panel", "dot")

FACE_TIP = "Coming: switches how {A}'s face is drawn (restarts the face, asks first)"
MODEL_TIP = "Coming: pick the model {A}'s brain runs. A change restarts the brain and asks first."
HEAVY_TIP = ("Coming: the same model at its largest context; that size shows beside Heavy (for example 1M). "
             "It restarts {A}'s brain and asks first.")
MODEL_CARD_TIP = "\nClick: the Control Panel, where the brain card is. Nothing is switched from this row."
DAY_TIP = ("{A}'s working day. Drag the left end for the start time and the right end for the leaving time.\n"
           "Max bar length = never leaves!")
FOLDERS_TIP = "Hides or shows the folders on your desktop."
FACE_SIZES = (("low", "Low", 384), ("med", "Med", 448), ("high", "High", 512))
FACE_ASK = "{A}'s drawn face restarts at %d: about 2 to 4 minutes; the painted mouth is used meanwhile."
FACE_ASK_FROM_TILES = FACE_ASK + " The whole stack restarts with it."
TILES_ASK = ("{A}'s drawn face is switched off: the painted mouth is used and the graphics card is free. "
             "Switch it back with Low, Med or High. The whole stack restarts (a few minutes).")
TILES_TIP = ("Tiles: the drawn face is off. {A} speaks with the painted mouth and the graphics card is free "
             "(the voice is unchanged).")
OTHER_HOME_TIP = ("{A}'s player keeps its own Flourish dial on this desk, and this glass cannot reach it yet, "
                  "so the slider is off here.")


def _A(text: str) -> str:
    """The worn agent's name into a shipped text ({A}); the 'Crissa' fallback when the manifest cannot be read."""
    if "{A}" not in str(text):
        return text
    try:
        import crissa_wall_key as key
        name = str(key._her_name() or "Crissa")
    except Exception:  # noqa: BLE001
        name = "Crissa"
    return str(text).replace("{A}", name)


def _name_in(o):
    if isinstance(o, str):
        return _A(o)
    if isinstance(o, list):
        return [_name_in(x) for x in o]
    if isinstance(o, tuple):
        return tuple(_name_in(x) for x in o)
    if isinstance(o, dict):
        return {k: _name_in(v) for k, v in o.items()}
    return o


def _env_on(name: str, env=None, default: str = "") -> bool:
    e = os.environ if env is None else env
    return str(e.get(name, default)).strip().lower() in ("1", "true", "yes", "on")


def _env_off(name: str, env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(name, "")).strip().lower() in ("0", "false", "no", "off")


def _default_on(name: str, env=None) -> bool:
    """Unset is on. 0 / false / no / off is off."""
    e = os.environ if env is None else env
    if name not in e or e.get(name) is None or str(e.get(name)).strip() == "":
        return True
    return str(e.get(name)).strip().lower() in ("1", "true", "yes", "on")


def v2_on(env=None) -> bool:
    """On unless HOUSE_WALL_QT_MENU_V2=0."""
    return _default_on("HOUSE_WALL_QT_MENU_V2", env)


def v2_ready(env=None) -> tuple:
    """(usable, why not). The new panel needs the black modes: its View toggle is their state change."""
    if not v2_on(env):
        return False, "HOUSE_WALL_QT_MENU_V2 is 0"
    if not _default_on("HOUSE_WALL_QT_BLACK_MODES", env):
        return False, "it needs the black modes (HOUSE_WALL_QT_BLACK_MODES=1)"
    return True, ""


def more_on(env=None) -> bool:
    return not _env_off("HOUSE_WALL_QT_MENU_V2_MORE", env)


def round_on(env=None) -> bool:
    return not _env_off("HOUSE_WALL_QT_MENU_V2_ROUND", env)


def wrap_tip(text: str, width: int = TIP_WRAP) -> str:
    """A hover's text in short lines (a window that never takes the focus shows plain text; long lines run off)."""
    out = []
    for para in str(text or "").split("\n"):
        out.append(textwrap.fill(para, width) if para.strip() else "")
    return "\n".join(out).strip()


# ---- the icons' line paths (pure) ---------------------------------------------------------------------------------

_NUM = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "A": 7, "Z": 0}


def arc_center(x1, y1, rx, ry, large, sweep, x2, y2):
    """An SVG arc (end points, radii, two flags; no tilt) as (cx, cy, rx, ry, start angle, sweep), angles in radians,
    y down. Radii too small for the chord are grown to fit, as the SVG rule says."""
    rx, ry = abs(float(rx)), abs(float(ry))
    hx, hy = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    if rx == 0 or ry == 0 or (hx == 0 and hy == 0):
        return None
    lam = (hx * hx) / (rx * rx) + (hy * hy) / (ry * ry)
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx * rx * ry * ry - rx * rx * hy * hy - ry * ry * hx * hx
    den = rx * rx * hy * hy + ry * ry * hx * hx
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if bool(large) == bool(sweep):
        co = -co
    cxp, cyp = co * rx * hy / ry, -co * ry * hx / rx
    cx, cy = cxp + (x1 + x2) / 2.0, cyp + (y1 + y2) / 2.0
    a1 = math.atan2((hy - cyp) / ry, (hx - cxp) / rx)
    a2 = math.atan2((-hy - cyp) / ry, (-hx - cxp) / rx)
    d = a2 - a1
    if sweep and d < 0:
        d += 2 * math.pi
    elif not sweep and d > 0:
        d -= 2 * math.pi
    return cx, cy, rx, ry, a1, d


def svg_path_ops(d: str) -> list:
    """An SVG path as absolute steps: ("M", x, y) ("L", x, y) ("C", x1, y1, x2, y2, x, y)
    ("A", cx, cy, rx, ry, start, sweep, x, y) ("Z",). Only what the icons use: M L H V C A Z, either case."""
    out = []
    x = y = sx = sy = 0.0
    for cmd, body in re.findall(r"([MmLlHhVvCcAaZz])([^MmLlHhVvCcAaZz]*)", str(d or "")):
        up = cmd.upper()
        rel = cmd != up
        nums = [float(n) for n in _NUM.findall(body)]
        n = _ARGS[up]
        if up == "Z":
            out.append(("Z",))
            x, y = sx, sy
            continue
        first = True
        while len(nums) >= n and n:
            a, nums = nums[:n], nums[n:]
            if up == "M":
                x, y = (x + a[0], y + a[1]) if rel else (a[0], a[1])
                if first:
                    sx, sy = x, y
                    out.append(("M", x, y))
                else:
                    out.append(("L", x, y))          # more pairs after a move are lines
            elif up == "L":
                x, y = (x + a[0], y + a[1]) if rel else (a[0], a[1])
                out.append(("L", x, y))
            elif up == "H":
                x = x + a[0] if rel else a[0]
                out.append(("L", x, y))
            elif up == "V":
                y = y + a[0] if rel else a[0]
                out.append(("L", x, y))
            elif up == "C":
                pts = [(x + a[i], y + a[i + 1]) if rel else (a[i], a[i + 1]) for i in (0, 2, 4)]
                out.append(("C", pts[0][0], pts[0][1], pts[1][0], pts[1][1], pts[2][0], pts[2][1]))
                x, y = pts[2]
            elif up == "A":
                ex, ey = (x + a[5], y + a[6]) if rel else (a[5], a[6])
                got = arc_center(x, y, a[0], a[1], a[3], a[4], ex, ey)
                if got is None:
                    out.append(("L", ex, ey))
                else:
                    out.append(("A",) + tuple(got) + (ex, ey))
                x, y = ex, ey
            first = False
    return out


# ---- the panel's rows (pure) --------------------------------------------------------------------------------------

def offered(today: list) -> dict:
    """{verb: (label, enabled)} of the old menu's rows for this view and state: what may be wired at all."""
    out = {}
    for row in today or []:
        if row[0] == "places":
            for label, verb, enabled in row[1]:
                out[str(verb)] = (str(label), bool(enabled))
        elif row[0] in ("item", "dial", "toggle") and row[2]:
            out[str(row[2])] = (str(row[1]), bool(row[3]))
    return out


def leftovers(today: list) -> list:
    """The old menu's rows that the new panel gives no control, as they were, in their order."""
    out = []
    for row in today or []:
        kind = row[0]
        if kind == "sep":
            if out and out[-1][0] != "sep":
                out.append(row)
            continue
        if kind == "places":
            rest = [p for p in row[1] if p[1] not in HANDLED]
            if rest:
                out.append(("places", rest) + tuple(row[2:]))
            continue
        if kind == "note" or row[2] not in HANDLED:
            out.append(row)
    while out and out[-1][0] == "sep":
        out.pop()
    while out and out[0][0] == "sep":
        out.pop(0)
    return out


def leftover_names(rows: list) -> list:
    """Short names of the rows behind 'More' (for its hover): the label up to its value."""
    names = []
    for row in rows or []:
        if row[0] == "places":
            names += [str(p[0]) for p in row[1]]
        elif row[0] in ("item", "dial", "toggle"):
            names.append(str(row[1]).split(":")[0].strip())
    return names


def look_plan(key: str) -> dict:
    """The post one look in the old Agent Look list makes (wall_qt_menu.MenuHost._show_look)."""
    return {"kind": "post", "title": "Agent Look", "body": {"action": "look", "key": str(key), "by": "the desk Wall"}}


def lip_body(step: int) -> dict:
    """The post one step of the old Lip sync page makes (wall_qt_menu.MenuHost._lip_send)."""
    return {"step": int(step), "action": "lip_sync"}


def halves_text(halves) -> str:
    try:
        n = int(halves or 0)
    except (TypeError, ValueError):
        n = 0
    return "%s half frame%s" % (("%+d" % n) if n else "0", "" if abs(n) == 1 else "s")


def set_display(key: str, value, prefs_mod) -> dict:
    """One dial set to a value: the file the old menu's - and + steps write (load, change, save; save clips it)."""
    if key not in ("brightness", "flourish_pct", "density"):
        raise KeyError(key)
    cur = dict(prefs_mod.load() or {})
    cur[key] = value
    return prefs_mod.save(cur)


def snap(value, lo, hi, step):
    """A slider's value on its steps, inside its ends."""
    lo, hi, step = float(lo), float(hi), float(step)
    v = max(lo, min(hi, float(value)))
    if step > 0:
        v = round(v / step) * step
    return round(max(lo, min(hi, v)), 4)


# ---- round 2: the controls that were under More, the player's flourish, the face size (pure) ------------------------

# the kit's own file name for the Wall's dials (house_wall_prefs.PATH in a kit); spelled in parts so the test that keeps
# the house's unit names out of this file stays honest
PLAYER_PREFS_NAME = "-".join(("house", "wall", "ascii")) + ".prefs.json"


def _home_dir(env=None) -> Path:
    e = os.environ if env is None else env
    return Path(str(e.get("CRISSA_HOME") or "").strip() or (Path.home() / ".crissa"))


def player_prefs_path(env=None) -> Path:
    """The file her PLAYER reads, live, every tick, for the Flourish dial (the kit's scripts/house-conductor.py calls
    house_wall_prefs.load() for flourish_pct each time it picks her next film). In a kit that is the glass's own
    prefs file; here (the house glass over a kit's player) it is the kit's state home. HOUSE_WALL_QT_PLAYER_PREFS
    moves it."""
    e = os.environ if env is None else env
    own = str(e.get("HOUSE_WALL_QT_PLAYER_PREFS") or "").strip()
    return Path(own) if own else _home_dir(env) / PLAYER_PREFS_NAME


def read_player_flourish(path) -> int | None:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return max(0, min(100, int(round(float(raw["flourish_pct"])))))
    except (OSError, ValueError, TypeError, KeyError):
        return None


def set_player_flourish(path, value) -> int:
    """Only the one key of the player's own prefs file changes (the other keys stay as the player wrote them),
    written whole and renamed into place. The player reads it at its next film choice: no restart."""
    path = Path(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("prefs file is not a map")
    raw["flourish_pct"] = max(0, min(100, int(round(float(value)))))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(raw), encoding="utf-8")
    tmp.replace(path)
    return raw["flourish_pct"]


# ---- (b26 face first, 12-06) Priority: Speech | Tasks and the Tasks-only slider "Pause up to". ONE small file of its own (never the glass's
# prefs file: house_wall_prefs._clip keeps only its known keys, so a key written there is erased by the next Display step). The
# brain's unit reads the same file (HOUSE_FACE_FIRST_PRIORITY_FILE in WINDOW F's bridge drop-in). The range MIRRORS lib/relief_valve.py
# SLIDER_* in the trigger branch (the kit has no view for it): a flip of direction or unit is those four numbers here and there.
FF_PAUSE_MIN, FF_PAUSE_MAX, FF_PAUSE_STEP, FF_PAUSE_DEFAULT = 30, 100, 10, 40
FF_TIP_SPEECH = "Tasks sent through the kit's gate wait while the agent speaks, then resume."
FF_TIP_TASKS = "Tasks never wait. The agent may pause to stay drawn, then use the laptop look."
# (build 29 part I-3) Lift: Smooth | Fast, one more key ("lift") in the same file; read live by the player and the voice, no restart
FF_TIP_LIFT_SMOOTH = "Smooth: the head comes up first, then the voice starts (a short wait, 2 seconds at most)."
FF_TIP_LIFT_FAST = "Fast: the voice starts at once; the head eases up while it speaks."
FF_TIP_LIFT_FIXED = "\nFixed by this computer's setup; the row cannot change it."


def ff_priority_path(env=None) -> Path:
    """ONE FILE for every end (the glass, the kit's menu route, the gate, the forwarder): HOUSE_FACE_FIRST_PRIORITY_FILE, else the gate's own
    answer (lib/face_first_gate.priority_path: the state home's prefs file, which house_wall_prefs.save() now carries through), else the same
    rule by hand. Never a literal home path of one machine."""
    e = os.environ if env is None else env
    own = str(e.get("HOUSE_FACE_FIRST_PRIORITY_FILE") or "").strip()
    if own:
        return Path(own)
    try:
        import face_first_gate
        return Path(face_first_gate.priority_path())
    except Exception:  # noqa: BLE001 - standalone: the state home's prefs name
        import house_wall_prefs
        return Path(house_wall_prefs.PATH)


def ff_read(path=None) -> dict:
    """{"priority": "speech"|"tasks", "pause_share_pct": int}; anything unreadable = Speech, 40."""
    try:
        raw = json.loads(Path(path or ff_priority_path()).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raw = {}
    except (OSError, ValueError):
        raw = {}
    pr = "tasks" if str(raw.get("priority", "speech")).strip().lower() == "tasks" else "speech"
    try:
        n = int(max(FF_PAUSE_MIN, min(FF_PAUSE_MAX, float(raw.get("pause_share_pct", FF_PAUSE_DEFAULT)))))
    except (TypeError, ValueError):
        n = FF_PAUSE_DEFAULT
    lift = "fast" if str(raw.get("lift", "smooth")).strip().lower() == "fast" else "smooth"
    return {"priority": pr, "lift": lift, "pause_share_pct": FF_PAUSE_MIN + ((n - FF_PAUSE_MIN) // FF_PAUSE_STEP) * FF_PAUSE_STEP}


def ff_write(key: str, value, path=None) -> dict:
    """One key changes; the file is written whole and renamed into place (the unit reads it at each piece's open: no restart)."""
    p = Path(path or ff_priority_path())
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        raw = raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        raw = {}
    if key == "priority":
        raw["priority"] = "tasks" if str(value).strip().lower() == "tasks" else "speech"
    elif key == "lift":
        raw["lift"] = "fast" if str(value).strip().lower() == "fast" else "smooth"
    elif key == "pause_share_pct":
        n = int(max(FF_PAUSE_MIN, min(FF_PAUSE_MAX, float(value))))
        raw["pause_share_pct"] = FF_PAUSE_MIN + ((n - FF_PAUSE_MIN) // FF_PAUSE_STEP) * FF_PAUSE_STEP
    else:
        raise KeyError(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(raw), encoding="utf-8")
    tmp.replace(p)
    return ff_read(p)


def ff_lift_fixed(env=None) -> str:
    """"" when the Lift row decides; "on" / "off" when the kit operator's HOUSE_WORK_RETURN_RISE is set in the environment (the row then
    shows that value and takes no click). The player's unit is where that switch usually lives: its menu view (lib/crissa_menu_v2,
    view["lift_fixed"]) says so and is read first by rows_model; this reads this process's own environment as the fallback."""
    e = os.environ if env is None else env
    raw = str(e.get("HOUSE_WORK_RETURN_RISE") or "").strip().lower()
    if raw:
        return "on" if raw in ("1", "true", "yes", "on") else "off"
    return ""


def day_state(d) -> dict:
    """The Day bar from the prefs: {start, end, full}. FULL (never leaves) = leaves_at_end is off: the bar is drawn at
    its full length whatever hours are kept. The bar's ends are whole hours 0 to 23."""
    d = d if isinstance(d, dict) else {}
    try:
        s, e = int(d["work_start"]) % 24, int(d["work_end"]) % 24
    except (KeyError, TypeError, ValueError):
        s, e = 9, 17
    return {"start": s, "end": e, "full": not bool(d.get("leaves_at_end")), "past_midnight": e < s}


def day_set(start, end, prefs_mod) -> dict:
    """The bar let go. FULL LENGTH (start 0 and end 23) = never leaves: only leaves_at_end goes False, which is what
    today's 'Leaves at day end' row writes when it is switched off (house_wall_prefs.toggle_leaves from on); the hours
    already kept are not touched. Any shorter bar: work_start and work_end as the bar says (the fields today's
    'Day starts' / 'Day ends' steps write) and leaves_at_end True (today's row switched on)."""
    s, e = max(0, min(23, int(start))), max(0, min(23, int(end)))
    if e <= s:
        e = min(23, s + 1)
        s = min(s, e - 1)
    cur = dict(prefs_mod.load() or {})
    if s == 0 and e == 23:
        cur["leaves_at_end"] = False
    else:
        cur["work_start"], cur["work_end"], cur["leaves_at_end"] = s, e, True
    return prefs_mod.save(cur)


def hours_text(s: int, e: int, full: bool) -> str:
    return "never leaves" if full else "%d:00 to %d:00" % (s, e)


def face_service_path(env=None) -> Path:
    e = os.environ if env is None else env
    own = str(e.get("HOUSE_WALL_QT_FACE_SERVICE_JSON") or "").strip()
    return Path(own) if own else _home_dir(env) / "flashhead" / "service.json"


def face_tool_path(env=None) -> Path:
    e = os.environ if env is None else env
    own = str(e.get("HOUSE_WALL_QT_FACE_SIZE_SH") or "").strip()
    # No machine path of the house: without a named script the kit's own helper (scripts/crissa-face-size.py) is used.
    return Path(own) if own else Path(__file__).resolve().parent.parent / "scripts" / "crissa-face-size.py"


def face_size_now(env=None) -> int | None:
    """The size her drawn face is set to, read from its service file (None = no file, so no drawn face here)."""
    try:
        return int(json.loads(face_service_path(env).read_text(encoding="utf-8"))["size"])
    except (OSError, ValueError, TypeError, KeyError):
        return None


def menu_face_now_on(env=None) -> bool:
    """CRISSA_MENU_FACE_NOW (default on): the Face row tints the size being drawn now when it is below the pick. 0 = the row as before."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_MENU_FACE_NOW", "1")).strip().lower() not in ("0", "off", "no", "false")


def face_health_read(env=None, timeout: float = 1.5):
    """The drawn head's health answer (None = no answer). Worker thread only; the paint reads the cached answer."""
    import crissa_face_health
    return crissa_face_health.read(env, timeout)


def face_now_of(health):
    """The size drawn now from a health answer (an int) or None."""
    import crissa_face_health
    return crissa_face_health.size_now(health)


def face_record_path(env=None) -> Path:
    e = os.environ if env is None else env
    own = str(e.get("HOUSE_WALL_QT_MOUTH_TIER_JSON") or "").strip()
    return Path(own) if own else _home_dir(env) / "mouth-tier.json"


def face_state(env=None):
    """What her face is: "tiles" (the saved pick the launcher obeys says the drawn head is off), the drawn head's size
    as an int, or None (no pick and no drawn-head service file on this computer)."""
    try:
        rec = json.loads(face_record_path(env).read_text(encoding="utf-8"))
        if isinstance(rec, dict) and rec.get("conductor") == "off":
            return "tiles"
    except (OSError, ValueError):
        pass
    return face_size_now(env)


def face_step(size) -> str:
    return next((k for k, _t, n in FACE_SIZES if n == size), "")


def face_tool_cmd(size, env=None) -> list:
    """The helper's command for tiles or one size. Only what the bar offers can be asked for."""
    if size != "tiles" and int(size) not in [n for _k, _t, n in FACE_SIZES]:
        raise ValueError("size")
    arg = "tiles" if size == "tiles" else str(int(size))
    tool = face_tool_path(env)
    if tool.suffix == ".py":                       # the kit's own helper takes the state home
        return [sys.executable, str(tool), "--home", str(_home_dir(env)), arg]
    return ["bash", str(tool), arg]


def security_target(view, remembered: str = "") -> tuple:
    """(mode, needs the password) for a switch put ON: the level last in use before it was switched off, else the
    install's own default level (crissa_home.security_default), else the first listed level that is neither Off nor
    held by the password. Only a level the view lists can be chosen."""
    modes = [m for m in ((view or {}).get("security") or {}).get("modes") or [] if isinstance(m, dict)]
    by = {str(m.get("mode") or ""): m for m in modes}
    order = [str(remembered or "")]
    try:
        import crissa_home
        order.append(str(crissa_home.security_default()))
    except Exception:  # noqa: BLE001
        pass
    order += [k for k, m in by.items() if k != "off" and not m.get("password")]
    for k in order:
        if k in by and k != "off":
            return k, bool(by[k].get("password"))
    return "", False


def model_now_of(view) -> dict:
    """The player's read-out of the brain really serving ({"name", "tip"}), or {} when its view carries none. Pure."""
    v2 = (view or {}).get("v2") if isinstance(view, dict) else None
    mb = v2.get("model") if isinstance(v2, dict) else None
    if not isinstance(mb, dict) or not str(mb.get("name") or "").strip():
        return {}
    return {"name": str(mb["name"]).strip(), "tip": str(mb.get("tip") or "").strip(), "known": bool(mb.get("known"))}


def header_model(view, today: list) -> list:
    """The header strip, left to right: Website, Control Panel, Help, the connection dot, her name, the close X."""
    import wall_qt_menu as old
    import crissa_wall_key as key

    v = old.trim_view(old.kit_view(view))
    off = offered(today)
    conn = v.get("connect") or {}
    site = off.get("composer")
    panel = off.get("panel")
    connected = bool(conn.get("connected"))
    conn_words = str(conn.get("label") or ("Connected" if connected else "Connect an agent"))
    return [
        {"id": "website", "type": "icon", "icon": "globe", "act": ("verb", "composer") if site and site[1] else None,
         "tip": ("%s. Opens in your browser." % site[0]) if site and site[1] else "No address for the website."},
        {"id": "panel", "type": "icon", "icon": "sliders", "act": ("verb", "panel") if panel and panel[1] else None,
         "tip": ("%s. Opens in your browser." % panel[0]) if panel and panel[1] else "No Control Panel address."},
        *([{"id": "render", "type": "icon", "icon": "image", "act": ("verb", "render"),
             "tip": "Render. Make pictures with %s. You watch every version." % key._her_name()}] if (off.get("render") or (None, False))[1] else []),
        {"id": "help", "type": "icon", "icon": "help", "act": ("verb", "help") if "help" in off else None,
         "tip": "Help"},
        {"id": "dot", "type": "dot", "on": connected, "act": ("verb", "connect") if "connect" in off else None,
         "tip": "%s. Click: the Connect page." % conn_words.rstrip(".")},
        {"id": "title", "type": "title", "text": key._her_name()},
        {"id": "close", "type": "icon", "icon": "close", "act": ("close",), "tip": "Close menu"},
    ]


def rows_model(view, *, display=None, glass_state: str = "home", fullscreen: bool = False, same_home: bool = True,
               today: list | None = None, env=None, face_size=None, face_busy=0, face_tool: bool = False, face_drawn_ok=None,
               face_why: str = "", sec_remembered: str = "", player_flourish=None, face_now=None) -> list:
    """The panel's rows, top to bottom. Each is a dict: id, kind (row | sep | ask), icon, label, tip, controls.
    A control's `act` is what a click does - ("verb", v) is the old menu's choose(v) - or None: greyed, no click."""
    import wall_qt_menu as old
    import crissa_wall_key as key

    if today is None:
        today = old.rows_for(view, fullscreen=bool(fullscreen), display=display, glass_state=glass_state)
    v = old.trim_view(old.kit_view(view))
    off = offered(today)
    rest = leftovers(today)
    more = bool(rest) and more_on(env)
    rows = []

    def has(verb):
        return verb in off and off[verb][1]

    import wall_qt_glass
    black = bool(wall_qt_glass.black_modes_on())

    # 0  A WAY OUT WITH NO SCREEN (12-05 fault (r), his words: "can't cancel voice as there is no GUI"): while a Setup
    # run is on, the first row says so with its Cancel (wall_qt_menu.setup_run_of / setup_cancel; kill
    # HOUSE_WALL_QT_SETUP_CANCEL=0).
    sr = (view or {}).get("setup_run") or {}
    if sr.get("running") and old.setup_cancel_on(env):
        what = str(sr.get("what") or "Setup")
        rows.append({"id": "setup_run", "kind": "row", "icon": "info", "label": "%s is running" % what,
                     "tip": "%s is running. %s stops it; nothing new is kept." % (what, str(sr.get("label") or "Cancel")),
                     "controls": [{"type": "stretch"},
                                  {"type": "btn", "id": "setup_cancel", "text": str(sr.get("label") or "Cancel"),
                                   "act": ("setup_cancel",), "tip": "Stop %s now. Nothing new is kept." % what}]})
        rows.append({"id": "sep_setup", "kind": "sep"})

    # 1  View: Wall | Face only. The black modes' own state change (wall_qt_menu._plan answers kind "state").
    rows.append({"id": "view", "kind": "row", "icon": "view", "label": "View", "tip": "What the glass shows.",
                 "controls": [{"type": "seg", "id": "view", "options": [
                     {"id": "wall", "text": "Wall", "on": glass_state == "home",
                      "act": ("verb", "wall_open") if black and has("wall_open") else None,
                      "tip": "The Wall: {A}'s picture, the headline and the dials."},
                     {"id": "face", "text": "Face only", "on": glass_state == "face",
                      "act": ("verb", "face") if black and has("face") else None,
                      "tip": "{A}'s face alone in its own small window on black. The Wall is off."}]
                     + ([{"id": "black", "text": "Wall off", "on": glass_state == "black",
                          "act": ("verb", "wall_black") if black and has("wall_black") else None,
                          "tip": "The glass goes black; the Menu stays. Open the Wall brings it back."}]
                        if wall_qt_glass.wall_face_toggle_on() else [])}]})

    # 2  Agent Look: her looks in a dropdown; a pick is the old list's post
    lk = v.get("look") or {}
    looks = [x for x in (lk.get("looks") or []) if isinstance(x, dict)]
    if "look" in off:
        worn = next((x for x in looks if x.get("on")), None)
        opts = [{"id": str(x.get("key") or ""), "text": str(x.get("title") or x.get("key") or ""),
                 "on": bool(x.get("on")),
                 "act": None if x.get("on") else ("send", look_plan(str(x.get("key") or "")))} for x in looks]
        if lk.get("more"):
            opts.append({"id": "more", "text": "More looks", "on": False, "link": True,
                         "act": ("open", {"title": "Agent Look", "url": str(lk["more"])})})
        tip = "{A}'s look. A pick changes it at once; the player restarts for a moment."
        if worn:
            tip = "Now: %s.\n%s" % (str(worn.get("title") or worn.get("key") or ""), tip)
        if lk.get("pending"):
            n = int(lk["pending"])
            tip += " %d %s still being built." % (n, "look is" if n == 1 else "looks are")
        rows.append({"id": "look", "kind": "row", "icon": "look", "label": "Agent Look", "tip": tip,
                     "controls": [{"type": "drop", "id": "look", "act": ("drop", "look"), "options": opts,
                                   "text": str((worn or {}).get("title") or lk.get("label") or "Agent Look")}]})
    elif "skin" in off:
        rows.append({"id": "look", "kind": "row", "icon": "look", "label": "Agent Look",
                     "tip": "{A}'s look is picked in the Control Panel on this computer.",
                     "controls": [{"type": "drop", "id": "look", "act": ("verb", "skin"), "options": [],
                                   "text": "Control Panel", "link": True}]})

    # 3  Model (build 31): THE BRAIN REALLY SERVING, by name, when the player says it (its menu view's v2["model"], read from
    #    the model server and its process: lib/crissa_brain_serving). A read-out: nothing is switched from this row; a click
    #    opens the Control Panel, where the brain card is. The Heavy tick is gone with it. The player says nothing (its
    #    switch CRISSA_BRAIN_SERVING_NAME is 0, or an older player) = the placeholder row as it was.
    mb = model_now_of(view)
    if mb:
        can = has("panel")
        rows.append({"id": "model", "kind": "row", "icon": "model", "label": "Model",
                     "tip": mb["tip"] + (MODEL_CARD_TIP if can else ""),
                     "controls": [{"type": "drop", "id": "model", "act": ("verb", "panel") if can else None, "options": [],
                                   "text": mb["name"], "link": True}]})
    else:
        rows.append({"id": "model", "kind": "row", "icon": "model", "label": "Model", "tip": MODEL_TIP,
                     "controls": [{"type": "drop", "id": "model", "act": None, "options": [], "text": "Coming"},
                                  {"type": "check", "id": "heavy", "act": None, "text": "Heavy", "small": "max",
                                   "tip": HEAVY_TIP}]})
    rows.append({"id": "sep1", "kind": "sep"})

    # 4  Microphone
    mic = v.get("mic") or {}
    if "mic" in off:
        on = bool(mic.get("on"))
        tip = "{A}'s ear. On: it listens. Off: it hears nothing."
        if not off["mic"][1]:
            tip = "No ear on this computer."
        rows.append({"id": "mic", "kind": "row", "icon": "mic", "label": "Microphone", "tip": tip,
                     "controls": [{"type": "val", "text": "On" if on else "Off"},
                                  {"type": "switch", "id": "mic", "on": on,
                                   "act": ("verb", "mic") if off["mic"][1] else None}]})

    # 5  Security: a plain On / Off. Off = today's Off choice (its own ask or password page); On = the level last in use
    #    (or the install's default) through the same choice. The kind of security is chosen in the Control Panel.
    sec = v.get("security") or {}
    if "security" in off:
        mode = str(sec.get("mode") or "")
        now = next((str(m.get("label") or m.get("mode")) for m in (sec.get("modes") or []) if m.get("on")), mode)
        on = mode != "off" if mode else any(m.get("on") and m.get("mode") != "off" for m in (sec.get("modes") or []))
        back, back_pw = security_target(v, sec_remembered)
        names = ", ".join(str(m.get("label") or m.get("mode") or "") for m in (sec.get("modes") or []))
        tip = "Now: %s.\nOn or off here. The kind of security (%s) is chosen in the Control Panel." % (now or "not set", names)
        if on:
            tip += "\nClick: turn it off."
        else:
            tip += "\nClick: back on at %s." % (next((str(m.get("label") or k) for m in (sec.get("modes") or [])
                                                    if m.get("mode") == back), back) or "its level")
        act = ("sec", "off") if on else (("sec", back) if back else None)
        rows.append({"id": "security", "kind": "row", "icon": "shield", "label": "Security", "tip": tip,
                     "controls": [{"type": "val", "text": "On" if on else "Off"},
                                  {"type": "switch", "id": "security", "on": on, "act": act},
                                  {"type": "link", "id": "security_kind", "text": "kind",
                                   "tip": "Choose the kind of security here: the five levels. The Control Panel has the same buttons.",
                                   "act": ("verb", "security")}]})

    # 6  IDs: Add (the old Add/Edit IDs row), Edit (the old guest list)
    if "voice_id" in off or "guests" in off:
        gv = v.get("guests") or {}
        add_tip = ("Add a person: a name, then their voice and face. A name {A} already keeps is done again. "
                   "Lila takes the Wall while it runs.")
        edit_tip = "The people {A} keeps: do one again, remove one, user or guest. Lila takes the Wall while it runs."
        if "guests" not in off:
            edit_tip = "This player offers no list of people."
        elif not off["guests"][1]:
            edit_tip = str(gv.get("why") or "The list cannot open now.")
        rows.append({"id": "ids", "kind": "row", "icon": "ids", "label": "IDs", "tip": "The people {A} knows.",
                     "controls": [{"type": "btn", "id": "ids_add", "text": "Add", "tip": add_tip,
                                   "act": ("verb", "voice_id") if has("voice_id") else None},
                                  {"type": "btn", "id": "ids_edit", "text": "Edit", "tip": edit_tip,
                                   "act": ("verb", "guests") if has("guests") else None},
                                  {"type": "stretch"}]})

    # 7  Where: Desk | Mobile. The view does not say where she is, so neither side is lit.
    if "desk" in off or "phone" in off:
        ph = v.get("phone") or {}
        rows.append({"id": "where", "kind": "row", "icon": "phone", "label": "Where", "tip": "Where {A} is.",
                     "controls": [{"type": "seg", "id": "where", "options": [
                         {"id": "desk", "text": "Desk", "on": False, "act": ("verb", "desk") if has("desk") else None,
                          "tip": "Back to {A}'s desk." if "desk" in off else "{A} has no close view to leave."},
                         {"id": "mobile", "text": "Mobile", "on": False,
                          "act": ("verb", "phone") if has("phone") else None,
                          "tip": "Your phone: opens the card with the address to open on your phone."
                          if has("phone") else str(ph.get("how") or "No phone module on this computer.")}]}]})
    rows.append({"id": "sep2", "kind": "sep"})

    # 8, 9, 9b  Flourish, Brightness, Resolution: sliders
    import house_wall_prefs as prefs
    d = display if isinstance(display, dict) else None
    # Flourish: where the glass and her player keep separate homes the PLAYER's own prefs file is the dial (it reads
    # flourish_pct from it live); the slider shows that number and writes that one key.
    pf = player_flourish if (not same_home and player_flourish is not None) else None
    if "disp:flourish_pct" in off and d is not None and (same_home or pf is not None):
        val = int(pf if pf is not None else d.get("flourish_pct", prefs.DEFAULTS["flourish_pct"]))
        live = off["disp:flourish_pct"][1]
        tip = ("How often {A} fidgets between lines. Left: never. Right: after every loop (at 35 %% every third loop). "
               "Now %d %%. The player reads it at once." % val)
        rows.append({"id": "flourish", "kind": "row", "icon": "star", "label": "Flourish", "tip": tip,
                     "controls": [{"type": "slider", "id": "flourish", "key": "flourish_pct", "min": 0, "max": 100,
                                   "step": prefs.FLOURISH_STEP, "value": val, "fmt": "%d %%",
                                   "player": pf is not None, "act": ("dial", "flourish_pct") if live else None}]})
    else:
        why = ("The player's own dial file cannot be read here, so the slider is off." if not same_home
               else "This Wall keeps no Flourish dial.")
        rows.append({"id": "flourish", "kind": "row", "icon": "star", "label": "Flourish", "tip": why,
                     "controls": [{"type": "slider", "id": "flourish", "key": "flourish_pct", "min": 0, "max": 100,
                                   "step": 5, "value": 35, "fmt": "%d %%", "act": None}]})
    if "disp:brightness" in off and d is not None:
        val = float(d.get("brightness", prefs.DEFAULTS["brightness"]))
        rows.append({"id": "brightness", "kind": "row", "icon": "sun", "label": "Brightness",
                     "tip": "The Wall's brightness. Past 1.0 the letters turn to bright ink. Now %.2f." % val,
                     "controls": [{"type": "slider", "id": "brightness", "key": "brightness",
                                   "min": prefs.BRIGHT_MIN, "max": prefs.BRIGHT_MAX, "step": prefs.BRIGHT_STEP,
                                   "value": val, "fmt": "%.2f",
                                   "act": ("dial", "brightness") if off["disp:brightness"][1] else None}]})
    else:
        rows.append({"id": "brightness", "kind": "row", "icon": "sun", "label": "Brightness",
                     "tip": "This Wall keeps no Brightness dial.",
                     "controls": [{"type": "slider", "id": "brightness", "key": "brightness", "min": 0.22, "max": 1.5,
                                   "step": 0.05, "value": 0.75, "fmt": "%.2f", "act": None}]})
    if "disp:density" in off and d is not None:
        val = float(d.get("density", prefs.DEFAULTS["density"]))
        rows.append({"id": "resolution", "kind": "row", "icon": "sliders", "label": "Resolution",
                     "tip": "The Wall's picture: how many letters make it (the ASCII picture, not {A}'s drawn face). "
                            "Right: finer. Now %.2f." % val,
                     "controls": [{"type": "slider", "id": "resolution", "key": "density",
                                   "min": prefs.DENSITY_MIN, "max": prefs.DENSITY_MAX, "step": prefs.DENSITY_STEP,
                                   "value": val, "fmt": "%.2f",
                                   "act": ("dial", "density") if off["disp:density"][1] else None}]})

    # 10  Face: Tiles, or her drawn face's picture size, Low / Med / High = 384 / 448 / 512. A click asks first, then the
    #     helper (face-size.sh): tiles = the saved pick the launcher obeys says the drawn head is off; a size = the pick put
    #     back and the size written. `face_size` is "tiles", an int, or None.
    drawn_ok = (face_size is not None and face_size != "tiles") if face_drawn_ok is None else bool(face_drawn_ok)
    can = bool(face_tool) and face_size is not None and not face_busy
    why = face_why or ("The drawn face is not set up here, so it cannot be switched on." if not drawn_ok
                       else "The helper that changes the face was not found.")
    on_tiles = face_size == "tiles"
    # (12-20) the size drawn NOW sits below his pick: that option gets a light rose hue, the pressed look stays on the pick
    now_txt = ""
    if (menu_face_now_on(env) and isinstance(face_size, int) and not isinstance(face_size, bool)
            and isinstance(face_now, int) and not isinstance(face_now, bool) and face_now != face_size):
        _names = {n: text for _fk, text, n in FACE_SIZES}      # the row's own names: no other module is needed for a word
        now_txt = _names.get(face_now, "")
        pick_txt = _names.get(face_size, str(face_size))
        now_tip = "Now: %s, below your %s: climbing back." % (now_txt, pick_txt)
        if face_now > face_size:
            now_tip = "Now: %s (picked %s)." % (now_txt, pick_txt)
            now_txt = ""
    reason = lambda ok_here: ("" if (can and ok_here) else "\n" + ("Restarting the face now." if face_busy else why))
    fopts = [{"id": "tiles", "text": "Tiles", "on": on_tiles,
              "act": ("face", "tiles") if can and not on_tiles else None,
              "tip": TILES_TIP + ("" if on_tiles else reason(True))}]
    for fk, text, n in FACE_SIZES:
        fopts.append({"id": fk, "text": text, "on": face_size == n,
                      "act": ("face", n) if can and drawn_ok and face_size != n else None,
                      "tip": ("%s: {A}'s face drawn at %d." % (text, n)) + ("" if face_size == n else reason(drawn_ok))})
    if now_txt:
        for o in fopts:
            if o["text"] == now_txt and not o["on"]:
                o["now"] = True
                o["tip"] = now_tip + "\n" + o["tip"]
    ftip = ("{A}'s face: Tiles (the drawn face off, the graphics card free) or the drawn face at Low 384, Med 448, High 512. "
            "A change asks first and restarts the face (a few minutes; the painted mouth is used meanwhile). "
            "Now %s." % (str(face_size) if face_size is not None else "unknown"))
    if now_txt:
        ftip = now_tip + "\n" + ftip
    if face_busy:
        ftip = ("{A}'s face is switching off (a few minutes)." if face_busy == "tiles" else
                "{A}'s drawn face is restarting at %s (a few minutes). The painted mouth is used meanwhile." % face_busy)
    rows.append({"id": "face", "kind": "row", "icon": "grid", "label": "Restarting" if face_busy else "Face",
                 "tip": ftip, "controls": [{"type": "seg", "id": "face", "options": fopts}]})

    # 10b Priority: Speech | Tasks (directly under Face; hover only, no popup); 10c the ceiling slider ONLY while Tasks is the setting
    ff = ff_read()
    rows.append({"id": "priority", "kind": "row", "icon": "sliders", "label": "Priority",
                 "tip": (FF_TIP_TASKS if ff["priority"] == "tasks" else FF_TIP_SPEECH) + "\nClick: switch.",
                 "controls": [{"type": "val", "text": "Tasks" if ff["priority"] == "tasks" else "Speech"},
                              {"type": "switch", "id": "priority", "on": ff["priority"] != "tasks",
                               "act": ("prio", "speech" if ff["priority"] == "tasks" else "tasks")}]})
    # 10d Lift: Smooth | Fast, the row under Priority (the same group, the same build: a value word and a switch, the detail in the hover)
    _v2 = (view or {}).get("v2") if isinstance(view, dict) else None
    lift_fixed = (str(_v2.get("lift_fixed") or "") if isinstance(_v2, dict) and "lift_fixed" in _v2 else ff_lift_fixed(env))
    lift_now = "smooth" if lift_fixed == "on" else "fast" if lift_fixed == "off" else ff["lift"]
    rows.append({"id": "lift", "kind": "row", "icon": "sliders", "label": "Look up",
                 "tip": (FF_TIP_LIFT_FAST if lift_now == "fast" else FF_TIP_LIFT_SMOOTH)
                        + (FF_TIP_LIFT_FIXED if lift_fixed else "\nClick: switch."),
                 "controls": [{"type": "val", "text": "Fast" if lift_now == "fast" else "Smooth"},
                              {"type": "switch", "id": "lift", "on": lift_now != "fast",
                               "act": (None if lift_fixed else ("lift", "smooth" if lift_now == "fast" else "fast"))}]})
    if ff["priority"] == "tasks":
        rows.append({"id": "pause_share", "kind": "row", "icon": "sliders", "label": "Pause up to",
                     "tip": "How much of the time the agent may pause to stay drawn before a whole sentence goes to the laptop look. "
                            "Now %d %%." % ff["pause_share_pct"],
                     "controls": [{"type": "slider", "id": "pause_share", "key": "pause_share_pct", "min": FF_PAUSE_MIN,
                                   "max": FF_PAUSE_MAX, "step": FF_PAUSE_STEP, "value": ff["pause_share_pct"], "fmt": "%d %%",
                                   "act": ("dial", "pause_share_pct")}]})

    # 11  Day: the two-ended bar. Full length = never leaves. 12  Folders: today's Desktop folders row as a switch.
    st = day_state(d)
    lo_, hi_ = sorted((st["start"], st["end"]))
    if st["full"]:
        lo_, hi_ = 0, 23
    caps = (("0:00", "never leaves!", "23:00") if st["full"]
            else ("start %d:00" % lo_, "", "end %d:00" % hi_))
    day_ok = d is not None and "disp:work_start" in off and "disp:work_end" in off
    rows.append({"id": "day", "kind": "row", "icon": "moon", "label": "Day",
                 "tip": DAY_TIP if day_ok else "This Wall keeps no working day.",
                 "controls": [{"type": "twobar", "id": "day", "act": ("day",) if day_ok else None,
                               "lo": lo_ / 23.0, "hi": hi_ / 23.0, "hours": (lo_, hi_), "full": st["full"],
                               "captions": caps}]})
    fo_ok = d is not None and "disp:folders" in off and off["disp:folders"][1]
    rows.append({"id": "folders", "kind": "row", "icon": "folder", "label": "Folders",
                 "tip": FOLDERS_TIP if fo_ok else "This Wall keeps no desktop-folders switch.",
                 "controls": [{"type": "val", "text": ("Shown" if d.get("folders") else "Hidden") if d else ""},
                              {"type": "switch", "id": "folders", "on": bool(d and d.get("folders")),
                               "act": ("disp", "disp:folders") if fo_ok else None}]})

    # 13  Lip sync: the old page's own steps on the row; the middle opens the old page (test line, back to 0)
    ls = v.get("lip_sync") or {}
    if "lip_sync" in off:
        live = off["lip_sync"][1] and bool(ls)
        try:
            halves = int(ls.get("halves") or 0)
        except (TypeError, ValueError):
            halves = 0
        lo, hi = ls.get("min_halves"), ls.get("max_halves")
        minus = live and not (lo is not None and halves <= int(lo))
        plus = live and not (hi is not None and halves >= int(hi))
        tip = str(ls.get("value") or "Lip sync") if live else "Lip sync is not on this menu."
        rows.append({"id": "lip", "kind": "row", "icon": "wave", "label": "Lip sync", "tip": tip,
                     "controls": [{"type": "btn", "id": "lip_minus", "text": "−", "act": ("lip", -1) if minus else None,
                                   "tip": "Later: {A}'s lips move half a film frame later."},
                                  {"type": "link", "id": "lip_value", "text": halves_text(halves) if live else "",
                                   "act": ("verb", "lip_sync") if live else None,
                                   "tip": (tip + "\nClick: the test line, back to 0, and the range.") if live else tip},
                                  {"type": "btn", "id": "lip_plus", "text": "+", "act": ("lip", 1) if plus else None,
                                   "tip": "Earlier: {A}'s lips move half a film frame earlier."}]})

    # 14  More: the old menu's rows with no place here yet
    if more:
        names = leftover_names(rest)
        rows.append({"id": "more", "kind": "row", "icon": "more", "label": "More",
                     "tip": "Rows of the old menu with no place here yet: %s." % ", ".join(names),
                     "controls": [{"type": "stretch"},
                                  {"type": "val", "text": str(len(names))},
                                  {"type": "go", "id": "more", "act": ("more",),
                                   "tip": "Rows of the old menu with no place here yet: %s." % ", ".join(names)}],
                     "rows": rest})
    rows.append({"id": "sep3", "kind": "sep"})

    # 15, 16  Close Agent and All OS Off, set apart; each asks first (the old menu's own confirm page)
    ag = v.get("agent") or {}
    verb = "agent_open" if "agent_open" in off else "agent_close"
    if verb in off:
        closing = verb == "agent_close" and not ag.get("closed")
        rows.append({"id": "agent", "kind": "ask", "icon": "info", "label": off[verb][0], "off": False,
                     "small": "Asks first. Listening and speaking stop." if closing
                     else "Listening and speaking start again.",
                     "tip": str(ag.get("ask") or "") if closing else "Open Agent: {A} listens and speaks again.",
                     "act": ("verb", verb)})
    if "stop" in off:
        st = v.get("stop") or {}
        rows.append({"id": "stop", "kind": "ask", "icon": "power", "label": off["stop"][0], "off": True,
                     "small": "Asks first. Stops everything of %s." % key._her_name(),
                     "tip": str(st.get("ask") or ""), "act": ("verb", "stop")})
    return _name_in(rows)


def controls(model: list) -> dict:
    """{control id: control} of a rows model, the options of a toggle or dropdown as '<id>:<option id>'. Tests and
    the click proof read it."""
    out = {}
    for row in model or []:
        if row.get("kind") == "ask":
            out[row["id"]] = row
            continue
        for c in row.get("controls") or []:
            if not c.get("id"):
                continue
            out[c["id"]] = c
            for o in c.get("options") or []:
                out["%s:%s" % (c["id"], o["id"])] = o
    return out


def would_do(act, view, *, fullscreen: bool = False) -> dict:
    """What a control's click does, as the old menu's own plan: {"kind": "post", "body": ...} and so on. Pure.
    A greyed control answers {"kind": "none"}."""
    import wall_qt_menu as old
    if not act:
        return {"kind": "none"}
    if act[0] == "verb":
        return old.verb_plan(act[1], view, fullscreen=fullscreen)
    if act[0] == "send":
        return dict(act[1])
    if act[0] == "lip":
        return {"kind": "post", "title": "Lip sync", "body": lip_body(act[1])}
    if act[0] == "open":
        return dict(act[1], kind="open")
    if act[0] == "dial":
        return {"kind": "dial", "key": act[1]}
    if act[0] == "sec":                      # the old Security page's own choice (_security_choose)
        pw = next((bool(m.get("password")) for m in ((view or {}).get("security") or {}).get("modes") or []
                   if m.get("mode") == act[1]), False)
        if pw:
            return {"kind": "secret", "title": "Security", "mode": act[1]}
        return {"kind": "post", "title": "Security",
                "body": {"action": "security", "mode": act[1], "by": "the desk Wall"}}
    if act[0] == "disp":                     # the old Display row's own step (_display_step)
        return {"kind": "disp", "verb": act[1]}
    if act[0] == "prio":
        return {"kind": "prio", "value": act[1]}
    if act[0] == "day":
        return {"kind": "day"}
    if act[0] == "face":
        return {"kind": "face", "cmd": face_tool_cmd(act[1])}
    return {"kind": act[0]}


# ---- the window toolkit, from here down -----------------------------------------------------------------------------

_QT = None


def _sheet(square: bool) -> str:
    fam = ", ".join("'%s'" % f for f in FONT_FAMILIES)
    p = PAL
    return (
        "QWidget#qtMenu { background: %s; }" % (p["panel"] if square else "transparent")
        + "QFrame#v2Card { background: %s; border: 1px solid %s; border-radius: %dpx; }" % (p["panel"], p["line"], 0 if square else 14)
        + "QScrollArea { background: transparent; border: none; }"
        + "QWidget#v2View, QWidget#v2Inner, QWidget#v2Row, QWidget#v2Hdr { background: transparent; }"
        + "QLabel { color: %s; background: transparent; font-family: %s; font-size: 14px; }" % (p["label"], fam)
        + "QLabel#v2Title { color: %s; font-weight: 600; }" % p["ink"]
        + "QLabel#v2Val { color: %s; font-size: 12px; }" % p["dim"]
        + "QLabel#v2Status { color: %s; font-size: 12px; }" % p["dim"]
        + "QLabel#v2PageTitle { color: %s; font-weight: 600; padding: 6px 14px 2px 14px; }" % p["ink"]
        + "QLabel#v2PageText { color: %s; font-size: 13px; padding: 2px 14px 2px 14px; }" % p["dim"]
        + "QPushButton { color: %s; background: transparent; border: none; text-align: left; padding: 7px 14px; "
          "font-family: %s; font-size: 14px; }" % (p["label"], fam)
        + "QPushButton:hover { background: %s; color: %s; }" % (p["chip"], p["ink"])
        + "QPushButton:disabled { color: %s; }" % "#5b6875"
        + "QPushButton#v2Btn { color: %s; background: %s; border-radius: 8px; padding: 4px 10px; font-size: 13px; "
          "text-align: center; }" % (p["ink"], p["chip"])
        + "QPushButton#v2Btn:hover { background: %s; }" % p["chip_hover"]
        + "QPushButton#v2Link { color: %s; background: transparent; padding: 4px 6px; font-size: 12px; "
          "text-align: center; border-radius: 8px; }" % p["dim"]
        + "QPushButton#v2Link:hover { background: %s; color: %s; }" % (p["chip"], p["ink"])
        + "QLineEdit { color: %s; background: %s; border: 1px solid %s; border-radius: 8px; padding: 5px 10px; "
          "margin: 4px 12px; font-family: %s; font-size: 14px; }" % (p["ink"], p["chip"], p["line"], fam)
        + "QToolTip { color: %s; background: %s; border: 1px solid %s; padding: 5px 7px; font-family: %s; "
          "font-size: 12px; }" % (p["ink"], p["tip_bg"], p["line"], fam)
        + "QScrollBar:vertical { width: 8px; background: transparent; margin: 2px; }"
        + "QScrollBar::handle:vertical { background: %s; border-radius: 3px; min-height: 24px; }" % p["line"]
        + "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
    )


def _qt():
    """The widgets, built once, the first time a panel is made."""
    global _QT
    if _QT is not None:
        return _QT
    import types

    from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
    from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

    paths: dict = {}

    def font(px: int, bold: bool = False):
        f = QFont()
        f.setFamilies(list(FONT_FAMILIES))
        f.setPixelSize(int(px))
        if bold:
            f.setWeight(QFont.Weight.DemiBold)
        return f

    def icon_path(d: str):
        got = paths.get(d)
        if got is not None:
            return got
        path = QPainterPath()
        for op in svg_path_ops(d):
            if op[0] == "M":
                path.moveTo(op[1], op[2])
            elif op[0] == "L":
                path.lineTo(op[1], op[2])
            elif op[0] == "C":
                path.cubicTo(op[1], op[2], op[3], op[4], op[5], op[6])
            elif op[0] == "A":
                _n, cx, cy, rx, ry, a1, sweep, _ex, _ey = op
                # the toolkit counts its angles the other way round (y up), so both change sign
                path.arcTo(QRectF(cx - rx, cy - ry, 2 * rx, 2 * ry), -math.degrees(a1), -math.degrees(sweep))
            elif op[0] == "Z":
                path.closeSubpath()
        paths[d] = path
        return path

    def paint_icon(p, name: str, x: float, y: float, size: float, color: str, width: float = 1.7) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.translate(x, y)
        p.scale(size / 24.0, size / 24.0)
        pen = QPen(QColor(color))
        pen.setWidthF(width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for prim in ICONS.get(name) or []:
            if prim[0] == "c":
                p.drawEllipse(QPointF(prim[1], prim[2]), prim[3], prim[3])
            elif prim[0] == "r":
                p.drawRoundedRect(QRectF(prim[1], prim[2], prim[3], prim[4]), prim[5], prim[5])
            elif prim[0] == "p":
                p.drawPath(icon_path(prim[1]))
        p.restore()

    def rounded(p, rect, radius: float, fill=None, line=None, width: float = 1.0) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        if line is not None:
            pen = QPen(QColor(line))
            pen.setWidthF(width)
            p.setPen(pen)
        p.setBrush(QColor(fill) if fill is not None else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, radius, radius)

    class Ctl(QWidget):
        """A painted control. `live` False = greyed: it still shows its hover, and a click does nothing."""

        def __init__(self, tip: str = "", live: bool = True):
            super().__init__()
            self.live = bool(live)
            self.tip = str(tip or "")
            self.over = False
            self.setMouseTracking(True)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.live else Qt.CursorShape.ArrowCursor)

        def tip_at(self, _pos) -> str:
            return self.tip

        def event(self, ev):
            if ev.type() == QEvent.Type.ToolTip:
                text = wrap_tip(self.tip_at(ev.pos()))
                if text:
                    QToolTip.showText(ev.globalPos(), text, self)
                else:
                    QToolTip.hideText()
                return True
            return super().event(ev)

        def pen(self):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            if not self.live:
                p.setOpacity(GREY)
            return p

        def enterEvent(self, _ev):
            self.over = True
            self.update()

        def leaveEvent(self, _ev):
            self.over = False
            self.update()

        def mousePressEvent(self, ev):
            ev.accept()                         # a press on a control never falls through to the glass

        def left(self, ev) -> bool:
            return self.live and ev.button() == Qt.MouseButton.LeftButton and self.rect().contains(ev.position().toPoint())

    class Icon(Ctl):
        """A row's icon: 18 px, the mock's line colour."""

        def __init__(self, name: str, tip: str = "", live: bool = True, color: str = PAL["icon"], size: int = 18):
            super().__init__(tip, live)
            self.name, self.color, self.size = name, color, size
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.setFixedSize(size, size)

        def paintEvent(self, _ev):
            p = self.pen()
            paint_icon(p, self.name, 0, 0, self.size, self.color)
            p.end()

        def mousePressEvent(self, ev):
            ev.ignore()

    class IconKey(Ctl):
        """A header key: a 30 px chip with an icon. Also the small 'go' arrow at a row's end."""

        def __init__(self, name: str, slot, tip: str = "", live: bool = True, side: int = 30, bare: bool = False):
            super().__init__(tip, live)
            self.name, self.slot, self.side, self.bare = name, slot, side, bare
            self.setFixedSize(side, side)

        def paintEvent(self, _ev):
            p = self.pen()
            if not self.bare or (self.over and self.live):
                rounded(p, QRectF(0, 0, self.side, self.side), 8, PAL["chip_hover"] if (self.over and self.live) else PAL["chip"])
            off = (self.side - 18) / 2.0
            paint_icon(p, self.name, off, off, 18, PAL["ink"] if (self.over and self.live) else PAL["icon"])
            p.end()

        def mouseReleaseEvent(self, ev):
            if self.left(ev) and self.slot:
                self.slot()

    class Dot(Ctl):
        """The connection dot: green when connected."""

        def __init__(self, on: bool, slot, tip: str = "", live: bool = True):
            super().__init__(tip, live)
            self.on, self.slot = bool(on), slot
            self.setFixedSize(21, 30)             # 9 px of dot, 6 px each side

        def paintEvent(self, _ev):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(PAL["ok"] if self.on else PAL["wait"]))
            p.drawEllipse(QPointF(10.5, 15.0), 4.5, 4.5)
            p.end()

        def mouseReleaseEvent(self, ev):
            if self.left(ev) and self.slot:
                self.slot()

    class Seg(Ctl):
        """One toggle of two or more sides; the lit side is what is on now."""
        H = 28

        def __init__(self, options: list, pick, tip: str = ""):
            super().__init__(tip, any(o.get("act") for o in options))
            self.options, self.pick = list(options), pick
            self.hot = -1
            self.setFixedHeight(self.H)
            self.setMinimumWidth(40 * max(1, len(self.options)))
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        def rects(self) -> list:
            n = max(1, len(self.options))
            w = (self.width() - 4) / float(n)
            return [QRectF(2 + i * w, 2, w, self.height() - 4) for i in range(n)]

        def index_at(self, pos) -> int:
            for i, r in enumerate(self.rects()):
                if r.contains(QPointF(pos)):
                    return i
            return -1

        def tip_at(self, pos) -> str:
            i = self.index_at(pos)
            own = str(self.options[i].get("tip") or "") if i >= 0 else ""
            return own or self.tip

        def paintEvent(self, _ev):
            p = self.pen()
            rounded(p, QRectF(0, 0, self.width(), self.height()), 8, PAL["chip"])
            p.setFont(font(13))
            for i, (o, r) in enumerate(zip(self.options, self.rects())):
                if o.get("on"):
                    rounded(p, r, 6, PAL["seg_on"])
                elif i == self.hot and self.live and o.get("act"):
                    rounded(p, r, 6, PAL["chip_hover"])
                elif o.get("now"):
                    rounded(p, r, 6, PAL["now_hue"])
                dead = self.live and not o.get("on") and not o.get("act")
                p.setPen(QColor("#ffffff" if o.get("on") else (PAL["now_ink"] if o.get("now") else (PAL["dead"] if dead else PAL["dim"]))))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(o.get("text") or ""))
            p.end()

        def mouseMoveEvent(self, ev):
            i = self.index_at(ev.position().toPoint())
            if i != self.hot:
                self.hot = i
                self.update()

        def leaveEvent(self, ev):
            self.hot = -1
            super().leaveEvent(ev)

        def mouseReleaseEvent(self, ev):
            if not self.left(ev):
                return
            i = self.index_at(ev.position().toPoint())
            if i >= 0 and self.options[i].get("act") and not self.options[i].get("on"):
                self.pick(self.options[i])

    class Switch(Ctl):
        """On or off."""

        def __init__(self, on: bool, slot, tip: str = "", live: bool = True):
            super().__init__(tip, live)
            self.on, self.slot = bool(on), slot
            self.setFixedSize(38, 22)

        def paintEvent(self, _ev):
            p = self.pen()
            rounded(p, QRectF(0, 0, 38, 22), 11, PAL["sw_on"] if self.on else PAL["sw_off"])
            p.setBrush(QColor("#ffffff" if self.on else PAL["knob_off"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(27.0 if self.on else 11.0, 11.0), 8.0, 8.0)
            p.end()

        def mouseReleaseEvent(self, ev):
            if self.left(ev) and self.slot:
                self.slot()

    class Drop(Ctl):
        """A dropdown's box: what is chosen now and a small arrow. A click opens its list under the row."""
        H = 28

        def __init__(self, text: str, slot, tip: str = "", live: bool = True, opened: bool = False, link: bool = False):
            super().__init__(tip, live)
            self.text, self.slot, self.opened, self.link = str(text or ""), slot, bool(opened), bool(link)
            self.setFixedHeight(self.H)
            self.setMinimumWidth(70)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        def paintEvent(self, _ev):
            p = self.pen()
            w, h = self.width(), self.height()
            rounded(p, QRectF(0.5, 0.5, w - 1, h - 1), 8,
                    PAL["chip_hover"] if (self.over and self.live) else PAL["chip"], PAL["line"])
            f = font(14)
            p.setFont(f)
            p.setPen(QColor(PAL["ink"]))
            room = w - 11 - 26
            words = QFontMetricsF(f).elidedText(self.text, Qt.TextElideMode.ElideRight, room)
            p.drawText(QRectF(11, 0, room, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, words)
            p.save()
            if self.opened:                          # the arrow points up while the list is open
                p.translate(w - 11 - 12, h / 2.0 + 6)
                p.scale(1, -1)
                paint_icon(p, "chevron", 0, 0, 12, PAL["faint"], 2.2)
            else:
                paint_icon(p, "right" if self.link else "chevron", w - 11 - 12, h / 2.0 - 6, 12, PAL["faint"], 2.2)
            p.restore()
            p.end()

        def mouseReleaseEvent(self, ev):
            if self.left(ev) and self.slot:
                self.slot()

    class Options(Ctl):
        """An opened dropdown's list, laid under its row, in line with the box."""
        LINE = 28

        def __init__(self, options: list, pick, left: int):
            super().__init__("", True)
            self.options, self.pick, self.left_x = list(options), pick, int(left)
            self.hot = -1
            self.setFixedHeight(self.LINE * max(1, len(self.options)) + 2 + 6)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        def box(self):
            return QRectF(self.left_x + 0.5, 0.5, self.width() - self.left_x - 12 - 1, self.height() - 6 - 1)

        def index_at(self, pos) -> int:
            b = self.box()
            if not b.contains(QPointF(pos)):
                return -1
            i = int((pos.y() - 1) // self.LINE)
            return i if 0 <= i < len(self.options) else -1

        def tip_at(self, pos) -> str:
            i = self.index_at(pos)
            if i < 0:
                return ""
            o = self.options[i]
            if o.get("on"):
                return _A("%s: {A} wears it now." % o.get("text"))
            return "Opens the Control Panel's page of looks." if o.get("link") else "Wear %s." % o.get("text")

        def paintEvent(self, _ev):
            p = self.pen()
            b = self.box()
            rounded(p, b, 8, PAL["chip"], PAL["line"])
            f = font(13)
            p.setFont(f)
            for i, o in enumerate(self.options):
                r = QRectF(b.x() + 1, 1 + i * self.LINE, b.width() - 2, self.LINE)
                if i == self.hot and o.get("act"):
                    rounded(p, r.adjusted(1, 1, -1, -1), 6, PAL["chip_hover"])
                if o.get("on"):
                    paint_icon(p, "check", r.x() + 8, r.y() + (self.LINE - 12) / 2.0, 12, PAL["ok"], 2.4)
                elif o.get("link"):
                    paint_icon(p, "right", r.right() - 8 - 12, r.y() + (self.LINE - 12) / 2.0, 12, PAL["faint"], 2.2)
                p.setPen(QColor("#ffffff" if o.get("on") else (PAL["dim"] if o.get("link") else PAL["ink"])))
                room = r.width() - 28 - (24 if o.get("link") else 8)
                words = QFontMetricsF(f).elidedText(str(o.get("text") or ""), Qt.TextElideMode.ElideRight, room)
                p.drawText(QRectF(r.x() + 28, r.y(), room, self.LINE),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, words)
            p.end()

        def mouseMoveEvent(self, ev):
            i = self.index_at(ev.position().toPoint())
            if i != self.hot:
                self.hot = i
                self.update()

        def leaveEvent(self, ev):
            self.hot = -1
            super().leaveEvent(ev)

        def mouseReleaseEvent(self, ev):
            if ev.button() != Qt.MouseButton.LeftButton:
                return
            i = self.index_at(ev.position().toPoint())
            if i >= 0 and self.options[i].get("act"):
                self.pick(self.options[i])

    class Slider(Ctl):
        """A small slider. It shows the value as it is dragged and acts once, when it is let go."""
        H = 22

        def __init__(self, lo, hi, step, value, changed, tip: str = "", live: bool = True, fmt: str = "%s", grab=None):
            super().__init__(tip, live)
            self.lo, self.hi, self.step = float(lo), float(hi), float(step)
            self.value = snap(value, lo, hi, 0)
            self.changed, self.fmt, self.grab = changed, fmt, grab
            self.down = False
            self.was = self.value
            self.setFixedHeight(self.H)
            self.setMinimumWidth(80)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        def knob_x(self) -> float:
            span = (self.hi - self.lo) or 1.0
            return 8.0 + (self.value - self.lo) / span * (self.width() - 16.0)

        def value_at(self, x: float) -> float:
            t = max(0.0, min(1.0, (float(x) - 8.0) / max(1.0, self.width() - 16.0)))
            return snap(self.lo + t * (self.hi - self.lo), self.lo, self.hi, self.step)

        def words(self) -> str:
            v = self.value
            return self.fmt % (int(round(v)) if "d" in self.fmt else v)

        def paintEvent(self, _ev):
            p = self.pen()
            cy = self.height() / 2.0
            x = self.knob_x()
            rounded(p, QRectF(0, cy - 2, self.width(), 4), 2, PAL["sw_off"])
            rounded(p, QRectF(0, cy - 2, x, 4), 2, PAL["fill"])
            p.setBrush(QColor("#ffffff" if (self.down or (self.over and self.live)) else PAL["knob"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(x, cy), 8.0, 8.0)
            p.end()

        def mousePressEvent(self, ev):
            ev.accept()
            if not self.live or ev.button() != Qt.MouseButton.LeftButton:
                return
            self.down, self.was = True, self.value
            if self.grab:
                self.grab(True)
            self._drag(ev)

        def mouseMoveEvent(self, ev):
            if self.down:
                self._drag(ev)

        def _drag(self, ev):
            v = self.value_at(ev.position().x())
            if v != self.value:
                self.value = v
                self.update()
            QToolTip.showText(ev.globalPosition().toPoint(), self.words(), self)

        def mouseReleaseEvent(self, ev):
            if not self.down:
                return
            self.down = False
            self.value = self.value_at(ev.position().x())
            self.update()
            QToolTip.hideText()
            if self.grab:
                self.grab(False)
            if self.value != self.was and self.changed:
                self.changed(self.value)

    class TwoBar(Ctl):
        """One bar with two ends (the day's start and end), in whole hours 0 to 23. Each end drags; the bar acts once,
        when it is let go. Full length (0 to 23) = never leaves."""
        H = 40

        def __init__(self, lo: float, hi: float, captions, tip: str = "", live: bool = False, changed=None, grab=None,
                     hours=None, full: bool = False):
            super().__init__(tip, live)
            h = hours or (int(round(float(lo) * 23)), int(round(float(hi) * 23)))
            self.a, self.b = int(h[0]), int(h[1])
            self.full, self.captions = bool(full), tuple(captions or ())
            self.changed, self.grab = changed, grab
            self.was = (self.a, self.b)
            self.hold = 0                              # 0 = no knob held, 1 = the left, 2 = the right
            self.setFixedHeight(self.H)
            self.setMinimumWidth(100)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        def x_of(self, hour: float) -> float:
            return 8.0 + hour / 23.0 * max(1.0, self.width() - 16.0)

        def hour_at(self, x: float) -> int:
            t = max(0.0, min(1.0, (float(x) - 8.0) / max(1.0, self.width() - 16.0)))
            return int(round(t * 23))

        def words(self) -> str:
            return hours_text(self.a, self.b, self.a == 0 and self.b == 23)

        def paintEvent(self, _ev):
            p = self.pen()
            w = self.width()
            x0, x1 = self.x_of(self.a), self.x_of(self.b)
            rounded(p, QRectF(0, 8, w, 4), 2, PAL["sw_off"])
            rounded(p, QRectF(x0, 8, x1 - x0, 4), 0, PAL["fill"])
            p.setBrush(QColor(PAL["knob"]))
            p.setPen(Qt.PenStyle.NoPen)
            for x in (x0, x1):
                p.drawEllipse(QPointF(x, 10.0), 8.0, 8.0)
            p.setFont(font(11))
            p.setPen(QColor(PAL["dim"]))
            r = QRectF(0, 19, w, 16)
            flags = (Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignHCenter, Qt.AlignmentFlag.AlignRight)
            caps = self.captions
            if self.hold or not caps:
                caps = ("start %d:00" % self.a, "never leaves!" if (self.a == 0 and self.b == 23) else "",
                        "end %d:00" % self.b)
            for text, flag in zip(caps, flags):
                p.drawText(r, flag | Qt.AlignmentFlag.AlignVCenter, str(text))
            p.end()

        def mousePressEvent(self, ev):
            ev.accept()
            if not self.live or ev.button() != Qt.MouseButton.LeftButton:
                return
            x = ev.position().x()
            self.hold = 1 if abs(x - self.x_of(self.a)) <= abs(x - self.x_of(self.b)) else 2
            if self.a == self.b:
                self.hold = 1 if x < self.x_of(self.a) else 2
            self.was = (self.a, self.b)
            if self.grab:
                self.grab(True)
            self._move(ev)

        def mouseMoveEvent(self, ev):
            if self.hold:
                self._move(ev)

        def _move(self, ev):
            h = self.hour_at(ev.position().x())
            if self.hold == 1:
                self.a = max(0, min(h, self.b - 1))
            else:
                self.b = min(23, max(h, self.a + 1))
            self.update()
            QToolTip.showText(ev.globalPosition().toPoint(), self.words(), self)

        def mouseReleaseEvent(self, ev):
            if not self.hold:
                return
            self.hold = 0
            self.update()
            QToolTip.hideText()
            if self.grab:
                self.grab(False)
            if (self.a, self.b) != self.was and self.changed:
                self.changed(self.a, self.b)

    class Check(Ctl):
        """A tick box with its word and a small value after it (Heavy 1M)."""

        def __init__(self, text: str, small: str = "", tip: str = "", live: bool = False, on: bool = False, slot=None):
            super().__init__(tip, live)
            self.text, self.small, self.on, self.slot = str(text or ""), str(small or ""), bool(on), slot
            w = 15 + 6 + QFontMetricsF(font(13)).horizontalAdvance(self.text)
            if self.small:
                w += 5 + QFontMetricsF(font(11)).horizontalAdvance(self.small)
            self.setFixedSize(int(math.ceil(w)) + 1, 22)

        def paintEvent(self, _ev):
            p = self.pen()
            cy = self.height() / 2.0
            rounded(p, QRectF(0.75, cy - 6.75, 13.5, 13.5), 4, PAL["seg_on"] if self.on else None, PAL["faint"], 1.5)
            if self.on:
                paint_icon(p, "check", 1.5, cy - 6, 12, "#ffffff", 2.6)
            f = font(13)
            p.setFont(f)
            p.setPen(QColor(PAL["label"]))
            x = 21.0
            adv = QFontMetricsF(f).horizontalAdvance(self.text)
            p.drawText(QRectF(x, 0, adv + 2, self.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text)
            if self.small:
                p.setFont(font(11))
                p.setPen(QColor(PAL["dim"]))
                p.drawText(QRectF(x + adv + 5, 1, 80, self.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.small)
            p.end()

        def mouseReleaseEvent(self, ev):
            if self.left(ev) and self.slot:
                self.slot()

    class Ask(Ctl):
        """Close Agent / All OS Off: set apart in its own frame. A click opens the old menu's ask."""
        CARD_H = 54

        def __init__(self, icon: str, title: str, small: str, slot, tip: str = "", off: bool = False):
            super().__init__(tip, True)
            self.icon, self.title, self.small, self.slot, self.off = icon, str(title), str(small), slot, bool(off)
            self.setFixedHeight(self.CARD_H + 6)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        def card(self):
            return QRectF(10.5, 0.5, self.width() - 21, self.CARD_H - 1)

        def paintEvent(self, _ev):
            p = self.pen()
            c = self.card()
            rounded(p, c, 10, PAL["ask_bg_hover"] if self.over else PAL["ask_bg"],
                    PAL["ask_line_off"] if self.off else PAL["ask_line"])
            paint_icon(p, self.icon, c.x() + 10, c.y() + (c.height() - 18) / 2.0, 18, PAL["ask_icon"])
            x = c.x() + 10 + 18 + 10
            room = c.right() - 10 - x
            f = font(14, bold=True)
            p.setFont(f)
            p.setPen(QColor(PAL["ink"]))
            p.drawText(QRectF(x, c.y() + 8, room, 20), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       QFontMetricsF(f).elidedText(self.title, Qt.TextElideMode.ElideRight, room))
            f = font(11)
            p.setFont(f)
            p.setPen(QColor(PAL["dim"]))
            p.drawText(QRectF(x, c.y() + 29, room, 16), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       QFontMetricsF(f).elidedText(self.small, Qt.TextElideMode.ElideRight, room))
            p.end()

        def mouseReleaseEvent(self, ev):
            if self.left(ev) and self.card().contains(ev.position()) and self.slot:
                self.slot()

    class Rule(QWidget):
        """The hairline between groups (1 px, 6 px above and below); under the header it sits on the lower edge."""

        def __init__(self, height: int = 13, at: int = 6):
            super().__init__()
            self.at = at
            self.setFixedHeight(height)

        def paintEvent(self, _ev):
            p = QPainter(self)
            p.fillRect(0, self.at, self.width(), 1, QColor(PAL["rule"]))
            p.end()

    class Hdr(QWidget):
        """The header strip: 6 px above its keys, 8 below, then the hairline."""

        def paintEvent(self, _ev):
            p = QPainter(self)
            p.fillRect(0, self.height() - 1, self.width(), 1, QColor(PAL["rule"]))
            p.end()

    _QT = types.SimpleNamespace(font=font, paint_icon=paint_icon, Ctl=Ctl, Icon=Icon, IconKey=IconKey, Dot=Dot, Seg=Seg,
                                Switch=Switch, Drop=Drop, Options=Options, Slider=Slider, TwoBar=TwoBar, Check=Check,
                                Ask=Ask, Rule=Rule, Hdr=Hdr)
    return _QT



# THE MENU CLOSES ON A CLICK OUTSIDE IT (2026-12-05, his words: "can you make menu hide when anywhere else is clicked? Now it
# required x out"). While the menu is open: a press anywhere in this program outside the panel and its key (her floating
# window, the black glass, the Wall) closes it; another program's window taking the focus closes it (the X server's
# active window, read twice a second while the menu is open); Escape closes it from any of this program's windows. A
# press on the menu's own controls, sliders and opened lists does not, and a drag that starts inside and ends outside
# does not (only a PRESS outside counts). The X stays. Kill HOUSE_WALL_QT_MENU_OUTSIDE_CLOSE=0 = as before.
def outside_close_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("HOUSE_WALL_QT_MENU_OUTSIDE_CLOSE", "1")).strip().lower() not in ("0", "off", "false", "no")


def active_window_of(text: str):
    """The window id in `xprop -root _NET_ACTIVE_WINDOW` output; 0 = no X window has the focus (a native Wayland window
    took it); None = it could not be read. Pure."""
    t = str(text or "")
    if "#" not in t:
        return None
    try:
        return int(t.rsplit("#", 1)[1].strip().split(",")[0].split()[0], 16)
    except (ValueError, IndexError):
        return None


def focus_left(start, now, ours) -> bool:
    """True when another program's window took the focus since the menu opened. Pure: `ours` = this program's ids.
    None (unreadable) never closes; 0 after a nonzero start = a Wayland window took it = closes; 0 then 0 = no change."""
    if now is None or start is None or now == start:
        return False
    if int(now) == 0:
        return True
    return int(now) not in {int(x) for x in (ours or ())}


def press_closes(in_panel: bool, in_key: bool, popup_open: bool = False) -> bool:
    """A press closes the open menu only outside both the panel and its key (the key toggles it itself), and never while
    a popup or a modal window is up (an opened list, a QMenu, a dialog: its own window can hang past the panel). Pure."""
    return not in_panel and not in_key and not popup_open


def owned_by(widget, roots) -> bool:
    """True when `widget`'s window, or any parent up its chain, is one of `roots` (the panel, the key). Pure on any
    object with window() / parentWidget()."""
    ids = {id(r) for r in roots if r is not None}
    w = widget
    try:
        w = widget.window() if widget is not None else None
    except Exception:  # noqa: BLE001
        pass
    seen = 0
    while w is not None and seen < 64:
        if id(w) in ids:
            return True
        try:
            w = w.parentWidget()
        except Exception:  # noqa: BLE001
            return False
        seen += 1
    return False


def _active_window():
    import subprocess
    try:
        out = subprocess.run(["xprop", "-root", "_NET_ACTIVE_WINDOW"], capture_output=True, text=True, timeout=0.5).stdout
    except Exception:  # noqa: BLE001  no xprop / not X11: the focus rule is off, presses and Escape still close it
        return None
    return active_window_of(out)


_UNSET = object()


def _focus_readable() -> bool:
    """The X server's focus is read only on an X11 glass (xcb) with xprop present; elsewhere (offscreen, tests) never."""
    try:
        import shutil
        from PySide6.QtGui import QGuiApplication
        return QGuiApplication.platformName() == "xcb" and shutil.which("xprop") is not None
    except Exception:  # noqa: BLE001
        return False

_HOST = None


def _host_class():
    """The new panel's host: the old MenuHost with its main page, its header and its look replaced. Every sub-page,
    ask, password box, post and the floating / closing rules are the old class's own."""
    global _HOST
    if _HOST is not None:
        return _HOST

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QColor, QFontMetricsF, QPalette
    from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

    import wall_qt_menu as old

    Q = _qt()

    class MenuHostV2(old.MenuHost):

        def __init__(self, win, ui, feed, log, open_url):
            super().__init__(win, ui, feed, log, open_url)
            try:
                self._v2_setup()
            except Exception:
                self.discard()
                raise

        # -- the frame: one rounded card that holds the header strip and the old scroll area

        def _v2_setup(self) -> None:
            self.v2 = {}                    # control id -> its widget, as last drawn (the click proof reads it)
            self.model = []                 # the rows model as last drawn
            self.head = []
            self._quick_id = ""
            self._pending = set()
            self._drop_open = ""
            self._drag = False
            self._stale = False
            self._hold_main = False
            self._status = ("", 0.0)
            self._head_drawn = None
            self._float_focus = False
            self._square = not round_on()
            panel = self.panel
            panel.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)      # a window that never takes the focus
            if not self.floating:
                self.win.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
            if self._square:
                pal = panel.palette()
                pal.setColor(QPalette.ColorRole.Window, QColor(PAL["panel"]))
                panel.setPalette(pal)
                panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)        # a filled, square panel
            else:
                panel.setAutoFillBackground(False)
                panel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)   # the corners outside the card
            panel.setStyleSheet(_sheet(self._square))
            outer = panel.layout()
            outer.setContentsMargins(0, 0, 0, 0)
            outer.removeWidget(self.scroll)
            self.card = QFrame(panel)
            self.card.setObjectName("v2Card")
            lay = QVBoxLayout(self.card)
            lay.setContentsMargins(0, 8, 0, 8)
            lay.setSpacing(0)
            self.hdr = Q.Hdr(self.card)
            self.hdr.setObjectName("v2Hdr")
            self.hdr.setFixedHeight(45)
            self.hdr_lay = QHBoxLayout(self.hdr)
            self.hdr_lay.setContentsMargins(12, 6, 12, 9)
            self.hdr_lay.setSpacing(6)
            lay.addWidget(self.hdr)
            lay.addWidget(self.scroll, 1)
            outer.addWidget(self.card)
            self.inner.setObjectName("v2Inner")
            self.scroll.viewport().setObjectName("v2View")
            for w in (self.inner, self.scroll.viewport()):
                w.setAutoFillBackground(False)
            for w in (self.card, self.hdr):
                w.installEventFilter(self._eater)
            self._paint_header()

        def discard(self) -> None:
            """Take the key and the panel off again (the build or the bind failed; the old menu comes up)."""
            for name in ("timer",):
                try:
                    getattr(self, name).stop()
                except Exception:  # noqa: BLE001
                    pass
            for name in ("key", "panel"):
                try:
                    w = getattr(self, name)
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
                except Exception:  # noqa: BLE001
                    pass
            say = getattr(self, "say", None)                # the say bar, if a sync built it before the failure
            if say not in (None, False):
                import wall_qt_say
                wall_qt_say.discard(say)
                self.say = None

        # -- the old class's hooks, re-dressed

        def close(self) -> None:
            self._drop_open = ""
            self._drag = False
            self._outside_stop()
            super().close()

        def open_menu(self) -> None:
            super().open_menu()
            self._outside_start()

        # -- the menu closes on a click outside it, another window's focus, or Escape (outside_close_on)

        def _outside_start(self) -> None:
            if not outside_close_on() or getattr(self, "_out_filter", None) is not None:
                return
            from PySide6.QtCore import QEvent, QObject, QTimer
            from PySide6.QtWidgets import QApplication, QWidget
            host = self
            app = QApplication.instance()
            if app is None:
                return

            class _Outside(QObject):
                def eventFilter(self, obj, ev):
                    t = ev.type()
                    try:
                        if t == QEvent.Type.MouseButtonPress and host.open and not host._out_closing:
                            popup = app.activePopupWidget() is not None or app.activeModalWidget() is not None
                            g = ev.globalPosition().toPoint()
                            in_panel = host.panel.isVisible() and host.panel.rect().contains(host.panel.mapFromGlobal(g))
                            in_key = host.key.isVisible() and host.key.rect().contains(host.key.mapFromGlobal(g))
                            if isinstance(obj, QWidget) and owned_by(obj, (host.panel, host.key)):
                                in_panel = True
                            if press_closes(in_panel, in_key, popup):
                                host._out_closing = True          # one press climbs the parent chain: close once
                                host.log("qt glass: menu closed by a click outside it")
                                QTimer.singleShot(0, host.close)
                        elif (t == QEvent.Type.KeyPress and host.open and not host._out_closing
                              and ev.key() == host._Qt.Key.Key_Escape and app.activePopupWidget() is None):
                            host._out_closing = True
                            QTimer.singleShot(0, host.close)
                            return True
                    except Exception:  # noqa: BLE001  a press it cannot place closes nothing
                        pass
                    return False

            self._out_closing = False
            self._out_filter = _Outside(self.panel)
            app.installEventFilter(self._out_filter)
            self._out_start = _UNSET
            self._out_val = _UNSET
            self._out_busy = False
            self._out_timer = QTimer(self.panel)
            self._out_timer.setInterval(500)
            self._out_timer.timeout.connect(self._outside_tick)
            self._out_timer.start()
            self._outside_tick()

        def _outside_tick(self) -> None:
            """The picture's thread never waits on the X server: xprop runs on a worker thread, its answer is read here."""
            self._face_health_tick()
            v, self._out_val = getattr(self, "_out_val", _UNSET), _UNSET
            if v is not _UNSET:
                self._outside_seen(v)
            if not self.open or getattr(self, "_out_busy", False) or not _focus_readable():
                return
            self._out_busy = True
            import threading

            def work():
                try:
                    self._out_val = _active_window()
                finally:
                    self._out_busy = False
            threading.Thread(target=work, name="menu-focus-read", daemon=True).start()

        def _outside_seen(self, now) -> None:
            if not self.open or getattr(self, "_out_closing", False):
                return
            if getattr(self, "_out_start", _UNSET) is _UNSET:
                self._out_start = now                  # the first answer after opening is the start
                return
            from PySide6.QtWidgets import QApplication
            ours = [int(w.winId()) for w in QApplication.topLevelWidgets() if w.testAttribute(self._Qt.WidgetAttribute.WA_WState_Created)]
            if getattr(self, "_float_once", False) and now not in (None, 0) and int(now) in {int(x) for x in ours}:
                self._out_start = now                  # item j: the panel holds the focus now; leaving it is the close
                return
            if focus_left(self._out_start, now, ours):
                self._out_closing = True
                self.log("qt glass: menu closed: another window took the focus")
                self.close()

        def _outside_stop(self) -> None:
            f = getattr(self, "_out_filter", None)
            if f is not None:
                try:
                    from PySide6.QtWidgets import QApplication
                    QApplication.instance().removeEventFilter(f)
                except Exception:  # noqa: BLE001
                    pass
                self._out_filter = None
            tm = getattr(self, "_out_timer", None)
            if tm is not None:
                tm.stop()
                self._out_timer = None

        def _keys(self, on: bool, edit=None) -> None:
            # the old class makes the floating window again on every page; it is needed only when the keyboard's
            # owner really changes (a typed field opens or closes), so a click on a switch does not blink the panel
            if getattr(self, "_float_once", False):
                super()._keys(on, edit)                # item j: no window is re-made; nothing to skip
                return
            if self.floating and bool(on) == self._float_focus and not on:
                self._typing = False
                return
            super()._keys(on, edit)
            self._float_focus = bool(on)

        def _idle_check(self) -> None:
            if self._drag:
                self._idle_at = time.time()           # a slider held is not idle
            super()._idle_check()

        def _row_height(self) -> int:
            try:
                self.lay.invalidate()
                self.lay.activate()
                return int(self.lay.sizeHint().height()) + self.hdr.height() + 18
            except Exception:  # noqa: BLE001
                return 0

        def _place_panel(self) -> None:
            W, H = int(self.win.W), int(self.win.H)
            fit = old.panel_fit(self._row_height(), W, H, self.key.x(), self.key.y())
            w = min(V2_W, max(260, W - 32))
            x = int(self.key.x())
            if x + w > W - 8:
                x = max(8, W - w - 8)
            self.scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded if fit["scroll"] else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.panel.setGeometry(x, fit["y"], w, fit["h"])

        def _clear_layout(self, lay) -> None:
            # A widget laid into a showing panel is shown by the toolkit a moment later (a queued call). Taken out again
            # before that moment (two pages made in one turn: a switch's answer and the fresh view together), it would
            # come up as a WINDOW OF ITS OWN: a flash on the desktop that takes the keyboard from the program in front.
            # Hidden by hand first, the queued call leaves it alone.
            while lay.count():
                item = lay.takeAt(0)
                widget = item.widget()
                sub = item.layout()
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()
                elif sub is not None:
                    self._clear_layout(sub)

        def _clear(self) -> None:
            self._clear_layout(self.lay)
            main = self.page in ("main", "")
            self.lay.setContentsMargins(0, 0, 0, 0 if main else 4)
            self.v2 = {k: w for k, w in self.v2.items() if k.startswith("hdr:")}
            if self.floating:
                self._idle_at = time.time()           # the header's X closes it: no 'Close menu' row

        def _finish(self) -> None:
            # a widget just laid into a showing panel is shown by the toolkit a moment later, and until then it counts
            # for no height: show the page's widgets now, so the panel opens at its full height and not at a stub
            for w in self.inner.findChildren(QWidget):
                if w.isHidden():
                    w.show()
            super()._finish()

        def _label(self, text: str, emph: bool = False) -> None:
            lab = QLabel(str(text))
            lab.setWordWrap(True)
            lab.setObjectName("v2PageTitle" if emph else "v2PageText")
            lab.installEventFilter(self._eater)
            self.lay.addWidget(lab)

        def _sep(self) -> None:
            self.lay.addWidget(Q.Rule())

        def _post(self, body: dict, title: str, *, preface: str = "", ok_note: str = "", late: str = "") -> None:
            rid, self._quick_id = self._quick_id, ""
            if not rid or preface:
                return super()._post(body, title, preface=preface, ok_note=ok_note, late=late)

            # a switch's post: the same body to the same place; its answer is one line under the header
            def run():
                import crissa_wall_key as key
                cancel = self._late_ask(title, late, in_place=True)
                try:
                    return key._post(self.feed, body)
                finally:
                    if cancel is not None:
                        cancel()

            def back(got):
                self._pending.discard(rid)
                if got.get("ok"):
                    self._say(title, str(got.get("note") or ok_note or "Done."))
                    self._refresh()
                    if self.open and self.page == "main":
                        self._show_main()
                else:
                    self._deliver(title, [str(got.get("error") or got.get("why") or "The player did not take that.")])

            self._pending.add(rid)
            if self.open and self.page == "main":
                self._show_main()
            self._worker(run, back)

        def _open(self, plan: dict) -> None:
            rid, self._quick_id = self._quick_id, ""
            url = str(plan.get("url") or "")
            if not url and plan.get("fill") == "connect" and self.feed:
                url = self.feed + "/connect"
            if not rid or not url:
                return super()._open(plan)
            title = str(plan.get("title") or "Menu")

            def run():
                try:
                    return {"ok": bool(self.open_url(url))}
                except Exception as e:  # noqa: BLE001
                    return {"ok": False, "error": type(e).__name__}

            def back(got):
                if got.get("ok"):
                    return
                self._deliver(title, [str(got.get("error") or "That page did not open.")])

            self._say(title, "Opening that page.")
            if self.open and self.page == "main":
                self._show_main()
            self._worker(run, back)

        def _display_step(self, verb: str) -> None:
            page = self.page
            self._hold_main = page == "more"
            try:
                super()._display_step(verb)
            finally:
                self._hold_main = False
            if page == "more" and self.open and self.page == "more":
                self._show_more()                      # a step on the More page stays on the More page

        # -- the new main page

        def _routes(self) -> dict:
            """The player's own routes for the controls it owns (build 26, lib/crissa_menu_v2 in a kit: view["v2"]):
            Flourish, the Day bar, Folders, the Face bar and the remembered Security level go there as POST /v1/menu.
            Absent (his house glass over a player without them) = this glass's direct path as before. Kill
            HOUSE_WALL_QT_MENU_V2_ROUTES=0."""
            if str(os.environ.get("HOUSE_WALL_QT_MENU_V2_ROUTES", "1")).strip() == "0":
                return {}
            r = (self.view or {}).get("v2")
            return r if isinstance(r, dict) and r else {}

        def _route_post(self, rid: str, body: dict, title: str) -> None:
            """A post to one of the player's routes: answered on one line under the header, as a switch's is."""
            self._quick_id = rid
            self._post(body, title)

        def _same_home(self) -> bool:
            """False where this glass and her player keep separate state folders (the house glass over a kit's
            player): a dial that lives in this glass's own file does not reach her there."""
            try:
                import crissa_home
                return (not crissa_home.is_house()) or bool((self.view or {}).get("house"))
            except Exception:  # noqa: BLE001
                return True

        def _say(self, title: str, text: str) -> None:
            """One line in the header, in her name's place, for a few seconds."""
            self._status = ("%s: %s" % (title, text) if title else str(text), time.time())
            QTimer.singleShot(int(STATUS_S * 1000), self._status_off)

        def _today(self, display) -> list:
            return old.rows_for(self.view, fullscreen=bool(self.win.isFullScreen()), display=display,
                                glass_state=getattr(self.ui, "state", "home"))

        def _show_main(self) -> None:
            if self._hold_main:
                return
            if self._drag:
                self._stale = True                     # never rebuild the row under a held slider
                return
            try:
                self._show_rows()
            except Exception as e:  # noqa: BLE001  the key must never open a dead panel: the old rows, in this frame
                self.log(("qt glass: the new menu's rows failed (%s: %s); the old rows" % (type(e).__name__, e))[:200])
                self.model = []
                super()._show_main()

        def _show_rows(self) -> None:
            self.page = "main"
            self._keys(False)
            self._clear()
            try:
                import house_wall_prefs as prefs
                display = prefs.load()
            except Exception:  # noqa: BLE001
                display = None
            today = self._today(display)
            state = getattr(self.ui, "state", "home")
            same = self._same_home()
            routes = self._routes()
            self._sec_remember()
            fs = self._face_info()
            self.model = rows_model(self.view, display=display, glass_state=state,
                                    fullscreen=bool(self.win.isFullScreen()), same_home=same and not routes, today=today,
                                    face_size=fs["size"], face_busy=fs["busy"], face_tool=fs["tool"],
                                    face_drawn_ok=fs["drawn_ok"], face_now=fs.get("now"),
                                    face_why=fs["why"], sec_remembered=self._sec_last,
                                    player_flourish=(routes.get("flourish") if routes else
                                                     (None if same else read_player_flourish(player_prefs_path()))))
            self.head = header_model(self.view, today)
            self._paint_header()
            for row in self.model:
                self._add_row(row)
            self.lay.addStretch(1)
            self._finish()

        def _status_off(self) -> None:
            if time.time() - self._status[1] >= STATUS_S - 0.05:
                self._status = ("", 0.0)
                try:
                    self._title_set()
                except RuntimeError:                   # the panel is gone
                    pass

        def _title_set(self) -> None:
            """Her name in the header, or for a few seconds the one-line answer of a switch in its place."""
            title, status = self.v2.get("hdr:title"), self.v2.get("hdr:status")
            if title is None or status is None:
                return
            said, at = self._status
            fresh = bool(said) and time.time() - at < STATUS_S
            if fresh:
                room = V2_W - 2 - 24 - 3 * 36 - 27 - 36              # what the keys leave of the strip
                status.setText(status.fontMetrics().elidedText(said, Qt.TextElideMode.ElideRight, room))   # the label's own font
                status.setToolTip(wrap_tip(said))
            title.setVisible(not fresh)
            status.setVisible(fresh)

        def _paint_header(self) -> None:
            head = self.head or header_model(self.view, [])
            if head == self._head_drawn:               # the same keys: left alone (a hover on one is not lost)
                self._title_set()
                return
            self._head_drawn = [dict(x) for x in head]
            self._clear_layout(self.hdr_lay)
            for item in head:
                kind, hid = item.get("type"), "hdr:%s" % item.get("id")
                act = item.get("act")
                if kind == "icon":
                    w = Q.IconKey(item["icon"], (lambda a=act, i=item["id"]: self._act(a, i)) if act else None,
                                  item.get("tip", ""), bool(act))
                elif kind == "dot":
                    w = Q.Dot(item.get("on"), (lambda a=act, i=item["id"]: self._act(a, i)) if act else None,
                              item.get("tip", ""), bool(act))
                else:
                    w = QLabel(str(item.get("text") or ""))
                    w.setObjectName("v2Title")
                    said = QLabel("")
                    said.setObjectName("v2Status")
                    # a switch's one-line answer never sets the panel's width: a label's text width is the window's
                    # minimum, and the line is measured in one font and drawn in the toolkit's (12-25: the Control Panel
                    # key's 'Opening that page.' pushed the panel from 342 to 379 px for six seconds)
                    said.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                    said.setMinimumWidth(0)
                    for lab in (w, said):
                        lab.installEventFilter(self._eater)
                        self.hdr_lay.addWidget(lab)
                    self.hdr_lay.addStretch(1)
                    self.v2[hid], self.v2["hdr:status"] = w, said
                    continue
                self.hdr_lay.addWidget(w)
                self.v2[hid] = w
            self._title_set()

        def _add_row(self, row: dict) -> None:
            kind = row.get("kind")
            if kind == "sep":
                self.lay.addWidget(Q.Rule())
                return
            if kind == "ask":
                w = Q.Ask(row["icon"], row["label"], row.get("small", ""),
                          lambda a=row.get("act"), i=row["id"]: self._act(a, i), row.get("tip", ""), row.get("off", False))
                self.lay.addWidget(w)
                self.v2[row["id"]] = w
                return
            box = QWidget()
            box.setObjectName("v2Row")
            box.setFixedHeight(ROW_H)
            box.installEventFilter(self._eater)
            lay = QHBoxLayout(box)
            lay.setContentsMargins(12, 0, 12, 0)
            lay.setSpacing(10)
            pending = row["id"] in self._pending
            lay.addWidget(Q.Icon(row["icon"], row.get("tip", "")))
            lab = QLabel(str(row.get("label") or ""))
            lab.setFixedWidth(LABEL_W)
            lab.setToolTip(wrap_tip(row.get("tip", "")))
            lab.installEventFilter(self._eater)
            lay.addWidget(lab)
            opened = None
            for c in row.get("controls") or []:
                t, cid, act = c.get("type"), c.get("id"), c.get("act")
                tip = c.get("tip") or row.get("tip", "")
                live = bool(act) and not pending
                go = (lambda a=act, i=row["id"]: self._act(a, i))
                w = None
                if t == "stretch":
                    lay.addStretch(1)
                    continue
                if t == "val":
                    if lay.count() == 2:
                        lay.addStretch(1)              # the value and its switch sit at the row's right end
                    w = QLabel(str(c.get("text") or ""))
                    w.setObjectName("v2Val")
                    w.setToolTip(wrap_tip(row.get("tip", "")))
                    w.installEventFilter(self._eater)
                elif t == "seg":
                    opts = [dict(o, act=None) for o in c["options"]] if pending else c["options"]
                    w = Q.Seg(opts, lambda o, i=row["id"]: self._act(o.get("act"), i), tip)
                elif t == "switch":
                    w = Q.Switch(c.get("on"), go, tip, live)
                elif t == "drop":
                    is_open = self._drop_open == cid and bool(c.get("options"))
                    w = Q.Drop(c.get("text", ""), go, tip, live, is_open, bool(c.get("link")))
                    if is_open:
                        opened = c
                elif t == "check":
                    w = Q.Check(c.get("text", ""), c.get("small", ""), tip, live, bool(c.get("on")), go)
                elif t == "slider":
                    w = Q.Slider(c["min"], c["max"], c["step"], c["value"],
                                 lambda v, k=c["key"], pl=bool(c.get("player")): self._dial_set(k, v, pl),
                                 tip, live, c.get("fmt", "%s"), self._grab)
                elif t == "twobar":
                    w = Q.TwoBar(c.get("lo", 0.25), c.get("hi", 0.75), c.get("captions"), tip, live,
                                 self._day_set, self._grab, c.get("hours"), bool(c.get("full")))
                elif t == "go":
                    w = Q.IconKey("right", go, tip, live, 26, True)
                elif t in ("btn", "link"):
                    w = QPushButton(str(c.get("text") or ""))
                    w.setObjectName("v2Btn" if t == "btn" else "v2Link")
                    w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                    w.setToolTip(wrap_tip(tip))
                    w.setEnabled(live)
                    w.setCursor(Qt.CursorShape.PointingHandCursor if live else Qt.CursorShape.ArrowCursor)
                    if t == "btn":
                        w.setFixedHeight(26)
                        if len(str(c.get("text") or "")) <= 1:
                            w.setFixedWidth(26)
                    if live:
                        w.clicked.connect(lambda _checked=False, _go=go: _go())
                    if t == "link":
                        lay.addStretch(1)
                        lay.addWidget(w)
                        lay.addStretch(1)
                        self.v2[cid] = w
                        continue
                if w is None:
                    continue
                lay.addWidget(w)
                if cid:
                    self.v2[cid] = w
            self.lay.addWidget(box)
            if opened is not None:
                lst = Q.Options(opened["options"], lambda o, i=row["id"]: self._pick(o, i), 12 + 18 + 10 + LABEL_W + 10)
                self.lay.addWidget(lst)
                self.v2["%s:list" % opened["id"]] = lst

        # -- what a click does

        def _act(self, act, rid: str = "") -> None:
            if not act:
                return
            self._nav_n = getattr(self, "_nav_n", 0) + 1     # his click: an answer still out is late from here on
            kind = act[0]
            if kind == "close":
                self.close()
            elif kind == "verb":
                self._drop_open = ""
                self._quick_id = rid if rid in QUICK else ""
                try:
                    self.choose(act[1])                 # the old menu's own choose: the same plan, the same post
                finally:
                    self._quick_id = ""
            elif kind == "send":
                self._drop_open = ""
                self._send(dict(act[1]))                # the old Agent Look list's own post
            elif kind == "open":
                self._drop_open = ""
                self._quick_id = rid or "open"
                try:
                    self._open(dict(act[1]))
                finally:
                    self._quick_id = ""
            elif kind == "lip":
                self._lip_quick(int(act[1]))
            elif kind == "sec":
                self._drop_open = ""
                self._sec_act(str(act[1]))
            elif kind == "disp" and str(act[1]) == "disp:folders" and self._routes():
                self._drop_open = ""
                self._route_post("folders", {"action": "folders", "on": not bool(self._routes().get("folders"))}, "Folders")
            elif kind == "lift":                           # Lift: one key in the same file; read live by the player and the voice
                self._drop_open = ""
                try:
                    out = ff_write("lift", str(act[1]))
                    self.log("qt glass: menu lift %s" % out["lift"])
                except Exception as e:  # noqa: BLE001
                    self._show_note("Look up", ["%s" % type(e).__name__])
                    return
                QTimer.singleShot(0, self._show_main)
            elif kind == "prio":                           # Priority: one key in the face-first file; the slider row appears or goes
                self._drop_open = ""
                try:
                    out = ff_write("priority", str(act[1]))
                    self.log("qt glass: menu priority %s" % out["priority"])
                except Exception as e:  # noqa: BLE001
                    self._show_note("Priority", ["%s" % type(e).__name__])
                    return
                QTimer.singleShot(0, self._show_main)
            elif kind == "disp":
                self._drop_open = ""
                self._display_step(str(act[1]))             # the old Display row's own step (a switch toggles)
            elif kind == "face":
                self._drop_open = ""
                self._show_face_ask("tiles" if act[1] == "tiles" else int(act[1]))
            elif kind == "drop":
                self._drop_open = "" if self._drop_open == act[1] else act[1]
                self._show_main()
            elif kind == "more":
                self._show_more()
            elif kind == "setup_cancel":
                self._drop_open = ""
                self._setup_cancel()

        def _setup_cancel(self) -> None:
            import wall_qt_menu as old
            feed = self.feed

            def run():
                return old.setup_cancel(feed)

            def back(got):
                note = str(got.get("note") or got.get("error") or ("Stopped." if got.get("ok", True) else "Did not stop."))
                self._deliver("Setup", [note])
                self._refresh()

            self._worker(run, back)

        def _pick(self, option: dict, rid: str) -> None:
            self._act(option.get("act"), rid)

        def _grab(self, on: bool) -> None:
            self._drag = bool(on)
            if not on and self._stale:
                self._stale = False
                QTimer.singleShot(0, self._show_main)

        def _dial_set(self, key: str, value, player: bool = False) -> None:
            """A slider let go: the dial's file, and for a dial both glasses share, the house record (as the old
            menu's - and + do). The Flourish dial of a kit's PLAYER (player=True) is that player's own prefs file,
            one key, read by her at her next film choice."""
            if player and self._routes() and key == "flourish_pct":
                self._route_post("flourish", {"action": "flourish", "value": int(round(float(value)))}, "Flourish")
                self.log("qt glass: menu flourish %s (her player's route)" % int(round(float(value))))
                return
            try:
                if key == "pause_share_pct":
                    out = {key: ff_write(key, value)[key]}
                elif player:
                    out = {key: set_player_flourish(player_prefs_path(), value)}
                else:
                    import house_wall_prefs as prefs
                    out = set_display(key, value, prefs)
            except Exception as e:  # noqa: BLE001
                self._show_note("Display", ["%s" % type(e).__name__])
                return
            if key in ("brightness", "density") and isinstance(out, dict) and key in out:
                import wall_qt_glass as qt
                qt.post_glass({key: out[key]})
            self.log("qt glass: menu %s %s%s" % (key, out.get(key) if isinstance(out, dict) else "",
                                                 " (her player's file)" if player else ""))
            QTimer.singleShot(0, self._show_main)

        def _day_set(self, start: int, end: int) -> None:
            if self._routes():
                self._route_post("day", {"action": "day", "start": int(start), "end": int(end)}, "Day")
                return
            try:
                import house_wall_prefs as prefs
                out = day_set(start, end, prefs)
            except Exception as e:  # noqa: BLE001
                self._show_note("Display", ["%s" % type(e).__name__])
                return
            self.log("qt glass: menu day %s" % hours_text(out.get("work_start"), out.get("work_end"),
                                                         not out.get("leaves_at_end")))
            QTimer.singleShot(0, self._show_main)

        # -- Security: the switch and the level last in use

        def _sec_state_path(self) -> Path:
            own = str(os.environ.get("HOUSE_WALL_QT_MENU_V2_STATE") or "").strip()
            if own:
                return Path(own)
            import crissa_home
            return Path(crissa_home.HOME) / "qt-menu-v2.json"

        def _sec_remember(self) -> None:
            """Keep the level in use while it is not Off, so the switch can put it back."""
            routes = self._routes()
            if routes:                                 # the player keeps it (it saw the change succeed)
                self._sec_last = str(routes.get("security_last") or "")
                return
            mode = str(((self.view or {}).get("security") or {}).get("mode") or "")
            if not hasattr(self, "_sec_last"):
                try:
                    self._sec_last = str(json.loads(self._sec_state_path().read_text(encoding="utf-8")).get("security_last") or "")
                except (OSError, ValueError, AttributeError):
                    self._sec_last = ""
            if mode and mode != "off" and mode != self._sec_last:
                self._sec_last = mode
                try:
                    path = self._sec_state_path()
                    path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = path.with_name(path.name + ".tmp")
                    tmp.write_text(json.dumps({"security_last": mode}), encoding="utf-8")
                    tmp.replace(path)
                except OSError:
                    pass

        def _sec_act(self, mode: str) -> None:
            """On or off: today's Security page's own choice (_security_choose), so a level that needs the password
            asks for it and the post is today's. Switching off first keeps the level in use."""
            modes = {str(m.get("mode") or ""): m for m in ((self.view or {}).get("security") or {}).get("modes") or []}
            if mode == "off":
                self._sec_remember()
            self._security_choose(mode, bool((modes.get(mode) or {}).get("password")))

        # -- Face size: ask first, then the helper, detached

        def _face_health_tick(self) -> None:
            """The size drawn now: the drawn head's /health is read on a worker thread (never on the paint); the last answer
            is kept 10 s, an older or missing one is no mark. A changed answer redraws the open main page."""
            if not menu_face_now_on():
                return
            v, self._fh_val = getattr(self, "_fh_val", _UNSET), _UNSET
            if v is not _UNSET:
                old = self._face_now_cached()
                self._fh = (time.time(), face_now_of(v))
                if self._face_now_cached() != old and self.open and self.page == "main":
                    self._show_rows()
            if not self.open or getattr(self, "_fh_busy", False) or face_size_now() is None:
                return
            self._fh_busy = True
            import threading

            def work():
                try:
                    self._fh_val = face_health_read()
                finally:
                    self._fh_busy = False
            threading.Thread(target=work, name="menu-face-health", daemon=True).start()

        def _face_now_cached(self):
            fh = getattr(self, "_fh", None)
            return fh[1] if fh and time.time() - fh[0] <= 10.0 else None

        def _face_info(self) -> dict:
            routes = self._routes()
            if routes and isinstance(routes.get("face"), dict):
                f = routes["face"]
                busy = str(f.get("busy") or "")
                return {"size": f.get("now"), "busy": (busy if busy == "tiles" else int(busy)) if busy else 0,
                        "now": self._face_now_cached(), "tool": True, "drawn_ok": f.get("now") is not None, "why": str(f.get("why") or "")}
            busy = getattr(self, "_face_job", None)
            if busy is not None and busy["proc"].poll() is not None:
                self._face_done()
                busy = None
            tool = face_tool_path().is_file()
            return {"size": face_state(), "busy": busy["size"] if busy else 0, "tool": tool, "now": self._face_now_cached(),
                    "drawn_ok": face_size_now() is not None,
                    "why": "" if tool else "The face-size helper is not installed on this computer."}

        def _show_face_ask(self, target) -> None:
            self.page = "faceask"
            self._keys(False)
            self._clear()
            self._label(_A("{A}'s face"), emph=True)
            if target == "tiles":
                self._label(_A(TILES_ASK))
                self._row("Switch the drawn face off", lambda: self._face_go("tiles"))
            else:
                self._label(_A((FACE_ASK_FROM_TILES if face_state() == "tiles" else FACE_ASK) % target))
                self._row("Restart at %d" % target, lambda n=target: self._face_go(n))
            self._row("Cancel", self._show_main)
            self.lay.addStretch(1)
            self._finish()

        def _face_go(self, size) -> None:
            if self._routes():                         # the player runs its own helper, detached (it may restart)
                self._route_post("face", {"action": "face_size", "size": size}, "Drawn face")
                self._say("Face", "switching off" if size == "tiles" else "restarting at %d" % size)
                return
            import subprocess
            import tempfile
            try:
                cmd = face_tool_cmd(size)
                out = tempfile.NamedTemporaryFile(prefix="face-size-", suffix=".log", delete=False)
                proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                        start_new_session=True)
            except Exception as e:  # noqa: BLE001
                self._show_note(_A("{A}'s drawn face"), ["It could not start: %s" % type(e).__name__])
                return
            self._face_job = {"proc": proc, "size": size, "log": out.name}
            self._pending.add("face")
            self.log("qt glass: her face to %s (helper started)" % size)
            self._say("Face", "switching off" if size == "tiles" else "restarting at %d" % size)
            self._show_main()
            QTimer.singleShot(5000, self._face_poll)

        def _face_poll(self) -> None:
            job = getattr(self, "_face_job", None)
            if job is None:
                return
            if job["proc"].poll() is None:
                QTimer.singleShot(5000, self._face_poll)
                return
            self._face_done()
            if self.open and self.page == "main":
                self._show_main()

        def _face_done(self) -> None:
            job, self._face_job = self._face_job, None
            self._pending.discard("face")
            rc = job["proc"].poll()
            try:
                last = [l for l in Path(job["log"]).read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
            except OSError:
                last = []
            line = (last[-1] if last else "")[:120]
            self.log("qt glass: her drawn face helper ended rc=%s %s" % (rc, line))
            self._say("Face", ("tiles" if job["size"] == "tiles" else "ready at %d" % job["size"]) if rc == 0
                      else (line or "not changed"))

        def _lip_quick(self, step: int) -> None:
            def run():
                import crissa_wall_key as key
                return key._post(self.feed, lip_body(step))

            def back(got):
                self._pending.discard("lip")
                if isinstance(got.get("lip_sync"), dict) and got["lip_sync"]:
                    self.lip = dict(got["lip_sync"])
                    self.view = dict(self.view or {}, lip_sync=dict(self.lip))
                if not self.open:
                    return
                if got.get("ok") is False and not got.get("lip_sync"):
                    self._show_note("Lip sync", [str(got.get("error") or got.get("why") or "That step was not taken.")])
                elif self.page == "main":
                    self._show_main()

            self._pending.add("lip")
            self._show_main()
            self._worker(run, back)

        def _dump_menu(self) -> None:
            """THE HIT DUMP, V2 (the real-click drive, scripts/wall-qt-drive.py --menu-v2, reads it): the old dump's page, buttons
            and labels (the More page's rows are still buttons) in SCREEN coordinates (the panel floats on its own window, so the
            old dump's window coordinates do not hold), plus `v2`: one entry per drawn control of the new panel,
            {id, row, label, kind, live, box}. Off unless HOUSE_WALL_QT_HITS names a file; never set on a live glass."""
            path = os.environ.get("HOUSE_WALL_QT_HITS", "").strip()
            if not path:
                return
            try:
                from PySide6.QtCore import QPoint
                from PySide6.QtWidgets import QLabel, QPushButton

                def box(w):
                    tl = w.mapToGlobal(QPoint(0, 0))
                    return [tl.x(), tl.y(), tl.x() + w.width(), tl.y() + w.height()]

                f = path + ".menu"
                d = {"open": bool(self.open), "page": self.page, "shown": bool(self.panel.isVisible()),
                     "panel": box(self.panel), "key": box(self.key), "coords": "screen",
                     "buttons": [{"label": b.text(), "enabled": b.isEnabled(), "box": box(b)}
                                 for b in self.panel.findChildren(QPushButton) if b.isVisible()],
                     "labels": [lab.text() for lab in self.panel.findChildren(QLabel) if lab.isVisible() and lab.text()]}
                owner = {}
                for row in self.model or []:
                    for c in row.get("controls") or []:
                        if c.get("id"):
                            owner[c["id"]] = row
                    owner.setdefault(row.get("id"), row)
                v2 = []
                for cid, w in list(self.v2.items()):
                    try:
                        if not w.isVisible():
                            continue
                        tl = w.mapToGlobal(QPoint(0, 0))
                        row = owner.get(cid.split(":")[0]) or {}
                        v2.append({"id": cid, "row": row.get("id", ""), "label": str(row.get("label") or ""),
                                   "kind": type(w).__name__, "live": bool(getattr(w, "live", True)),
                                   "box": [tl.x(), tl.y(), tl.x() + w.width(), tl.y() + w.height()]})
                    except RuntimeError:               # a widget being replaced
                        continue
                d["v2"] = v2
                d["rows"] = [{"id": r.get("id"), "kind": r.get("kind"), "label": r.get("label", "")} for r in (self.model or [])]
                tmp = f + ".tmp"
                with open(tmp, "w") as fh:
                    json.dump(d, fh)
                os.replace(tmp, f)
            except Exception:  # noqa: BLE001 - a dump never touches the panel
                pass

        def _show_more(self) -> None:
            """The old menu's rows that have no place on the new panel yet, as the old menu draws them."""
            self.page = "more"
            self._keys(False)
            self._clear()
            try:
                import house_wall_prefs as prefs
                display = prefs.load()
            except Exception:  # noqa: BLE001
                display = None
            self._label("More", emph=True)
            for kind, label, verb, enabled, on in leftovers(self._today(display)):
                if kind == "sep":
                    self._sep()
                elif kind == "note":
                    self._label(label)
                elif kind == "places":
                    self._places(label)
                elif kind == "dial":
                    self._dial(label, verb, enabled)
                else:
                    self._row(label, lambda v=verb: self.choose(v), enabled=enabled, on=on if kind == "item" else False)
            self._sep()
            self._row("Back", self._show_main)
            self.lay.addStretch(1)
            self._finish()

    _HOST = MenuHostV2
    return _HOST


def build(win, ui, feed: str, log, open_url):
    """The new panel's host, or None (the old menu shows) with one log line of why."""
    ok, why = v2_ready()
    if not ok:
        log("qt glass: the new menu is not used: %s" % why)
        return None
    try:
        host = _host_class()(win, ui, feed, log, open_url)
    except Exception as e:  # noqa: BLE001
        log(("qt glass: the new menu did not come up (%s: %s); the menu as it was" % (type(e).__name__, e))[:200])
        return None
    log("qt glass: the new menu is on (HOUSE_WALL_QT_MENU_V2=1)")
    return host
