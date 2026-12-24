"""The two keys for the repeating outside reads (b30, 2026-12-23; the store and the question are lib/crissa_egress.py).

Weather: the Wall's outdoor row reads one public weather page for the saved town about every 15 minutes while the Wall is
open. Release news: the lane reads the release tags and the documentation of the public repositories once a day, and the
camera maker's pages once a month for a camera that matches. Both run only while the User has pressed the key; the same
key switches them off. This file builds what the Control Panel's row draws (`view`), the weather address (`weather_url`,
used by the fetch and by the hover alike) and the repository addresses (`release_addresses`).

Standard library only; never raises out of a read helper; no network.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crissa_egress as E  # noqa: E402
import crissa_headline as HL  # noqa: E402

SHOWN = ("weather", "release_news", "headline")      # the names that have a key
WEATHER_BASE = "https://wttr.in/"
WEATHER_FORMAT = "?format=%C+%t"
WEATHER_OFF_MARK = "weather off (Control Panel, outside reads)"
STATE_QUIET = "Nothing is read from outside by itself."
STATE_RUNNING = "Keeps running until you switch it off."
RELEASE_NOTE_OFF = "read when you press Check for updates"


def weather_url(place: str) -> str:
    """The one address the weather read opens for a town; the hover shows this same string."""
    return "%s%s%s" % (WEATHER_BASE, quote(str(place or "")), WEATHER_FORMAT)


def _read(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _identity(home: Path, env: dict | None = None) -> Path:
    e = os.environ if env is None else env
    got = e.get("CRISSA_IDENTITY") or e.get("HOUSE_ID_ROOT")
    return Path(got).expanduser() if got else Path(home) / "identity"


def town(home: Path | None = None, env: dict | None = None, identity: Path | None = None) -> str:
    """The town the weather glance would use, in the glance's own order: the identity folder's site.json `location`, then
    <state home>/weather.json. '' when none is saved."""
    h = Path(home) if home else E._state_home()
    idr = Path(identity) if identity else _identity(h, env)
    for p in (idr / "site.json", h / "weather.json"):
        loc = str(_read(p).get("location") or "").strip()
        if loc:
            return loc
    return ""


def _lane_configs(home: Path, pack: Path | None) -> list:
    here = Path(__file__).resolve().parent.parent
    pack = Path(pack) if pack else here
    mod = None
    for base in (pack, here):
        c = base / "modules" / "knowledge" / "config" / "knowledge-sources.json"
        if c.is_file():
            mod = c
            break
    out = []
    release_file = pack / "config" / "knowledge-release.json"
    for p in (mod, release_file, home / "knowledge" / "sources.json"):
        if p is None:
            continue
        d = _read(p)
        if p == release_file and "repos" in d and "release" not in d:
            d = {"release": {"repos": d["repos"]}}
        out.append(d)
    return out


def _merged(home: Path, pack: Path | None) -> dict:
    """The lane's own merge (sources.config): a later file's dict replaces the earlier one's keys, key by key."""
    out: dict = {}
    for d in _lane_configs(home, pack):
        for k, v in d.items():
            if str(k).startswith("_"):
                continue
            if isinstance(v, dict) and isinstance(out.get(k), dict):
                out[k] = dict(out[k], **v)
            else:
                out[k] = v
    return out


def release_addresses(home: Path | None = None, pack: Path | None = None) -> list:
    """EVERY repository address the lane would read the release tags and documents of."""
    h = Path(home) if home else E._state_home()
    repos = (_merged(h, pack).get("release") or {}).get("repos") or {}
    return [str(u) for u in (repos.values() if isinstance(repos, dict) else []) if str(u).strip()]


def camera_pages(home: Path | None = None, pack: Path | None = None) -> list:
    """The camera maker's pages read monthly: only for a camera the list names. How the panel learns that a camera matches:
    the camera row of <state home>/knowledge/state.json (the lane writes `<model>: N page(s) indexed` there when its list
    names the camera); it never imports the lane."""
    h = Path(home) if home else E._state_home()
    row = ((_read(h / "knowledge" / "state.json").get("sources") or {}).get("camera") or {})
    model = str(row.get("note") or "").split(":", 1)[0].strip()
    if not model:
        return []
    out: list = []
    for c in (_merged(h, pack).get("camera") or {}).get("cameras") or []:
        if isinstance(c, dict) and str(c.get("model") or "").strip() == model:
            out += [str(u) for u in (c.get("pages") or [])]
    return out


