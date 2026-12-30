"""THE NEWEST COMFYUI, BY CHOICE (build 28, B7; the owner's words: fetch the latest, since they stay local and the kit does
not ship them).

ONE CHOICE, ON BY DEFAULT (the owner's ruling 12-10: the button pulls the newest ComfyUI if it works on that computer):
"Use the newest ComfyUI (not tested by the kit)". "Works here" = the kit's own checks on that computer (the build and the five
smoke tests) decide; if they fail the tested version is built instead. It is stored in the Render page's own settings
file (<state home>/render/page.json, key "newest_runner"); a person turns it on with a tick on the Render page. Its shipped
default comes from the switch CRISSA_RENDER_NEWEST_RUNNER (default 1; 0 starts it unticked). With the choice off nothing in
this module acts and every view is what it was. Nothing happens without a press: a kit update, a view and a poll build nothing.

WHAT "NEWEST" IS: the newest release tag of the same repository the kit's tested pin names, as the Render page's update finder
(lib/crissa_render_updates.py: its cache, its cadence) reports it. This module opens no connection of its own.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

SETTING = "newest_runner"
SWITCH = "CRISSA_RENDER_NEWEST_RUNNER"
_TRUE = ("1", "true", "yes", "on")


def home() -> Path:
    try:
        import crissa_home  # noqa: PLC0415
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def _file(h) -> Path:
    return Path(h or home()) / "render" / "page.json"


def default_on(env=None) -> bool:
    e = dict(os.environ, **(env or {}))              # the process's own switches count when a caller passes only some
    return str(e.get(SWITCH, "1")).strip().lower() in _TRUE


def chosen(h=None, env=None) -> bool:
    """True when the person's tick (else the switch's shipped default) says to use the newest ComfyUI. Never raises."""
    try:
        d = json.loads(_file(h).read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get(SETTING), bool):
            return d[SETTING]
    except (OSError, ValueError):
        pass
    return default_on(env)


def set_chosen(h, on: bool) -> dict:
    """Write the tick into the page's settings file, every other key kept. Never raises."""
    try:
        f = _file(h)
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            d = d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            d = {}
        d[SETTING] = bool(on)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, f)
        return {"ok": True, "on": bool(on)}
    except OSError as e:
        return {"ok": False, "why": "The choice could not be saved: %s" % e}


# ---- which release, and its row -----------------------------------------------------------------------------------------------
import re as _re  # noqa: E402
import time as _time  # noqa: E402

_TAG = _re.compile(r"^v\d+\.\d+\.\d+$")


def _day(ts) -> str:
    try:
        return _time.strftime("%Y-%m-%d", _time.localtime(float(ts)))
    except (TypeError, ValueError, OverflowError, OSError):
        return "an earlier day"


def row_from_tag(proven: dict, tag: str, listed=None):
    """The build row for one release tag, or None when the text is not a plain vMAJOR.MINOR.PATCH tag (it is never put on
    a command line). A release the kit already lists (built in, set not proven) keeps its own commit and hashed lock; any
    other release gets the tested pin's fields without a commit and without hashes: its commit is read from the clone at
    build time and recorded, its packages come from its own requirements file with the tested torch family held."""
    tag = str(tag or "")
    if not _TAG.match(tag):
        return None
    mine = next((p for p in listed or [] if p.get("version") == tag), None)
    if mine:
        return dict(mine, untested=True)
    return dict(proven, version=tag, tag=tag, commit="", untested=True, unlocked=True)


