"""update_item: the agent's tool for the governed update of an item that keeps its versions beside each other (build 28, B3;
lib/crissa_item_update.py; the first kind: the Render runner). DARK: offered only with CRISSA_AGENT_UPDATES=1.

THREE ACTIONS: status (current, previous, whether the new one is on trial, the last result, the room an update needs),
update (build beside, smoke test, switch: the steps and each plain result), go_back (the previous version). NO prune: removing
things is the Control Panel's Clean House, by the person's own hand.

PASS / FAIL IS ONLY THE FIXED CHECKS IN lib/crissa_item_update.py. This tool cannot skip, soften or override one: it calls the
governed path and says what it answered. A version switched on is ON TRIAL until its first finished job; this tool never says
an update worked before that. The Control Panel's Update key does the same work without this tool.

WHO MAY ASK: only the identified User. The bridge notes who is asking on every turn (note_asker, from ear_bridge: the turn's
level and whether the voice matched); a guest, a silent or denied turn, or a turn with no note is refused here as well as being
offered no tools by the bridge. The tool is never in public_tools.PUBLIC."""
from __future__ import annotations

import os
import sys
import threading
import time

from .home import HOME, PACK_ROOT

NAME = "update_item"
ACTIONS = ("status", "update", "go_back")
USER_LEVELS = ("bau", "allow", "legacy")
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": ("Update the Render runner for the person, safely: the new version is built beside the one in use, tested, "
                    "and switched on only when every fixed check passes; it is on trial until it finishes its first picture, "
                    "and goes back by itself if that fails. action=status tells what is in use, what is newer, whether a "
                    "version is on trial and the last result. action=update runs it and returns each step. action=go_back "
                    "returns to the previous version. Only when the person asks or agrees, never in the middle of a task. "
                    "Never say an update worked while it is on trial."),
    "parameters": {"type": "object", "properties": {"action": {"type": "string", "enum": list(ACTIONS)}},
                   "required": ["action"]}}}
GLOSS = "update_item (update the Render runner safely: status, update, go_back)"
_ASKER = {"level": None, "voice": False}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_AGENT_UPDATES", "0")).strip().lower() in ("1", "true", "yes", "on")


def tools() -> list:
    return [TOOL] if on() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    """Called by the bridge on every turn: who is asking."""
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    return _ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"])


