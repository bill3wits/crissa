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

THE ONE ALLOWANCE (build 28, C6, the owner's word 12-10): the Control Panel's button for a pack that brings its own brain
may START that brain, and only that button: `press(may_start_brain=True)` is passed by the panel's action alone. It first asks
lib/crissa_pack_brain.decide: "own" (room on the card) starts the pack's brain unit once, "shared" starts only the board (the
pack's chain steps down to the brain already running), "none" refuses. refused() is unchanged and still refuses the brain unit
for every other caller (icon_start, the menu's key, anything else). A twin or a gateway is never started by any path.

Switch: CRISSA_KREW_BUTTON. The code default is off, but the kit's wall defaults (config/crissa-wall-defaults.json)
ship it ON; setting it to 0 puts back the Krew key exactly as build 25 / 26 had it.
"""
from __future__ import annotations

import fnmatch
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ACTION = "krew_open"
import crissa_krew_door as _krew_door  # noqa: E402  (b30 D1: the one door core -> Krew)
REFUSED = (_krew_door.UNITS_GLOB, "rail-camera*", "audio8-asr*", "*gateway*")   # no framework name in a kit file (house words)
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
    import crissa_plugins
    return crissa_plugins.board_of(tiles) or {}


def boards(tiles=None) -> list:
    """Every installed plug-in's board, [{"unit", "url"}], the first one being what board() answers; [] = none. Read from
    the manifests only (the panel's tiles, and each plug-in's own row in lib/crissa_plugins); nothing is started or run."""
    out, seen = [], set()

    def add(b):
        if b and b["unit"] not in seen:
            seen.add(b["unit"])
            out.append({"unit": b["unit"], "url": b["url"]})
    if tiles is not None:
        import crissa_plugins
        for t in tiles or []:
            add(crissa_plugins.board_of([t]))
        return out
    add(board())
    try:
        import crissa_plugins
        for row in crissa_plugins.installed():
            add(row.get("board"))
    except Exception:  # noqa: BLE001  no plug-in list = the first board only
        pass
    return out


def choices(found=None) -> list:
    """[{id, name, url}] for the menu's chooser: each board with the plug-in's id and name from its row. Data only."""
    found = boards() if found is None else found
    names = {}
    try:
        import crissa_plugins
        for row in crissa_plugins.installed():
            if row.get("board"):
                names[row["board"]["unit"]] = (row["id"], row["name"])
    except Exception:  # noqa: BLE001
        pass
    return [{"id": names.get(b["unit"], (_label(b["unit"]).lower(),))[0],
             "name": names.get(b["unit"], ("", _label(b["unit"])))[1], "url": b["url"]} for b in found]


def _label(unit: str) -> str:
    """The plug-in's name as a person says it: the unit's first word, 'krew-dashboard.service' -> 'Krew'."""
    return (str(unit).split("-")[0].split(".")[0] or "The pack").capitalize()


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


def press(*, tiles=None, probe=answers, start=_start, sleep=time.sleep, wait_s: float = WAIT_S, target=None,
          may_start_brain: bool = False, plugin: str = "krew", home=None, brain_deps=None) -> dict:
    """One press: open the board, starting it first only when its page does not answer. Never two starts at once.
    `target` = one of boards() (the icon starts each); the menu key passes none and gets board().
    `may_start_brain` is passed by the Control Panel's button action ONLY: the pack's brain is then decided (own, shared or
    none) and started for "own" before the board; the answer carries "brain": {take, why, starting} and one "line"."""
    if may_start_brain:
        b = target or board(tiles)
        if not b:
            return {"ok": False, "error": "Krew is not installed here."}
        got = press_brain(plugin, home, brain_deps or {})
        if not got["ok"]:
            return {"ok": False, "error": got["error"], "brain": {k: got[k] for k in ("take", "why", "starting")}}
        res = press(tiles=tiles, probe=probe, start=start, sleep=sleep, wait_s=wait_s, target=target)
        res["brain"] = {k: got[k] for k in ("take", "why", "starting")}
        res["line"] = (got["why"] + (" " + got["note"] if got.get("note") else "")).strip()
        return res
    b = target or board(tiles)
    if not b:
        return {"ok": False, "error": "Krew is not installed here."}
    url, unit = b["url"], b["unit"]
    who = _label(unit) if target else "Krew"
    if probe(url):
        return {"ok": True, "url": url, "started": False, "note": "%s's board is open." % who}
    if refused(unit):
        return {"ok": False, "error": "%s names %s as its board; this key never starts that." % (who, unit)}
    if not _LOCK.acquire(blocking=False):
        return {"ok": False, "busy": True, "error": "%s's board is starting. Press again in a moment." % who}
    try:
        if probe(url):
            return {"ok": True, "url": url, "started": False, "note": "%s's board is open." % who}
        ok, why = start(unit)
        if not ok:
            return {"ok": False, "error": "%s's board did not start: %s" % (who, why or "no reason given")}
        end = time.monotonic() + float(wait_s)
        while time.monotonic() < end:
            if probe(url):
                return {"ok": True, "url": url, "started": True, "note": "%s's board started." % who}
            sleep(0.5)
        return {"ok": False, "error": "%s's board started but its page did not answer in %d s." % (who, int(wait_s))}
    finally:
        _LOCK.release()


# ---- THE PACK'S BRAIN: the Control Panel's press only (C6) -----------------------------------------------------------
LOAD_TTL_S = 900.0                  # a started brain is "loading" until it answers, at most this long
_LOADING: dict = {}                 # plug-in id -> when its brain unit was started
_BRAIN_LOCK = threading.Lock()
WAIT_SPEAKING = "Wait until %s has finished speaking, then press again."
NOT_ON_COMPUTER = ("The pack's brain model is not on this computer yet. Pull it with the brain card on the Core tab, then "
                   "press again.")
LOADING_WORDS = "Loading the pack's brain; this can take a few minutes."
STILL_LOADING = "The pack's brain is still loading. Press again when it answers."


def brain_allowed(unit: str, declared_unit: str) -> bool:
    """True only for the pack's own brain unit as its manifest (or the one table) names it, and never for a twin or a
    gateway. refused() is NOT consulted for the brain here: it keeps refusing it for every other caller."""
    u = str(unit or "").strip()
    if not u or u != str(declared_unit or "").strip():
        return False
    return not any(fnmatch.fnmatch(u, p) for p in REFUSED[1:])      # the twins and the gateways: always refused


def _run_systemctl(argv: list) -> tuple[bool, str]:
    try:
        p = subprocess.run(["systemctl", "--user", "--no-ask-password"] + list(argv), capture_output=True, text=True, timeout=60)
    except Exception as e:  # noqa: BLE001
        return False, "%s: %s" % (type(e).__name__, e)
    return p.returncode == 0, (p.stderr or p.stdout or "").strip()[:200]


def on_air_now() -> bool:
    """True while a line is on the air or in hand (the player's state and the ear bridge's health, the door's own look)."""
    try:
        import crissa_door
        import crissa_ports
        pl = crissa_door._get(crissa_ports.url("player") + "/v1/state")
        hr = crissa_door._get(crissa_ports.url("bridge") + "/health")
        return bool((isinstance(pl, dict) and pl.get("on_air")) or
                    (isinstance(hr, dict) and (hr.get("speaking") or hr.get("dispatch_busy"))))
    except Exception:  # noqa: BLE001  cannot tell = nothing is on the air that this can see
        return False


def _agent() -> str:
    try:
        import crissa_home
        return str(crissa_home.her_name() or "").strip() or "the agent"
    except Exception:  # noqa: BLE001
        return "the agent"


def decision(pid: str = "krew", home=None, **readers) -> dict:
    """The decision for a plug-in with its own brain (read only: starts nothing; the tab's Check again uses this)."""
    import crissa_pack_brain as pb
    d = pb.declared(pid, home)
    if not d.get("unit"):
        return {"take": "none", "start": False, "why": "This plug-in brings no brain of its own.", "need_gb": None, "free_gb": None}
    out = pb.decide(pb.read_world(pid, home, **readers))
    out["unit"] = d["unit"]
    return out


def _ensure_model(home, deps: dict) -> tuple[bool, str]:
    """A model is chosen for the pack's brain (its drop-in), else the kit's first preset is written through the model box's
    own writer. (False, words) when none can be made."""
    import crissa_pack_brain
    km = crissa_pack_brain.panel_module("crissa_panel_krew_models")
    if km is None:
        return False, NOT_ON_COMPUTER
    unit_dir = deps.get("unit_dir")
    if (km.unit_dropin_dir(unit_dir=unit_dir) / km.DROPIN_NAME).is_file():
        return True, ""
    roots = deps.get("roots")
    rows = km.models_in_hub(km.hub_roots() if roots is None else roots)
    first = (km.kit_presets() or [{}])[0].get("folder") or ""
    row = next((r for r in rows if first and Path(r["path"]).name == first), None)
    if row is None:
        return False, NOT_ON_COMPUTER
    got = km.write_choice(row["path"], home, roots=roots, run=deps.get("run"), unit_dir=unit_dir,
                          owe=deps.get("owe") or (lambda *a, **k: None))
    return (True, "") if got.get("ok") else (False, str(got.get("error") or NOT_ON_COMPUTER))


def press_brain(pid: str, home, deps: dict) -> dict:
    """The brain half of the panel's press: {"ok", "take", "why", "starting", "error"?}. Starts the pack's brain unit at most
    once, only for "own" with room, never on the air, never while another load runs."""
    d = decision(pid, home, **(deps.get("readers") or {}))
    out = {"ok": True, "take": d["take"], "why": d["why"], "starting": False}
    if d["take"] == "none":
        return dict(out, ok=False, error=d["why"])
    if d["take"] != "own" or not d.get("start"):
        if d["take"] == "own":
            _LOADING.pop(pid, None)
        return out
    at = _LOADING.get(pid)
    if at is not None and time.monotonic() - at < LOAD_TTL_S:
        return dict(out, ok=False, error=STILL_LOADING)
    if (deps.get("on_air") or on_air_now)():
        return dict(out, ok=False, error=WAIT_SPEAKING % _agent())
    if not _BRAIN_LOCK.acquire(blocking=False):
        return dict(out, ok=False, error=STILL_LOADING)
    try:
        import crissa_pack_brain as pb
        unit = pb.declared(pid, home).get("unit") or ""
        if not brain_allowed(unit, unit):
            return dict(out, ok=False, error="This key never starts %s." % (unit or "that"))
        ok, why = _ensure_model(home, deps)
        if not ok:
            return dict(out, ok=False, error=why)
        run = deps.get("run") or _run_systemctl
        run(["daemon-reload"])                                     # the drop-in is read from the next load on
        ok, why = run(["start", unit])
        if not ok:
            return dict(out, ok=False, error="The pack's brain did not start: %s" % (why or "no reason given"))
        _LOADING[pid] = time.monotonic()
        return dict(out, starting=True, note=LOADING_WORDS)
    finally:
        _BRAIN_LOCK.release()


def pack_decision_view(plugins, home=None, **readers):
    """{id, name, take, why} for the first installed plug-in that brings its own brain, else None. Read only: starts nothing."""
    import crissa_pack_brain as pb
    for row in plugins or []:
        if isinstance(row, dict) and pb.declared(row.get("id"), home).get("unit"):
            d = decision(str(row["id"]), home, **readers)
            return {"id": str(row["id"]), "name": str(row.get("name") or row["id"]), "take": d["take"], "why": d["why"]}
    return None


def panel_check(body, home=None, readers=None) -> tuple:
    """The tab's Check again: (code, answer). Re-runs decide; starts nothing."""
    pid = str((body or {}).get("id") or "")
    import crissa_pack_brain as pb
    if not pb.declared(pid, home).get("unit"):
        return 404, {"ok": False, "error": "This plug-in brings no brain of its own."}
    d = decision(pid, home, **(readers or {}))
    return 200, {"ok": True, "take": d["take"], "start": d.get("start", False), "why": d["why"]}


def panel_press(body, home=None, brain_deps=None, **kw) -> tuple:
    """The Control Panel's button for a pack: (code, answer). THE ONLY CALLER that passes may_start_brain."""
    pid = str((body or {}).get("id") or "")
    import crissa_pack_brain as pb
    if not pb.declared(pid, home).get("unit"):
        return 404, {"ok": False, "error": "This plug-in brings no brain of its own."}
    got = press(may_start_brain=True, plugin=pid, home=home, brain_deps=brain_deps, **kw)
    return (200 if got.get("ok") else 409), got


def icon_on(env=None) -> bool:
    """CRISSA_ICON_STARTS_PACKS (default ON, 0 = the icon's --window exactly as before). Independent of on():
    that switch is about the menu key; the icon road reads only this one."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_ICON_STARTS_PACKS", "1")).strip().lower() not in ("0", "off", "false", "no")


def icon_start(env=None, *, tiles=None, probe=answers, start=_start, sleep=time.sleep, wait_s: float = WAIT_S) -> str:
    """The program icon's start of the packs (E8b, A10): EVERY installed plug-in's board, each through press() and its
    refused() guard, never opening a page. "" = nothing to say (switch off, none installed, all already up); else one line
    for the log, one clause per board that started or failed. Never raises, a failure never stops the next board."""
    try:
        if not icon_on(env):
            return ""
        lines = []
        for b in boards(tiles):
            who = _label(b["unit"])
            try:
                got = press(tiles=tiles, probe=probe, start=start, sleep=sleep, wait_s=wait_s, target=b)
                if got.get("ok"):
                    if got.get("started"):
                        lines.append("the %s board started" % who)
                else:
                    lines.append("the %s board: %s" % (who, got.get("error") or "not started"))
            except Exception as e:  # noqa: BLE001  one board's failure is one line
                lines.append("the %s board: %s: %s" % (who, type(e).__name__, e))
        return "; ".join(lines)
    except Exception as e:  # noqa: BLE001  never an error to the person
        return "the plug-in boards: %s: %s" % (type(e).__name__, e)