def row_for(h=None, env=None, fetch=None, now=None, failed=None, listed=None, may_look=False) -> dict:
    """{"ok", "tag", "row"} for the newest release tag newer than the kit's tested pin, or {"ok": False, "why": one plain
    sentence}. The tag is read through the update finder (lib/crissa_render_updates.latest: its 6 hour cache, its 10 minute
    retry), for the repository the tested pin names. `failed` = {version: {"why", "at"}}, the record of versions that failed
    on trial: such a tag is never offered again. Reads only; never raises; makes no connection of its own."""
    try:
        import crissa_render_runner as rr  # noqa: PLC0415
        import crissa_render_updates as ru  # noqa: PLC0415
        proven = rr.pin()
        listed = rr.pins() if listed is None else listed
        unit = dict(next((u for u in ru.units() if u["id"] == "comfyui"), {"id": "comfyui"}), repo=proven["repo"])
        tag = ru.latest(unit, h, fetch, now, dict(os.environ, **(env or {})), may_look=may_look)   # (b29 part N) a view reads the saved answer; only a person's Pull / Update may look
        if not tag:
            return {"ok": False, "cause": "The newest ComfyUI release could not be read",
                    "why": "The newest ComfyUI release could not be read, so nothing was changed."}
        if not (ru.tuple_of(tag) and ru.tuple_of(tag) > ru.tuple_of(proven["version"])):
            c = "No ComfyUI release newer than the tested %s is out" % proven["version"]
            return {"ok": False, "tag": tag, "cause": c, "why": c + "."}
        bad = (failed or {}).get(tag)
        if bad:
            c = "ComfyUI %s was tried here on %s and did not work (%s); it is not taken again by itself" % (
                tag, _day(bad.get("at")), str(bad.get("why") or "no reason given").rstrip("."))
            return {"ok": False, "tag": tag, "cause": c, "why": c + "."}
        row = row_from_tag(proven, tag, listed)
        if row is None:
            return {"ok": False, "tag": tag, "why": "The newest ComfyUI release is not named in a form the kit reads."}
        return {"ok": True, "tag": tag, "row": row}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": "The newest ComfyUI release could not be looked up: %s" % e}


def offered(h=None, env=None, failed=None, fetch=None, now=None, may_look=False) -> dict:
    """row_for() when the choice is on, else {"ok": False, "off": True}. The one place the choice is read."""
    if not chosen(h, env):
        return {"ok": False, "off": True, "why": "", "cause": ""}
    return row_for(h, env, fetch, now, failed, may_look=may_look)


def offered_rows(h=None, env=None, failed=None, fetch=None, now=None, may_look=False) -> list:
    """The one extra build row the choice adds ([] when it is off, nothing newer, unread or tried and failed)."""
    got = offered(h, env, failed, fetch, now, may_look)
    return [got["row"]] if got.get("ok") else []


def line_for(tag: str) -> str:
    return "ComfyUI %s is out. Update takes it; the kit has not tested it." % tag


def view_part(h=None, env=None, item=None) -> dict:
    """What the page's runner row shows for the choice. Off with a tested runner: {"on": False} and nothing else. On: {"on":
    True, "tag", "line", "update"} when a newer release is offered, else {"on": True, "why": the plain sentence}. When the
    runner in use is one the kit has not tested: "untested_current" and "current_line"; with the choice OFF also "tested",
    "back_line" and "back" ("go_back" when the tested version is the one kept for Go back, else "update"). Reads only (the
    update finder's cache); never raises."""
    try:
        import crissa_item_update as iu  # noqa: PLC0415
        import crissa_render_runner as rr  # noqa: PLC0415
        on = chosen(h, env)
        cur = str(item.state().get("current") or "") if item is not None else ""
        out: dict = {"on": on}
        if on:
            got = row_for(h, env, None, None, iu.failed_on_trial(item) if item is not None else {})
            if got.get("ok"):
                if not (cur and cur == got["tag"]):
                    out.update(tag=got["tag"], line=line_for(got["tag"]), update=True)
            else:
                out["why"] = got.get("why") or ""
        if cur and rr.untested_version(h or home(), cur):
            out.update(untested_current=cur, current_line="ComfyUI %s is in use. It is not tested by the kit." % cur)
            if not on:
                tested = rr.pin()["version"]
                out.update(tested=tested, back_line="Go back to the tested version %s." % tested,
                           back="go_back" if (iu.usable_previous(item) == tested and item.complete(tested)) else "update")
        return out
    except Exception:  # noqa: BLE001
        return {"on": chosen(h, env)}


def runner_item(h=None, env=None, world=None, may_look=False):
    """The Render runner as an item (lib/crissa_item_update.py). With the choice on, the newest release is one more row; with
    it off the rows are the kit's tested list and nothing else. The page and her tool both build it here."""
    import crissa_item_update as iu  # noqa: PLC0415
    e = dict(os.environ, **(env or {}))
    hh = h or home()
    held: list = []

    def newest_rows():
        return offered_rows(hh, e, iu.failed_on_trial(held[0]), may_look=may_look)
    item = iu.render_runner(hh, world=world or iu.World(env=e), extra_rows=newest_rows if chosen(hh, e) else None)
    held.append(item)
    return item