def _iu():
    lib = str(PACK_ROOT / "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import crissa_item_update  # noqa: PLC0415
    return crissa_item_update


def _item(iu):
    """The Render runner item as the Update key sees it: with the person's choice on, the newest ComfyUI release is one more
    row (not tested by the kit); off, only the kit's tested list."""
    try:
        import crissa_render_newest  # noqa: PLC0415
        return crissa_render_newest.runner_item(HOME)
    except Exception:  # noqa: BLE001
        return iu.render_runner(HOME)


def _not_offered(iu, item, own=True) -> str:
    """With the choice on and nothing newer on offer: the finder's plain sentence ('' when the choice is off, or when the
    item was handed in by a caller that built its own rows)."""
    if not own:
        return ""
    try:
        import crissa_render_newest  # noqa: PLC0415
        return str(crissa_render_newest.offered(HOME, None, iu.failed_on_trial(item)).get("why") or "")
    except Exception:  # noqa: BLE001
        return ""


def _gb(row) -> str:
    try:
        n = float((row or {}).get("need_gb") or 0)
    except (TypeError, ValueError):
        n = 0.0
    return ("%g GB free" % n) if n else "some free room"


def _plan(iu, item, aw=None):
    """The one-step plan (every item of the tested set that is behind), or None when it cannot be made here."""
    try:
        w = aw or iu.render_world(HOME, item)
        p = iu.plan_alignment(w, quick=True)
        return (w, p) if p.get("ok") else None
    except Exception:  # noqa: BLE001
        return None


def _untested(version) -> bool:
    try:
        import crissa_render_runner  # noqa: PLC0415
        return crissa_render_runner.untested_version(HOME, version)
    except Exception:  # noqa: BLE001
        return False


def _status_text(iu, item, plan=None, own=True) -> str:
    s = iu.status(item)
    rows = {str(r.get("version")): r for r in item.rows()}
    out = ["The Render runner in use: %s%s." % (s["current"] or "none",
                                               " (not tested by the kit)" if s["current"] and _untested(s["current"]) else ""),
           ("Kept for Go back: %s." % s["previous"]) if s["previous"] else "No earlier version is kept."]
    if s["target"]:
        row = rows.get(s["target"], {})
        if row.get("untested"):
            out.append("A newer version is %s, the newest ComfyUI release, which is not tested by the kit; an update needs %s. "
                       "It is built beside the one in use and used only if it passes the kit's checks." % (s["target"], _gb(row)))
        else:
            out.append("A newer tested version is %s; an update needs %s." % (s["target"], _gb(row)))
        if row.get("notes"):
            out.append("What is new: %s" % (row["notes"] if isinstance(row["notes"], str) else "; ".join(map(str, row["notes"]))))
    else:
        out.append(_not_offered(iu, item, own) or "There is no newer tested version.")
    if plan and plan["behind"]:
        out.append("To bring everything in line, one step: %s" % plan["line"])
    elif s.get("unproven_line"):
        out.append(s["unproven_line"])
    if s["trial"]:
        out.append("%s is ON TRIAL: it counts as working only after its first finished picture. Do not say it worked yet; "
                   "if that first job fails it goes back by itself." % s["trial"].get("version"))
    elif s.get("set_trial"):
        out.append("The new Render set (runner, model files and workflows together) is ON TRIAL: it counts as working only "
                   "after its first finished picture. Do not say it worked yet; if that first job fails all of it goes back by itself.")
    elif s["last"] and s["last"].get("ok") and s["current"] == s["last"].get("target"):
        out.append("It is confirmed: it finished its first job.")
    if s["rolled_back_line"]:
        out.append(s["rolled_back_line"])
    if s["running"]:
        out.append("An update is running now: %s." % (s["line"] or s["step"] or "working"))
    elif s["last"] and not s["last"].get("ok"):
        out.append("The last update did not go through: %s" % s["last"].get("why"))
    return " ".join(out)


def _steps_text(res: dict, current: str = "") -> str:
    lines = ["%s: %s" % (x["step"], ("done" if x["ok"] else "stopped") + (" - " + x["why"] if x.get("why") else ""))
             for x in res.get("steps") or []]
    head = "" if res.get("steps") else (res.get("why") or "")      # the steps tell it; a pass is never put as "now X"
    out = (head + " " if head else "") + " ".join(lines)
    if res.get("ok") and res.get("steps"):
        out += (" It is switched on but ON TRIAL: it counts as working only after its first finished picture. "
                "Do not say it worked yet; if that first job fails it goes back by itself.")
    elif not res.get("ok"):
        out += " The version in use is unchanged%s." % ((": " + current) if current else "")
    return out.strip()


def run(name: str, args: dict, *, item=None, spawn=None, aw=None) -> str:
    """One call. Never raises; every refusal is one plain sentence. `item`, `spawn`, `aw` (the alignment's world) are injected
    by a test."""
    try:
        if not _is_user():
            return "update_item works only for the person who is identified here; nothing was done."
        a = args if isinstance(args, dict) else {}
        act = str(a.get("action") or "").strip().lower()
        if act not in ACTIONS:
            return "update_item: action is status, update or go_back."
        iu = _iu()
        own = item is None
        it = item or _item(iu)
        pa = _plan(iu, it, aw)
        if act == "status":
            return _status_text(iu, it, pa[1] if pa else None, own)
        if act == "go_back":
            got = iu.rollback(it)
            return got["why"]
        s = iu.status(it)
        if s["running"]:
            return "An update is already running."
        behind = bool(pa and pa[1]["behind"])
        if not s["target"] and not behind:
            return _not_offered(iu, it, own) or "There is no newer tested version, so nothing is updated."
        if iu.offline(it):
            return "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched or built."
        _no = iu.outside_refusal(it)             # build 31: the one outbound question (kill-search, the Office lock)
        if _no:
            return _no
        busy = it.busy()
        if busy:
            return "%s. An update waits until it is done." % busy.rstrip(".")
        box: dict = {}

        def job():
            box["r"] = iu.align(pa[0]) if behind else iu.update(it)
        if spawn is None:
            threading.Thread(target=job, name="update-item", daemon=True).start()
            time.sleep(0.2)
        else:
            spawn(job)
        if "r" in box:
            return _steps_text(box["r"], iu.status(it)["current"])
        if behind:
            return ("Bringing everything in line has started (%s) It builds and tests all of it beside what is in use, and "
                    "switches all of it together only if every check passes. Ask for status to hear how it is going. Do not say "
                    "it worked until it is confirmed." % pa[1]["line"])
        if iu._row(it, s["target"]).get("untested"):
            return ("The update to ComfyUI %s, which is not tested by the kit, has started: it builds beside the one in use, tests "
                    "it, and switches only if every check passes. Ask for status to hear how it is going. Do not say it worked "
                    "until it is confirmed." % s["target"])
        return ("The update to %s has started: it builds beside the one in use, tests it, and switches only if every check "
                "passes. Ask for status to hear how it is going. Do not say it worked until it is confirmed." % s["target"])
    except Exception as e:  # noqa: BLE001
        return "update_item stopped: %s" % e