def _when(at) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(at)))
    except (TypeError, ValueError, OverflowError, OSError):
        return "an earlier time"


def _row(name: str, home: Path) -> dict:
    try:
        d = json.loads(E.reads_path(home).read_text(encoding="utf-8"))
        r = d.get(name) if isinstance(d, dict) else None
    except (OSError, ValueError):
        r = None
    r = r if isinstance(r, dict) else {}
    return {"on": r.get("on") is True, "at": r.get("at")}


def view(home: Path | None = None, env: dict | None = None, pack: Path | None = None) -> dict:
    """What the Control Panel's `outside reads` row draws: two keys, each with its state, its whole hover, and a state line."""
    h = Path(home) if home else E._state_home()
    mode = E.reads_mode(env)
    wst, rst, hst = _row("weather", h), _row("release_news", h), _row("headline", h)
    place = town(h, env)
    weather_on = wst["on"]
    if weather_on or place:
        url = weather_url(place)
        shown_town = place or "none saved"
        if weather_on:
            whover = ("On since %s. Reads %s about every 15 minutes while the Wall is open, and keeps running until you "
                      "switch it off. Sent: the name of your town (%s), nothing else of yours. The weather site sees this "
                      "computer's internet address. Press to switch it off." % (_when(wst["at"]), url, shown_town))
        else:
            whover = ("Off. Press to show the weather on the Wall. Reads %s about every 15 minutes while the Wall is open, "
                      "and keeps running until you switch it off here. Sent: the name of your town (%s), nothing else of "
                      "yours. The weather site sees this computer's internet address." % (url, shown_town))
    else:
        whover = ("No town is saved. Type your town in Setup, then press here. It will read %s with your town's name."
                  % WEATHER_BASE)
    repos = ", ".join(release_addresses(h, pack)) or "Crissa's public repositories"
    pages = camera_pages(h, pack)
    if rst["on"]:
        rhover = ("On since %s. Once a day Crissa reads the release tags and the documentation of %s, and keeps running "
                  "until you switch it off. Sent: nothing of yours. GitHub sees this computer's internet address. Press to "
                  "switch it off." % (_when(rst["at"]), repos))
    else:
        rhover = ("Off. Press to let Crissa read its own release news once a day: the release tags and the documentation "
                  "of %s. Keeps running until you switch it off here. Sent: nothing of yours. GitHub sees this computer's "
                  "internet address. While off, this is read only when you press Check for updates." % repos)
    if pages:
        rhover += " With your camera, once a month, also: %s." % ", ".join(pages)
    feeds = ", ".join(HL.addresses(h, pack, env)) or "no news site is listed"
    if hst["on"]:
        hhover = ("On since %s. Reads %s about once an hour, and keeps running until you switch it off. Sent: nothing of "
                  "yours. Each news site sees this computer's internet address. Press to switch it off."
                  % (_when(hst["at"]), feeds))
    else:
        hhover = ("Off. Press to show a news headline on the Wall. Reads %s about once an hour, and keeps running until you "
                  "switch it off here. Sent: nothing of yours. Each news site sees this computer's internet address." % feeds)
    rows = [
        {"name": "weather", "text": "Weather: %s" % ("On" if weather_on else "Off"), "on": weather_on, "hover": whover,
         "disabled": bool(not place and not weather_on), "town": place, "address": weather_url(place) if place else ""},
        {"name": "release_news", "text": "Release news: %s" % ("On" if rst["on"] else "Off"), "on": rst["on"], "hover": rhover,
         "disabled": False, "address": repos},
        {"name": "headline", "text": "Headline: %s" % ("On" if hst["on"] else "Off"), "on": hst["on"], "hover": hhover,
         "disabled": False, "address": feeds},
    ]
    return {"ok": True, "mode": mode, "rows": rows,
            "state": STATE_RUNNING if (weather_on or rst["on"] or hst["on"]) else STATE_QUIET}
