"""WHICH OF THE RENDER PAGE'S OPEN-SOURCE PROGRAMS IS BEHIND (build 27; config/crissa-render-updates.json).

His words 12-08: the latest of the open-source programs Render uses; when the copy on this machine is not the latest, a
small green mark beside the download / update button and the words that an upgrade is available; a section on the Render
page that lists those programs and offers the update. The only program Render fetches is ComfyUI; model files are not
programs and are not rows. A later program is another unit in the config file.

THE LATEST is the newest vMAJOR.MINOR.PATCH tag of the unit's repo (integer tuples: v0.47.10 beats v0.47.9), read from
the GitHub tags API; GitHub's /releases/latest is not used (it names an older release than the code). The chosen tag is
cached in <state home>/render/updates-cache.json for 6 hours, and a failed read is remembered for 10 minutes: the Render
page polls every few seconds and must not call GitHub on each poll. A read that fails leaves the latest EMPTY: no version
is ever made up, no mark, the words say the latest was not read.

THE INSTALLED VERSION is the ComfyUI this computer already has (crissa_render_runner.found: its folder is found from
render.json, its version read as text, nothing run). The kit's own pinned pull (its newest tested version) is not "installed" here.

A press of Update (update_refusal) fetches, clones and starts nothing: the kit's tested install is still the pin, so the
answer is one sentence naming the latest tag and that pin. Pure stdlib; tests pass a fake fetch and no test opens a
connection (tests/conftest.py sets CRISSA_RENDER_UPDATES=0 for the suite; an explicit fetch always works).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "crissa-render-updates.json"
CACHE_S = 6 * 3600            # a tag read is good for 6 hours
RETRY_S = 600                 # a failed read is not tried again for 10 minutes
FETCH_TIMEOUT_S = 6
TAGS_URL = "https://api.github.com/repos/%s/tags?per_page=20"
HF_API_URL = "https://huggingface.co/api/models/%s"
USER_AGENT = "crissa-render-updates/1.0 (+https://crissa.ai)"
_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
_REVISION = re.compile(r"^[0-9a-f]{7,40}$")
_VER = re.compile(r"^\s*v?(\d+)\.(\d+)\.(\d+)")
_LOCK = threading.Lock()


def home() -> Path:
    try:
        import crissa_home  # noqa: PLC0415
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def enabled(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_RENDER_UPDATES", "1")).strip().lower() not in ("0", "false", "no", "off")


def on_press(env=None) -> bool:
    """THE LOOKUP WAITS FOR A PRESS (build 29 part N; the owner's rule 12-12: nothing phones out by itself). On (the
    default): building the page's view reads only the saved cache; one lookup is made when "Check for updates" is pressed.
    CRISSA_RENDER_UPDATES_ON_PRESS=0 is the old behaviour (a stale cache is read again when the page is opened)."""
    e = os.environ if env is None else env
    return str(e.get("CRISSA_RENDER_UPDATES_ON_PRESS", "1")).strip().lower() not in ("0", "false", "no", "off")


def refusal(h=None, env=None) -> str:
    """A plain sentence when a real lookup is not allowed (offline mode, or kill-search), else ''. Makes no call."""
    e = os.environ if env is None else env
    if str(e.get("CRISSA_OFFLINE", "0")).strip().lower() in ("1", "true", "yes", "on"):
        return "Offline mode is on (CRISSA_OFFLINE), so nothing is looked up."
    try:
        import crissa_egress  # noqa: PLC0415
        if crissa_egress.killed(Path(h) if h else None, dict(e)):
            return "Kill-search is on, so nothing is looked up outside your network."
    except Exception:  # noqa: BLE001
        pass
    return ""


def checked_at(h=None) -> float:
    """When the last lookup was made (a failed one counts), from the saved cache; 0.0 = never."""
    best = 0.0
    for v in _cache(h).values():
        if isinstance(v, dict):
            for k in ("at", "failed_at"):
                try:
                    best = max(best, float(v.get(k) or 0))
                except (TypeError, ValueError):
                    pass
    return best


def checked_words(h=None) -> str:
    t = checked_at(h)
    return time.strftime("Last checked %Y-%m-%d %H:%M.", time.localtime(t)) if t > 0 else "Not checked yet."


def control(h=None, env=None) -> dict:
    """What the page draws for the press: {"shown", "checked", "refused"}. Reads the saved cache only."""
    return {"shown": enabled(env) and on_press(env), "checked": checked_words(h), "refused": refusal(h, env)}


def units(path=None) -> list:
    try:
        d = json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [u for u in d.get("units") or [] if isinstance(u, dict) and u.get("id") and u.get("repo")]


def engine_units(path=None) -> list:
    """Offered open Render engines (sdxl, qwen-image-2512, wan22-t2i) that can be pulled and checked for newer revisions."""
    try:
        d = json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [u for u in d.get("engines") or [] if isinstance(u, dict) and u.get("id") and u.get("hf_repo")]


def _slug(repo: str) -> str:
    return str(repo).replace("https://github.com/", "").strip("/")


def tuple_of(v) -> tuple | None:
    m = _VER.match(str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def newest_tag(items) -> str:
    """The highest vMAJOR.MINOR.PATCH among tag names (strings or {"name": ...} dicts), '' when none. Other shapes
    (v0.47.0-rc1, 0.47.5, nightly) are ignored."""
    best, name = None, ""
    for it in items or []:
        n = str(it.get("name") if isinstance(it, dict) else it or "").strip()
        m = _TAG.match(n)
        if m:
            t = tuple(int(x) for x in m.groups())
            if best is None or t > best:
                best, name = t, n
    return name


def http_fetch(url: str):
    """The real read: a GET with a normal User-Agent, parsed as JSON. Raises on any failure."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    import crissa_egress  # noqa: PLC0415
    with crissa_egress.road_urlopen(req, FETCH_TIMEOUT_S, "the update check") as r:  # build 31: through the one outbound question
        return json.loads(r.read().decode("utf-8"))


