"""The Control Panel's voice line (build 28, lander 3): what the ear reports about interrupts, in plain words, on one card.

Three lines from the ear's /health: the agent's voice prints (stale or missing: one key, "Record the voices again"), the
interrupt level (the agent too loud by N dB / ok / not measured yet) and the room (too loud for interrupts / ok / not
measured yet). The key runs the kit's own command (scripts/crissa-voice-prints.py record) as a separate process, the same
way the panel starts its other kit scripts; the command refuses while the agent speaks. It plays the lines aloud, so it
only ever runs on a press. Advice only: nothing here changes a volume.

GET /v1/voice-line = view(); POST /v1/voice-line {"action": "record_prints"} = record_prints(). Kill: CRISSA_PANEL_VOICE_LINE=0
(both routes 404, the page as before). Pure stdlib."""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

_FALSE = ("0", "off", "false", "no")
_PROC = [None]


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_VOICE_LINE", "1")).strip().lower() not in _FALSE


def fetch_health(url: str, timeout: float = 1.5, opener=None) -> "dict | None":
    """The ear's /health, or None when it does not answer."""
    try:
        with (opener or urllib.request.urlopen)(url.rstrip("/") + "/health", timeout=timeout) as r:
            d = json.loads(r.read().decode() or "{}")
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001 - an ear that does not answer is no card
        return None


def _prints_line(hp: dict) -> dict:
    n = hp.get("n")
    if n is None:
        return {"id": "prints", "level": "none", "text": "Voice prints: the ear has not reported yet."}
    if hp.get("ask"):
        stale = hp.get("stale")
        stale = len(stale) if isinstance(stale, list) else int(stale or 0)
        why = ("%d stale" % stale) if stale else "none in use"
        return {"id": "prints", "level": "warn", "text": "Voice prints need recording (%s)." % why,
                "action": {"id": "record_prints", "label": "Record the voices again"}}
    return {"id": "prints", "level": "ok", "text": "Voice prints hold (%d in use)." % int(hp.get("used") or n or 0)}


def _margin_line(im: dict) -> dict:
    v = im.get("verdict")
    if v == "too_loud":
        return {"id": "margin", "level": "warn", "text": str(im.get("plain") or "The agent is too loud for interrupts.")}
    if v == "ok":
        return {"id": "margin", "level": "ok", "text": str(im.get("plain") or "Interrupts get through.")}
    return {"id": "margin", "level": "none", "text": "Interrupt level: not measured yet."}


def _room_line(im: dict) -> dict:
    v = im.get("room_verdict")
    if v == "too_loud":
        return {"id": "room", "level": "warn", "text": str(im.get("room_plain") or "The room is too loud for interrupts.")}
    if v == "ok":
        return {"id": "room", "level": "ok", "text": str(im.get("room_plain") or "The room is quiet enough for interrupts.")}
    return {"id": "room", "level": "none", "text": "Room noise: not measured yet."}


def lines(health: "dict | None") -> list:
    if not isinstance(health, dict):
        return []
    hp = health.get("her_prints") if isinstance(health.get("her_prints"), dict) else {}
    im = health.get("interrupt_margin") if isinstance(health.get("interrupt_margin"), dict) else {}
    out = [_prints_line(hp)]
    if im.get("on", True) is not False:
        out += [_margin_line(im), _room_line(im)]
    return out


def summary_line(health: "dict | None") -> str:
    """The same three lines as the panel's voice card, as one plain sentence run (Setup's summary). '' when the ear does not answer."""
    return " ".join(l["text"] for l in lines(health))


def view(health_url: str, env=None, opener=None) -> dict:
    h = fetch_health(health_url, opener=opener)
    ls = lines(h)
    return {"ok": True, "available": bool(ls), "lines": ls}


def script_path(root: Path) -> "Path | None":
    for name in ("crissa-voice-prints.py", "crissa-voice-prints.py"):
        p = Path(root) / "scripts" / name
        if p.is_file():
            return p
    return None


def record_prints(root: Path, spawn=None, env=None) -> dict:
    """The key's press: the kit's own command, one run at a time. The command itself refuses while the agent speaks."""
    sp = script_path(root)
    if sp is None:
        return {"ok": False, "error": "The voice-prints command is not on this install."}
    p = _PROC[0]
    if p is not None and getattr(p, "poll", lambda: 0)() is None:
        return {"ok": False, "error": "The voices are being recorded now."}
    argv = [sys.executable, str(sp), "record"]
    try:
        _PROC[0] = (spawn or _spawn)(argv, env)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": "Could not start it (%s)." % type(e).__name__}
    return {"ok": True, "note": "Recording the voices: they play aloud, one after the other."}


def _spawn(argv, env=None):
    import subprocess
    return subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                            env=dict(os.environ if env is None else env, CRISSA_PANEL_CALLER="1"))
