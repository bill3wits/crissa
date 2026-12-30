"""The new menu's player routes (build 26, 2026-12-05; foreman crissa-95's ruling on the browser Wall's parity).

Five menu-V2 controls change something only the PLAYER may change. His house glass did each one by itself (it wrote the
player's prefs file and ran a shell helper from his share); in a kit neither the glass nor a page may do that, so each is
ONE route here, used by the kit's Qt glass and by both browser pages alike, through POST /v1/menu {action: ...}:

    flourish     {value: 0..100}                 the prefs file's flourish_pct, nothing else
    day          {start: 0..23, end: 0..23}       FULL LENGTH (0 and 23) = never leaves: leaves_at_end false only;
                                                  any shorter bar: work_start, work_end and leaves_at_end true
    folders      {on: true|false}                 the prefs file's folders (desktop folders shown), nothing else
    face_size    {size: "tiles"|384|448|512}      refused while she speaks or a card lock is held; else the kit's own
                                                  helper (scripts/crissa-face-size.py) runs DETACHED in a scope of its
                                                  own, because a switch to or from tiles restarts the launcher and with
                                                  it the player that answered this post
    the remembered Security level                 kept by the player when a menu security change succeeds with a level
                                                  other than Off; the view says it (security_last), the switch puts it back

A value that is not of the control's own kind or range is REFUSED, never clamped: the route answers why and writes
nothing. Each prefs write changes only its own keys (the other keys are left as the file had them, byte for byte as
values), written whole and renamed into place.

The view's block (view()) is what the glass and the pages read to draw the controls. CRISSA_MENU_V2 and
CRISSA_WALL_PAGE_V2 are on unless set to 0 (his word 12-08: Brave matches the Wall). 0: no block in the view,
every action here answers "off", the browser page keeps the older menu.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# the two sentences are the row's HOVER only (his word 06:5x: no popup); both Walls' rows carry the same words (his eye decides)
PRIORITY_NOTE = {"speech": "Tasks sent through the kit's gate wait while the agent speaks, then resume.",
                 "tasks": "Tasks never wait. The agent may pause to stay drawn, then use the laptop look."}
# THE CEILING SLIDER'S RANGE (his words 12-06: "Up to 100 down to 30 maybe"): one place on this side. It MIRRORS lib/relief_valve.py's
# SLIDER_* constants and slider_to_share (the trigger branch; one place there too): a flip to another direction or unit is those few
# lines in both. The browser page reads min / max / step from the view (pause_share_range), it holds no number of its own.
PAUSE_MIN, PAUSE_MAX, PAUSE_STEP, PAUSE_DEFAULT = 30, 100, 10, 40


def _pause_pct(v, strict: bool = False) -> int:
    """The ceiling slider's value: whole percent PAUSE_MIN..PAUSE_MAX in steps (clamped, rounded down); absent = the default."""
    if v is None or isinstance(v, bool):
        if strict:
            raise ValueError("no value")
        return PAUSE_DEFAULT
    try:
        n = int(max(PAUSE_MIN, min(PAUSE_MAX, float(v))))
    except (TypeError, ValueError):
        if strict:
            raise
        return PAUSE_DEFAULT
    return PAUSE_MIN + ((n - PAUSE_MIN) // PAUSE_STEP) * PAUSE_STEP


ACTIONS = ("flourish", "day", "folders", "face_size", "priority", "lift", "pause_share")
FACE_SIZES = (384, 448, 512)
STATE_NAME = "menu-v2.json"            # <state home>: the remembered security level
HELPER = ROOT / "scripts" / "crissa-face-size.py"


def _default_on(name, env=None) -> bool:
    """Unset or blank is on. 0, false, no, off is off."""
    e = os.environ if env is None else env
    if name not in e or e.get(name) is None or str(e.get(name)).strip() == "":
        return True
    return str(e.get(name)).strip().lower() in ("1", "true", "yes", "on")


def on(env=None) -> bool:
    """The player routes. On unless CRISSA_MENU_V2 is 0, so Brave can press the same keys the Wall draws."""
    return _default_on("CRISSA_MENU_V2", env)


def _home(home=None) -> Path:
    if home is not None:
        return Path(home)
    import crissa_home
    return Path(crissa_home.HOME)


def prefs_path(home=None) -> Path:
    """The Wall's dial file her player reads (house_wall_prefs.PATH in a kit; HOUSE_WALL_PREFS moves it)."""
    own = str(os.environ.get("HOUSE_WALL_PREFS") or "").strip()
    return Path(own) if own and home is None else _home(home) / "house-wall-ascii.prefs.json"


def _read_raw(path: Path) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ValueError("the dial file cannot be read: %s" % type(e).__name__)
    if not isinstance(raw, dict):
        raise ValueError("the dial file is not a map")
    return raw


def _write_keys(path: Path, keys: dict) -> dict:
    raw = _read_raw(path)
    raw.update(keys)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(raw), encoding="utf-8")
    tmp.replace(path)
    return dict(keys)