def _cache_file(h) -> Path:
    return Path(h or home()) / "render" / "updates-cache.json"


def _cache(h) -> dict:
    try:
        d = json.loads(_cache_file(h).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(h, d: dict) -> None:
    f = _cache_file(h)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        pass


def latest(unit: dict, h=None, fetch=None, now=None, env=None, press=False, may_look=False) -> str:
    """The unit's newest tag ('' = not read). A warm cache means no fetch. `fetch(url)` returns the parsed tags list;
    None = the real read, which is made only when the switch CRISSA_RENDER_UPDATES is on, offline mode and kill-search
    are off, and (unless CRISSA_RENDER_UPDATES_ON_PRESS=0) `press` is True: a press ignores the cache and looks once.
    `may_look` = this read is part of a person's press of Pull or Update (the newest-ComfyUI finder): it MAY look, by the
    cache's own rules (a warm answer or a fresh failure is not read again)."""
    now = time.time() if now is None else float(now)
    uid = str(unit["id"])
    with _LOCK:
        c = _cache(h)
        hit = c.get(uid) if isinstance(c.get(uid), dict) else {}
        if fetch is None and ((on_press(env) and not (press or may_look)) or not enabled(env) or refusal(h, env)):
            return str(hit.get("tag") or "")          # the saved answer, however old; no call
        if not press and hit.get("tag") and now - float(hit.get("at") or 0) < CACHE_S and 0 <= now - float(hit.get("at") or 0):
            return str(hit["tag"])
        if not press and hit.get("failed_at") and 0 <= now - float(hit["failed_at"]) < RETRY_S:
            return ""
        if fetch is None:
            fetch = http_fetch
        try:
            tag = newest_tag(fetch(TAGS_URL % _slug(unit["repo"])))
        except Exception:  # noqa: BLE001 - offline, rate limit, bad JSON: the latest is simply not read
            tag = ""
        c[uid] = {"tag": tag, "at": now} if tag else {"failed_at": now}
        _save(h, c)
        return tag


def installed(unit_id: str, h=None) -> str:
    """The version of this program already on the computer ('' = not installed). Only ComfyUI has a reader today."""
    if unit_id != "comfyui":
        return ""
    try:
        import crissa_render_runner  # noqa: PLC0415
        return str(crissa_render_runner.found(h or home()).get("version") or "")
    except Exception:  # noqa: BLE001
        return ""


def row(unit: dict, have: str, tag: str) -> dict:
    """One row: id, title, installed, latest, upgrade, mark, words."""
    out = {"id": str(unit["id"]), "title": str(unit.get("title") or unit["id"]), "installed": have, "latest": tag,
           "upgrade": False, "mark": False, "words": "Latest not read"}
    if not tag:
        return out
    repo = str(unit.get("repo") or "").strip().rstrip("/")
    if repo.startswith("https://") and len(repo) > 8 and \
            str(os.environ.get("CRISSA_PULL_SOURCE_LINE", "1")).strip().lower() not in ("0", "off", "false", "no"):
        out["source"] = "%s/tree/%s" % (repo, tag)      # the project's page for the tag this row speaks of (text only)
    if not have:
        return dict(out, mark=True, words="Not installed")
    a, b = tuple_of(have), tuple_of(tag)
    if a is None or b is None:
        return dict(out, words="Installed version not recognised")
    if a < b:
        return dict(out, upgrade=True, mark=True, words="Upgrade available")
    return dict(out, words="Up to date")


def rows(h=None, fetch=None, now=None, env=None, path=None, press=False) -> list:
    out = []
    for u in units(path):
        out.append(row(u, installed(str(u["id"]), h), latest(u, h, fetch, now, env, press)))
    return out


def latest_hf(unit: dict, h=None, fetch=None, now=None, env=None, press=False) -> str:
    """Latest short commit SHA (8 hex chars) for a Hugging Face model repo, cached 6 hours (10 min retry on failure)."""
    now = time.time() if now is None else float(now)
    uid = "eng:" + str(unit["id"])
    with _LOCK:
        c = _cache(h)
        hit = c.get(uid) if isinstance(c.get(uid), dict) else {}
        if fetch is None and ((on_press(env) and not press) or not enabled(env) or refusal(h, env)):
            return str(hit.get("tag") or "")          # the saved answer, however old; no call
        if not press and hit.get("tag") and 0 <= now - float(hit.get("at") or 0) < CACHE_S:
            return str(hit["tag"])
        if not press and hit.get("failed_at") and 0 <= now - float(hit["failed_at"]) < RETRY_S:
            return ""
        if fetch is None:
            fetch = http_fetch
        try:
            got = fetch(HF_API_URL % str(unit["hf_repo"]).strip("/"))
            sha = str((got or {}).get("sha") or "").strip()[:8] if isinstance(got, dict) else ""
        except Exception:  # noqa: BLE001
            sha = ""
        c[uid] = {"tag": sha, "at": now} if sha else {"failed_at": now}
        _save(h, c)
        return sha


def engine_installed(unit: dict, h=None, env=None) -> str:
    """Installed pinned rev if the engine's tested files are ready in render.json's models folder, else ''."""
    try:
        import crissa_render_pull  # noqa: PLC0415
        st = crissa_render_pull.row_state(str(unit["id"]), h or home(), env={"CRISSA_RENDER_PULL": "1"})
        if isinstance(st, dict) and st.get("state") in ("ready", "in use"):
            return str(unit.get("pinned") or "installed")
    except Exception:  # noqa: BLE001
        pass
    return ""


def engine_row(unit: dict, have: str, latest_rev: str) -> dict:
    """One Render engine row for the Updates / Pull section."""
    out = {"id": str(unit["id"]), "title": str(unit.get("title") or unit["id"]), "kind": "engine",
           "installed": have, "latest": latest_rev, "upgrade": False, "mark": False, "words": "Latest not read"}
    if not latest_rev:
        return out
    if not have:
        return dict(out, mark=True, words="Not installed")
    if not _REVISION.match(have):     # a branch name ("main") is not a revision: nothing to compare it with
        return dict(out, words="Follows the hub's %s branch" % have)
    if have != latest_rev:
        return dict(out, upgrade=True, mark=True, words="Upgrade available")
    return dict(out, words="Up to date")


def engine_rows(h=None, fetch=None, now=None, env=None, path=None, press=False) -> list:
    out = []
    for u in engine_units(path):
        out.append(engine_row(u, engine_installed(u, h, env), latest_hf(u, h, fetch, now, env, press)))
    return out


def update_refusal(unit_id: str, h=None, fetch=None, now=None, env=None, press=True) -> dict:
    """The answer to a press of Update: nothing is downloaded, cloned or started. One sentence."""
    uid = str(unit_id or "")
    u = next((x for x in units() if x["id"] == uid), None)
    if u is not None:
        tag = latest(u, h, fetch, now, env, press=press)
        try:
            import crissa_render_runner  # noqa: PLC0415
            pin = str(crissa_render_runner.pin().get("version") or "")
        except Exception:  # noqa: BLE001
            pin = ""
        head = ("The latest %s tag is %s" % (u.get("title") or u["id"], tag)) if tag else \
            ("The latest %s tag was not read" % (u.get("title") or u["id"]))
        tail = (", and this kit's tested install is still %s, so Update does not fetch it." % pin) if pin else \
            ", and Update does not fetch it."
        return {"ok": False, "unit": u["id"], "latest": tag, "error": head + tail}
    eu = next((x for x in engine_units() if x["id"] == uid), None)
    if eu is not None:
        rev = latest_hf(eu, h, fetch, now, env, press=press)
        pin = str(eu.get("pinned") or "")
        title = str(eu.get("title") or eu["id"])
        head = ("The latest %s revision is %s" % (title, rev)) if rev else ("The latest %s revision was not read" % title)
        tail = (" (tested pin %s); Update does not download while the card is full or unconfirmed." % pin) if pin else \
            "; Update does not download automatically."
        return {"ok": False, "unit": eu["id"], "latest": rev, "error": head + tail}
    return {"ok": False, "error": "No such program here."}


def press_check(h=None, fetch=None, now=None, env=None, path=None) -> dict:
    """THE PRESS OF "Check for updates": one lookup per program row (GitHub's public tag list; the Hugging Face model
    page for an engine row), the saved cache refreshed. A refusal (the lookup switch off, offline mode, kill-search)
    makes no call and says why in one sentence."""
    if not enabled(env):
        return {"ok": False, "error": "The version lookup is off here (CRISSA_RENDER_UPDATES)."}
    why = refusal(h, env)
    if why:
        return {"ok": False, "error": why}
    got = rows(h, fetch, now, env, path, press=True) + engine_rows(h, fetch, now, env, path, press=True)
    seen = [r for r in got if r.get("latest")]
    if not seen:
        return {"ok": False, "error": "The lookup got no answer (no connection, or the site said wait). Nothing was changed."}
    return {"ok": True, "note": "Checked just now. " + "; ".join("%s: latest %s" % (r["title"], r["latest"]) for r in seen) + "."}