def _short(why: str, n: int = 160) -> str:
    w = " ".join(str(why or "no reason given").split())
    return w if len(w) <= n else w[:n - 1].rstrip() + "..."


def pull_newest(item, h, env=None, may_look=True) -> dict:
    """The Pull key, no runner installed, the choice on (R4 b). Builds the newest release beside, runs the five smoke checks,
    makes it current (on trial). If it was not offered, did not build or did not pass, builds the TESTED pin instead and says
    so in one plain sentence. The sentence is also kept in the item's record (last_update), which the Updates row shows.
    Returns {"ok", "why", "version"}; never raises."""
    import crissa_item_update as iu  # noqa: PLC0415
    import crissa_render_runner as rr  # noqa: PLC0415
    tested = rr.pin()
    sentence, said = "", ""
    if iu.offline(item):
        return {"ok": False, "why": OFFLINE_LINE, "version": ""}
    _no = iu.outside_refusal(item, "the runner pull")      # build 31: the one question (kill-search, the Office lock)
    if _no:
        return {"ok": False, "why": _no, "version": ""}
    try:
        row = next((r for r in item.rows() if r.get("untested")), None)
        if row is None:
            cause = offered(h, env, iu.failed_on_trial(item), may_look=may_look).get("cause") or "The newest ComfyUI release is not offered"
            sentence = "%s, so the tested version %s was installed." % (cause, tested["version"])
        else:
            tag = row["version"]
            why = ""
            b = iu.build_beside(item, tag)
            if not b["ok"]:
                why = _short(b["why"].split(": ", 1)[1] if b["why"].startswith("The build of ") else b["why"])
            else:
                s = iu.smoke_test(item, tag)
                if not s["ok"]:
                    why = _short(s["why"])
                else:
                    a = iu.activate(item, tag)
                    if a["ok"]:
                        said = "ComfyUI %s is installed. It is not tested by the kit; it counts as working after its first finished job." % tag
                        _keep(item, said, tag, True)
                        return {"ok": True, "why": said, "version": tag}
                    why = _short(a["why"])
            sentence = "ComfyUI %s did not pass the kit's checks (%s), so the tested version %s was installed." % (
                tag, why.rstrip("."), tested["version"])
        got = rr.pull(h, runner=item.world.run, p=tested, env=item.world.env)
        if not got.get("ok"):
            sentence = "%s The tested version %s could not be installed either: %s" % (sentence.split(", so the tested")[0] + ".",
                                                                                         tested["version"], got.get("why"))
            _keep(item, sentence, row["version"] if row else "", False)
            return {"ok": False, "why": sentence, "version": tested["version"]}
        _keep(item, sentence, row["version"] if row else "", True)
        return {"ok": True, "why": sentence, "version": tested["version"]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": "The pull stopped: %s" % e, "version": ""}


OFFLINE_LINE = "Offline mode is on (CRISSA_OFFLINE), so nothing is fetched or built."


def pull_tested(item, h, env=None) -> dict:
    """The Pull key after a first pull whose newest release did not draw here: builds the TESTED pin and makes it current (on
    trial). Never the newest again. Returns {"ok", "why", "version"}; never raises."""
    import crissa_item_update as iu  # noqa: PLC0415
    import crissa_render_runner as rr  # noqa: PLC0415
    tested = rr.pin()
    if iu.offline(item):
        return {"ok": False, "why": OFFLINE_LINE, "version": ""}
    _no = iu.outside_refusal(item, "the runner pull")      # build 31: the one question (kill-search, the Office lock)
    if _no:
        return {"ok": False, "why": _no, "version": ""}
    try:
        got = rr.pull(h, runner=item.world.run, p=tested, env=item.world.env)
        said = ("ComfyUI %s is installed." % tested["version"]) if got.get("ok") else \
            "The tested version %s could not be installed: %s" % (tested["version"], got.get("why"))
        _keep(item, said, tested["version"], bool(got.get("ok")))
        return {"ok": bool(got.get("ok")), "why": said, "version": tested["version"]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "why": "The pull stopped: %s" % e, "version": ""}


def _keep(item, why: str, target: str, ok: bool) -> None:
    import crissa_item_update as iu  # noqa: PLC0415
    try:
        d = iu.record(item)
        d["last_update"] = {"ok": ok, "why": why, "target": target, "at": item.world.now()}
        iu._save(item, d)
    except OSError:
        pass