def _int_in(v, lo: int, hi: int):
    """An int in [lo, hi], or None. A bool, a float with a fraction or a string that is not a whole number is refused."""
    if isinstance(v, bool):
        return None
    if isinstance(v, float):
        if v != int(v):
            return None
        v = int(v)
    if isinstance(v, str):
        if not v.strip().lstrip("-").isdigit():
            return None
        v = int(v.strip())
    if not isinstance(v, int) or not (lo <= v <= hi):
        return None
    return v


# ---- the remembered security level -------------------------------------------------------------------------------

def state_path(home=None) -> Path:
    return _home(home) / STATE_NAME


def security_last(home=None) -> str:
    try:
        return str(json.loads(state_path(home).read_text(encoding="utf-8")).get("security_last") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def remember_security(mode: str, home=None) -> None:
    """A menu security change that succeeded: a level other than Off is the one the switch puts back."""
    mode = str(mode or "").strip().lower().replace("-", "_")
    if not on() or not mode or mode == "off" or mode == security_last(home):
        return
    p = state_path(home)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps({"security_last": mode, "at": round(time.time(), 1)}), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


# ---- her face: tiles or a drawn size -----------------------------------------------------------------------------

def face_service_path(home=None) -> Path:
    return _home(home) / "flashhead" / "service.json"


def face_record_path(home=None) -> Path:
    return _home(home) / "mouth-tier.json"


def face_state(home=None):
    """'tiles', the drawn head's size (int), or None (no drawn head and no pick on this computer)."""
    try:
        rec = json.loads(face_record_path(home).read_text(encoding="utf-8"))
        if isinstance(rec, dict) and rec.get("conductor") == "off":
            return "tiles"
    except (OSError, ValueError):
        pass
    try:
        return int(json.loads(face_service_path(home).read_text(encoding="utf-8"))["size"])
    except (OSError, ValueError, TypeError, KeyError):
        return None


def face_job_path(home=None) -> Path:
    return _home(home) / "flashhead" / "face-size-job.json"


def face_busy(home=None) -> str:
    """The size a running switch is going to, or ''. A job record older than 10 minutes is not a job."""
    try:
        j = json.loads(face_job_path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(j, dict) or j.get("done") or time.time() - float(j.get("at") or 0) > 600:
        return ""
    return str(j.get("size") or "")


def _player_url() -> str:
    """The player's address from the port table (lib/crissa_ports); a table that cannot be read raises, and she_speaks
    counts a player it cannot ask as speaking, so nothing restarts her face on a guess."""
    import crissa_ports
    return crissa_ports.url("player")


def she_speaks(fetch=None) -> bool:
    """True while a line of hers is on the air (the player's own /v1/state), or when that cannot be read: a switch
    that restarts her face must never cut a line, and a player that does not answer is not a quiet one."""
    try:
        if fetch is not None:
            st = fetch()
        else:
            with urllib.request.urlopen(_player_url() + "/v1/state", timeout=2.0) as r:
                st = json.loads(r.read().decode() or "{}")
        return bool((st or {}).get("on_air", True))
    except Exception:  # noqa: BLE001
        return True


def card_lock_held(env=None) -> str:
    """The path of a card lock some job holds, or ''. CRISSA_FACE_SIZE_LOCKS names the lock files (a comma list; the
    house sets its own); none set = nothing to check (a kit has no shared card lock of its own)."""
    e = os.environ if env is None else env
    raw = str(e.get("CRISSA_FACE_SIZE_LOCKS") or "").strip()
    if not raw:
        return ""
    import fcntl
    for p in (x.strip() for x in raw.split(",") if x.strip()):
        try:
            with open(p, "a+") as fh:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    return p
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            continue
    return ""


def face_argv(size, home=None) -> list:
    """The detached run: its own transient user scope when systemd-run is here (so the launcher restart it causes does
    not kill it), else a plain new session."""
    py = sys.executable or "python3"
    core = [py, "-I", str(HELPER), "--home", str(_home(home)), str(size)]
    if shutil.which("systemd-run") and os.environ.get("CRISSA_FACE_SIZE_SCOPE", "1") != "0":
        return ["systemd-run", "--user", "--collect", "--quiet",
                "--unit", "crissa-face-size-%d" % int(time.time()), "--"] + core
    return core


def face_start(size, home=None, *, spawn=None, speaks=None) -> dict:
    """Refuse, or start the helper detached and say so. `spawn` / `speaks` are for tests."""
    want = "tiles" if str(size).strip().lower() == "tiles" else _int_in(size, min(FACE_SIZES), max(FACE_SIZES))
    if want is None or (want != "tiles" and want not in FACE_SIZES):
        return {"ok": False, "error": "Crissa's face is Tiles, 384, 448 or 512."}
    now = face_state(home)
    if now is None and want != "tiles":
        return {"ok": False, "error": "There is no drawn face on this computer."}
    if now == want:
        return {"ok": True, "unchanged": True, "face": now}
    busy = face_busy(home)
    if busy:
        return {"ok": False, "error": "Crissa's face is already switching (to %s)." % busy}
    if (speaks or she_speaks)():
        return {"ok": False, "error": "Crissa is speaking. Try again after this line."}
    held = card_lock_held()
    if held:
        return {"ok": False, "error": "The graphics card is busy with another job (%s)." % Path(held).name}
    if not HELPER.is_file() and spawn is None:
        return {"ok": False, "error": "The face switch is not installed in this kit."}
    try:
        face_job_path(home).parent.mkdir(parents=True, exist_ok=True)
        face_job_path(home).write_text(json.dumps({"size": want, "at": round(time.time(), 1)}), encoding="utf-8")
        argv = face_argv(want, home)
        if spawn is not None:
            spawn(argv)
        else:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
    except Exception as e:  # noqa: BLE001
        try:
            face_job_path(home).unlink()
        except OSError:
            pass
        return {"ok": False, "error": "The face switch could not start: %s" % type(e).__name__}
    return {"ok": True, "started": True, "face": now, "to": want,
            "note": "Crissa's face is switching off: Crissa keeps speaking with the painted mouth." if want == "tiles"
            else "Crissa's face restarts at %d. It takes a few minutes." % want}


# ---- the view and the actions ------------------------------------------------------------------------------------

def page_on(env=None) -> bool:
    """THE BROWSER WALL'S NEW MENU AND STATES (his word 12-05, and 12-08 'Brave needs to match the Wall'): on unless
    CRISSA_WALL_PAGE_V2 is 0. The player says it in GET /v1/menu (page_v2), so the Wall page (display/crissa-wall.html)
    and the glass page it frames turn together. 0 keeps the older browser menu."""
    return _default_on("CRISSA_WALL_PAGE_V2", env)


def security_default_mode() -> str:
    try:
        import crissa_home
        return str(crissa_home.security_default() or "")
    except Exception:  # noqa: BLE001
        return ""


def _lift_fixed() -> str:
    """"" / "on" / "off": HOUSE_WORK_RETURN_RISE in the player's own environment (the kit operator's override) fixes the Lift row."""
    raw = str(os.environ.get("HOUSE_WORK_RETURN_RISE") or "").strip().lower()
    return "" if not raw else ("on" if raw in ("1", "true", "yes", "on") else "off")


_FACE_NOW = [0.0, None]


def _face_now_read():
    """The size the drawn head is drawing now (its /health "size_now"), for a browser Wall; None = no answer or the switch
    CRISSA_MENU_FACE_NOW is 0. A short timeout and a 3 s keep so the view never waits on the drawn head."""
    if str(os.environ.get("CRISSA_MENU_FACE_NOW", "1")).strip().lower() in ("0", "off", "no", "false"):
        return None
    if time.time() - _FACE_NOW[0] < 3.0:
        return _FACE_NOW[1]
    import crissa_face_health
    val = crissa_face_health.size_now(crissa_face_health.read(timeout=0.4))
    _FACE_NOW[0], _FACE_NOW[1] = time.time(), val
    return val


def _model_block(home=None) -> dict:
    """(build 31) The Model row's read-out for both Walls: the brain that is REALLY serving, by the name of its model folder
    (lib/crissa_brain_serving.menu_block: a brain on this computer is asked, GET only, at most once in 20 s; any other address
    is named from Connect and never called). {} = the switch CRISSA_BRAIN_SERVING_NAME is 0 or the read cannot be made: the
    row is then the placeholder it was."""
    try:
        import crissa_brain_serving
        return crissa_brain_serving.menu_block(home)
    except Exception:  # noqa: BLE001  a read-out never breaks the menu
        return {}


def view(home=None) -> dict:
    """The block the glass and the pages read; {} when the switch is off."""
    if not on():
        return {}
    try:
        raw = _read_raw(prefs_path(home))
    except ValueError:
        raw = {}
    def _i(k, d):
        try:
            return int(raw.get(k, d))
        except (TypeError, ValueError):
            return d
    s, e = _i("work_start", 9) % 24, _i("work_end", 17) % 24
    face = face_state(home)
    return {"flourish": max(0, min(100, _i("flourish_pct", 35))),
            "day": {"start": s, "end": e, "full": not bool(raw.get("leaves_at_end", False))},
            "folders": bool(raw.get("folders", False)),
            "face": {"now": face, "sizes": list(FACE_SIZES), "tiles": True, "busy": face_busy(home),
                     **({"face_now": fn} if (fn := _face_now_read()) is not None else {}),
                     "why": "" if face is not None else "There is no drawn face on this computer."},
            "priority": "tasks" if str(raw.get("priority", "speech")).strip().lower() == "tasks" else "speech",
            # (build 29 part I-3) Lift: Smooth | Fast; lift_fixed says an environment switch of the player's unit decides ("" = the row does)
            "lift": "fast" if str(raw.get("lift", "smooth")).strip().lower() == "fast" else "smooth",
            "lift_fixed": _lift_fixed(),
            # the ceiling slider exists ONLY in the Tasks position (his word 12-06: "If work is priority then offer slider")
            **({"pause_share": _pause_pct(raw.get("pause_share_pct")),
                "pause_share_range": {"min": PAUSE_MIN, "max": PAUSE_MAX, "step": PAUSE_STEP}}
               if str(raw.get("priority", "speech")).strip().lower() == "tasks" else {}),
            **({"model": mb} if (mb := _model_block(home)) else {}),
            "security_last": security_last(home), "security_default": security_default_mode()}


def act(action: str, body: dict | None = None, home=None) -> dict:
    body = body or {}
    if not on():
        return {"ok": False, "error": "the new menu's controls are off here (CRISSA_MENU_V2)"}
    path = prefs_path(home)
    try:
        if action == "flourish":
            v = _int_in(body.get("value"), 0, 100)
            if v is None:
                return {"ok": False, "error": "Flourish is a whole number from 0 to 100."}
            return {"ok": True, "set": _write_keys(path, {"flourish_pct": v})}
        if action == "folders":
            if not isinstance(body.get("on"), bool):
                return {"ok": False, "error": "Folders is on (true) or off (false)."}
            return {"ok": True, "set": _write_keys(path, {"folders": body["on"]})}
        if action == "day":
            s, e = _int_in(body.get("start"), 0, 23), _int_in(body.get("end"), 0, 23)
            if s is None or e is None:
                return {"ok": False, "error": "The day's ends are whole hours from 0 to 23."}
            if e <= s:
                return {"ok": False, "error": "The day ends after it starts."}
            if s == 0 and e == 23:
                return {"ok": True, "set": _write_keys(path, {"leaves_at_end": False}), "full": True}
            return {"ok": True, "set": _write_keys(path, {"work_start": s, "work_end": e, "leaves_at_end": True})}
        if action == "priority":
            v = str(body.get("value") or "").strip().lower()
            if v not in ("speech", "tasks"):
                return {"ok": False, "error": "Priority is Speech or Tasks."}
            return {"ok": True, "set": _write_keys(path, {"priority": v})}
        if action == "lift":
            v = str(body.get("value") or "").strip().lower()
            if v not in ("smooth", "fast"):
                return {"ok": False, "error": "Look up is Smooth or Fast."}
            return {"ok": True, "set": _write_keys(path, {"lift": v})}
        if action == "pause_share":
            try:
                v = _pause_pct(body.get("value"), strict=True)
            except (TypeError, ValueError):
                return {"ok": False, "error": "Pause up to is a whole number of percent from %d to %d." % (PAUSE_MIN, PAUSE_MAX)}
            return {"ok": True, "set": _write_keys(path, {"pause_share_pct": v})}
        if action == "face_size":
            return face_start(body.get("size"), home)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": False, "error": "unknown action %r" % action}
